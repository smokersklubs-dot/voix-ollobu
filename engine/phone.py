"""Opt-in loopback adapter for Asterisk chan_websocket JSON + AMI Originate."""

import argparse
import asyncio
import base64
import json
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web

from .audio import FRAME, pcm_info

# DIDs in international form or short private lab extensions. No dial strings.
NUMBER = re.compile(r"(?:\+[1-9][0-9]{6,14}|[0-9]{3,6})")
NAME = re.compile(r"[a-zA-Z0-9_-]{1,80}")
LOOPBACK = "127.0.0.1"


@dataclass(frozen=True)
class Line:
    """One trusted PBX route, account and bot per listening socket."""

    token: str = field(repr=False)
    password: str = field(repr=False)
    bot: str
    inbound: str = field(default="", repr=False)
    outbound: tuple[str, ...] = field(default=(), repr=False)
    voice: str = ""
    lang: str = "fr"
    engine_port: int = 8765

    def __post_init__(self):
        if (
            not NAME.fullmatch(self.bot)
            or not all(
                re.fullmatch(r"[!-~]{24,256}", key)
                for key in (self.token, self.password)
            )
            or self.token == self.password
            or type(self.engine_port) is not int
            or not 1 <= self.engine_port <= 65535
            or self.lang not in ("fr", "zh", "en", "auto")
            or (self.inbound and not NUMBER.fullmatch(self.inbound))
            or not isinstance(self.outbound, tuple)
            or any(not NUMBER.fullmatch(d) for d in self.outbound)
        ):
            raise ValueError("Configuration téléphonique invalide")

    def authorization(self):
        pair = ("ollobu:" + self.password).encode("ascii")
        return "Basic " + base64.b64encode(pair).decode("ascii")


@lru_cache(maxsize=8)
def _lowpass(rate):
    # Windowed sinc before downsampling to avoid folding ultrasonic bands.
    cutoff = 7400 / rate
    kernel = 2 * cutoff * np.sinc(2 * cutoff * np.arange(-48, 49)) * np.hanning(97)
    return kernel / kernel.sum()


def slin16(wav):
    pcm, rate = pcm_info(wav)
    if rate == 16000:
        return pcm
    source = np.frombuffer(pcm, "<i2").astype(float)
    if rate > 16000:
        source = np.convolve(np.pad(source, 48, mode="edge"), _lowpass(rate), "valid")
    target = np.arange(max(1, round(len(source) * 16000 / rate))) * rate / 16000
    samples = np.interp(target, np.arange(len(source)), source)
    return np.clip(samples.round(), -32768, 32767).astype("<i2").tobytes()


class Media:
    """Two independent readers. Only engine barge_in invalidates a turn."""

    def __init__(self, pbx, voice):
        self.pbx, self.voice = pbx, voice
        self.pending = {}
        self.tail = b""
        self.waiting = []

    async def input(self):
        async for message in self.pbx:
            if message.type == WSMsgType.BINARY:
                if not 0 < len(message.data) <= 6400 or len(message.data) % 2:
                    raise ValueError("Trame invalide")
                await self.voice.send_bytes(message.data)
            elif message.type == WSMsgType.TEXT:
                body = message.json()
                event = body["event"]
                if event == "MEDIA_MARK_PROCESSED":
                    mark = body["correlation_id"]
                    if mark in self.pending:
                        if mark != next(iter(self.pending)):
                            raise ValueError("Marque hors ordre")
                        # Credit at the PBX queue boundary. Never send 'rendered'.
                        await self.voice.send_json(
                            {"type": "played", "id": self.pending.pop(mark)}
                        )
                elif event == "DTMF_END" and body.get("digit") == "*":
                    await self.voice.send_json({"type": "interrupt"})
                elif event in ("MEDIA_XOFF", "MEDIA_START"):
                    raise ValueError("File saturée ou ouverture répétée")
            else:
                return

    async def mark(self, idx):
        mark = secrets.token_hex(12)
        self.pending[mark] = idx
        await self.pbx.send_json({"command": "MARK_MEDIA", "correlation_id": mark})

    async def packet(self, pcm, idx):
        # Finish a partial 20 ms frame with the next WAV, not zeros mid-word.
        if self.tail:
            need = FRAME - len(self.tail)
            self.tail += pcm[:need]
            pcm = pcm[need:]
            if len(self.tail) == FRAME:
                await self.pbx.send_bytes(self.tail)
                self.tail = b""
                for old in self.waiting:
                    await self.mark(old)
                self.waiting.clear()
        size = len(pcm) // FRAME * FRAME
        for offset in range(0, size, 100 * FRAME):
            await self.pbx.send_bytes(pcm[offset : min(size, offset + 100 * FRAME)])
        self.tail += pcm[size:]
        if self.tail:
            self.waiting.append(idx)
        elif idx is not None:
            await self.mark(idx)

    async def output(self):
        reader = asyncio.create_task(self.voice.receive())
        try:
            while True:
                if self.tail:
                    ready, _ = await asyncio.wait({reader}, timeout=0.025)
                    if not ready:
                        await self.packet(bytes(FRAME - len(self.tail)), None)
                msg = await reader
                if msg.type != WSMsgType.TEXT:
                    return
                body = msg.json()
                kind = body["type"]
                if kind == "audio":
                    wav = await self.voice.receive_bytes(timeout=2)
                    await self.packet(slin16(wav), body["id"])
                elif kind == "barge_in":
                    self.pending.clear()
                    self.waiting.clear()
                    self.tail = b""
                    await self.pbx.send_json({"command": "FLUSH_MEDIA"})
                elif kind == "error":
                    raise ValueError("Moteur indisponible")
                reader = asyncio.create_task(self.voice.receive())
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)

    async def relay(self):
        tasks = [asyncio.create_task(fn()) for fn in (self.input, self.output)]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


class Bridge:
    def __init__(self, line, *, enabled=False):
        self.line = line
        self.enabled = enabled is True
        self.grants = {}
        self.active = False

    def app(self):
        app = web.Application()
        if self.enabled:
            app.router.add_get("/media", self.accept)
        return app

    def authorize(self, start):
        if (
            start["event"] != "MEDIA_START"
            or start["format"] != "slin16"
            or start["optimal_frame_size"] != FRAME
            or start["ptime"] != 20
        ):
            return False
        fields = start["channel_variables"]
        if fields.get("VOICE_CONSENT") != "1":
            return False
        dest = fields["VOICE_DEST"]
        if fields["VOICE_DIR"] == "in":
            reserved = any(
                expiry > time.monotonic() for _, expiry in self.grants.values()
            )
            return bool(
                not reserved and self.line.inbound and dest == self.line.inbound
            )
        if fields["VOICE_DIR"] == "out":
            grant = self.grants.pop(fields["VOICE_GRANT"], None)
            return bool(grant and grant[0] == dest and grant[1] > time.monotonic())
        return False

    async def accept(self, request):
        auth = request.headers.get("Authorization", "")
        if (
            request.remote != LOOPBACK
            or "Origin" in request.headers
            or request.query_string
            or "media"
            not in [
                value.strip()
                for value in request.headers.get("Sec-WebSocket-Protocol", "").split(
                    ","
                )
            ]
            or not auth.isascii()
            or not secrets.compare_digest(auth, self.line.authorization())
        ):
            raise web.HTTPUnauthorized(
                headers={"WWW-Authenticate": 'Basic realm="media"'}
            )
        if self.active:
            raise web.HTTPConflict()
        self.active = True
        pbx = web.WebSocketResponse(
            protocols=("media",), max_msg_size=65500, heartbeat=15
        )
        try:
            await pbx.prepare(request)
            try:
                first = await pbx.receive_str(timeout=5)
                if not self.authorize(json.loads(first)):
                    await pbx.close(code=1008)
                else:
                    async with asyncio.timeout(900):
                        await self.connect(pbx)
            except (TypeError, KeyError, ValueError, AttributeError, RecursionError):
                await pbx.close(code=1008)
            except (TimeoutError, ClientError, OSError, EOFError):
                await pbx.close(code=1011)
            return pbx
        finally:
            self.active = False

    async def connect(self, pbx):
        line = self.line
        base = f"http://{LOOPBACK}:{line.engine_port}/v1"
        async with ClientSession(timeout=ClientTimeout(total=5)) as client:
            async with client.post(
                base + "/tickets",
                json={"botId": line.bot, "mode": "call", "consent": True},
                headers={"Authorization": "Bearer " + line.token},
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise OSError("Ticket refusé")
                ticket = (await response.json())["ticket"]
            async with client.ws_connect(base + "/voice/" + line.bot) as ws:
                await ws.send_json(
                    {
                        "type": "hello",
                        "ticket": ticket,
                        "sampleRate": 16000,
                        "mode": "call",
                        "lang": line.lang,
                        "voice": line.voice,
                    }
                )
                if (await ws.receive_json(timeout=5))["type"] != "ready":
                    raise OSError("Session refusée")
                await Media(pbx, ws).relay()

    async def originate(self, destination, confirmation, *, user, secret, port=5038):
        """One explicit, local operator request. Never retry ambiguous outcomes."""
        if (
            not self.enabled
            or not NUMBER.fullmatch(destination)
            or destination not in self.line.outbound
            or confirmation != "APPELER " + destination
            or not NAME.fullmatch(user)
            or not re.fullmatch(r"[!-~]{24,256}", secret)
            or secret in (self.line.password, self.line.token)
            or type(port) is not int
            or not 1 <= port <= 65535
        ):
            raise PermissionError("Appel non autorisé")
        now = time.monotonic()
        self.grants = {k: v for k, v in self.grants.items() if v[1] > now}
        if self.active or self.grants:
            raise RuntimeError("Ligne occupée")
        nonce = secrets.token_hex(24)
        self.grants[nonce] = (destination, now + 60)
        try:
            async with asyncio.timeout(5):
                reader, writer = await asyncio.open_connection(LOOPBACK, port)
                try:
                    if not (await reader.readline()).startswith(
                        b"Asterisk Call Manager/"
                    ):
                        raise OSError("Bannière AMI absente")
                    await _ami(
                        reader,
                        writer,
                        "Login",
                        Username=user,
                        Secret=secret,
                        Events="off",
                    )
                    await _ami(
                        reader,
                        writer,
                        "Originate",
                        Channel=f"Local/{destination}@ollobu-out/n",
                        Context="ollobu-answer",
                        Exten="s",
                        Priority=1,
                        Timeout=30000,
                        Async="true",
                        Variable=("OLL_GRANT=" + nonce, "OLL_DEST=" + destination),
                    )
                finally:
                    writer.close()
                    await writer.wait_closed()
        except BaseException:
            self.grants.pop(nonce, None)
            raise


async def _ami(reader, writer, action, **attrs):
    uid = secrets.token_hex(12)
    header = dict(Action=action, ActionID=uid, **attrs)
    writer.write(
        (
            "".join(
                f"{k}: {v}\r\n"
                for k, val in header.items()
                for v in (val if isinstance(val, tuple) else (val,))
            )
            + "\r\n"
        ).encode()
    )
    await writer.drain()
    packet = await reader.readuntil(b"\r\n\r\n")
    lines = dict(row.split(b": ", 1) for row in packet.splitlines() if b": " in row)
    if lines.get(b"ActionID") != uid.encode() or lines.get(b"Response") != b"Success":
        raise OSError("Requête AMI refusée")


async def serve():
    parser = argparse.ArgumentParser(description="Pont Asterisk local")
    parser.add_argument(
        "--outbound", action="store_true", help="Confirmer un appel sortant au clavier"
    )
    args = parser.parse_args()
    env = os.environ
    if env.get("VOICE_PHONE_ENABLED") != "1":
        parser.error("Téléphonie désactivée")
    line = Line(
        token=env["VOICE_PHONE_TOKEN"],
        password=env["VOICE_PHONE_PASSWORD"],
        bot=env["VOICE_PHONE_BOT"],
        inbound=env.get("VOICE_PHONE_INBOUND", ""),
        outbound=tuple(filter(None, env.get("VOICE_PHONE_ALLOW", "").split(","))),
        voice=env.get("VOICE_PHONE_VOICE", ""),
        lang=env.get("VOICE_PHONE_LANG", "fr"),
    )
    bridge = Bridge(line, enabled=True)
    if args.outbound:
        destination = input("Destination autorisée (appel potentiellement payant) > ")
        confirmation = input(f"Pour cet appel unique saisir APPELER {destination} > ")
    runner = web.AppRunner(bridge.app(), access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner, LOOPBACK, 8781).start()
        if args.outbound:
            await bridge.originate(
                destination,
                confirmation,
                user=env["VOICE_AMI_USER"],
                secret=env["VOICE_AMI_SECRET"],
            )
            print("Demande acceptée par le standard. Décrochage non confirmé.")
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass
    except (OSError, EOFError, KeyError, ValueError, RuntimeError):
        raise SystemExit(
            "Vérifiez la configuration ou le standard avant tout nouvel appel."
        ) from None
