"""Loopback AMI + media peer, real v1 transport/VAD and local speech synthesis."""

import asyncio
import json
import os
import secrets
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import WSMsgType, WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

from engine.audio import FRAME, level, wav
from engine.phone import Bridge, Line, slin16
from engine.server import app_for
from engine.tts import synthesize, voices
from tests.test_service import AUDIO, QUIET, Stub


def start(direction="in", destination="700", consent="1", grant=""):
    return {
        "event": "MEDIA_START",
        "format": "slin16",
        "ptime": 20,
        "optimal_frame_size": 640,
        "channel_variables": {
            "VOICE_DIR": direction,
            "VOICE_DEST": destination,
            "VOICE_CONSENT": consent,
            "VOICE_GRANT": grant,
        },
    }


class Phone(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        clean = patch.dict(
            os.environ,
            {
                "VOICE_KOKORO_URL": "",
                "VOICE_PARTIALS": "0",
                "VOICE_LLM_URL": "",
                "VOICE_DIRECT_URL": "",
            },
        )
        clean.start()
        self.addCleanup(clean.stop)
        self.token = secrets.token_hex(24)
        self.back = Stub()
        self.ami = {"user": "tester", "secret": secrets.token_hex(24)}

    async def launch(self, enabled=True):
        self.engine = TestClient(
            TestServer(app_for({"lab": self.token}, ":memory:", self.back))
        )
        await self.engine.start_server()
        self.addAsyncCleanup(self.engine.close)
        self.line = Line(
            self.token,
            secrets.token_hex(24),
            "phone",
            inbound="700",
            outbound=("701",),
            engine_port=self.engine.port,
            voice="flite-slt",
            lang="en",
        )
        self.bridge = Bridge(self.line, enabled=enabled)
        self.http = TestClient(TestServer(self.bridge.app()))
        await self.http.start_server()
        self.addAsyncCleanup(self.http.close)

    async def open(self, body, **headers):
        auth = {"Authorization": self.line.authorization(), **headers}
        ws = await self.http.ws_connect("/media", protocols=("media",), headers=auth)
        self.addAsyncCleanup(ws.close)
        await ws.send_json(body)
        return ws

    async def totals(self):
        async with self.engine.get(
            "/v1/metrics", headers={"Authorization": "Bearer " + self.token}
        ) as res:
            return (await res.json())["totals"]

    async def test_disabled(self):
        await self.launch(False)
        with self.assertRaises(WSServerHandshakeError) as err:
            await self.open(start())
        self.assertEqual(err.exception.status, 404)
        with self.assertRaises(PermissionError):
            await self.bridge.originate("701", "APPELER 701", **self.ami)

    async def test_gate_before_ticket(self):
        await self.launch()
        for header in (
            {"Authorization": "Basic rejected"},
            {"Origin": "http://localhost:8765"},
        ):
            with self.assertRaises(WSServerHandshakeError) as err:
                await self.open(start(), **header)
            self.assertEqual(err.exception.status, 401)
        for body in (
            start(consent="0"),
            start(destination="999"),
            start("out", "701", grant="wrong"),
            {**start(), "format": "ulaw"},
        ):
            ws = await self.open(body)
            self.assertEqual((await ws.receive(timeout=1)).data, 1008)
            await asyncio.sleep(0.01)
        self.assertEqual(await self.totals(), {})

    async def test_outbound(self):
        await self.launch()
        requests = []

        async def mock_pbx(reader, writer):
            writer.write(b"Asterisk Call Manager/9.0\r\n")
            try:
                for _ in range(2):
                    packet = await reader.readuntil(b"\r\n\r\n")
                    headers = packet.decode().splitlines()
                    requests.append(headers)
                    uid = next(
                        line for line in headers if line.startswith("ActionID: ")
                    )
                    writer.write(f"Response: Success\r\n{uid}\r\n\r\n".encode())
                    await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(mock_pbx, "127.0.0.1", 0) as srv:
            self.ami["port"] = srv.sockets[0].getsockname()[1]
            for dest, confirm in (
                ("701", "APPELER 700"),
                ("702", "APPELER 702"),
                ("701\r\n", "APPELER 701\r\n"),
            ):
                with self.assertRaises(PermissionError):
                    await self.bridge.originate(dest, confirm, **self.ami)
            self.assertEqual(requests, [])
            await self.bridge.originate("701", "APPELER 701", **self.ami)
            self.assertIn("Action: Login", requests[0])
            self.assertIn("Action: Originate", requests[1])
            self.assertIn("Channel: Local/701@ollobu-out/n", requests[1])
            self.assertIn("Variable: OLL_DEST=701", requests[1])
            nonce = next(
                x.split("=")[1]
                for x in requests[1]
                if x.startswith("Variable: OLL_GRANT=")
            )
        body = start("out", "701", grant=nonce)
        ws = await self.open(body)
        await ws.send_json({"event": "DTMF_END", "digit": "*"})
        self.assertEqual((await ws.receive_json(timeout=3))["command"], "FLUSH_MEDIA")
        await ws.close()
        await asyncio.sleep(0.05)
        again = await self.open(body)
        self.assertEqual((await again.receive(timeout=1)).data, 1008)
        self.assertEqual((await self.totals())["sessions"], 1)

    async def test_saturated_queue_fails_closed(self):
        await self.launch()
        ws = await self.open(start())
        await ws.send_json({"event": "MEDIA_XOFF"})
        self.assertEqual((await ws.receive(timeout=3)).data, 1008)
        self.assertFalse((await self.totals()).get("drained"))

    async def test_wrong_destination_or_expired_grant(self):
        await self.launch()
        self.bridge.grants["expired"] = ("701", 0)
        self.assertFalse(self.bridge.authorize(start("out", "701", grant="expired")))
        self.bridge.grants["other"] = ("701", float("inf"))
        self.assertFalse(self.bridge.authorize(start()))
        self.assertFalse(self.bridge.authorize(start("out", "702", grant="other")))
        self.assertFalse(self.bridge.authorize(start("out", "701", grant="other")))

    async def test_framing(self):
        for hz in (8000, 16000, 22050, 24000, 48000):
            pcm = slin16(wav(AUDIO * 10, hz))
            self.assertEqual(len(pcm), 2 * round(3200 * 16000 / hz))
            self.assertGreater(level(pcm), 1000)

    async def talk(self, ws, pcm=AUDIO * 20 + QUIET * 35):
        for offset in range(0, len(pcm), FRAME):
            await ws.send_bytes(pcm[offset : offset + FRAME])

    async def read_to(self, ws, command):
        pcm = bytearray()
        while True:
            msg = await ws.receive(timeout=10)
            if msg.type == WSMsgType.BINARY:
                self.assertEqual(len(msg.data) % FRAME, 0)
                pcm.extend(msg.data)
            else:
                self.assertEqual(msg.type, WSMsgType.TEXT)
                if msg.json()["command"] == command:
                    return bytes(pcm), msg.json().get("correlation_id")

    async def test_barge_and_stale_mark(self):
        if not any(v["id"] == "flite-slt" and v["available"] for v in voices()):
            self.skipTest("FFmpeg/Flite indisponible")
        await self.launch()
        ws = await self.open(start())
        await self.talk(ws)
        pcm, mark = await self.read_to(ws, "MARK_MEDIA")
        self.assertGreater(len(pcm), 0)
        await self.talk(ws, AUDIO * 8)
        await self.read_to(ws, "FLUSH_MEDIA")
        await ws.send_json({"event": "MEDIA_MARK_PROCESSED", "correlation_id": mark})
        await self.talk(ws, AUDIO * 12 + QUIET * 35)
        pcm, mark = await self.read_to(ws, "MARK_MEDIA")
        self.assertEqual((await self.totals())["interruptions"], 1)
        self.assertEqual(len(self.back.asked), 2)

    @unittest.skipUnless(Path("models/ggml-base.bin").is_file(), "Modèle hors CI")
    async def test_whisper_on_synthetic_call(self):
        from engine import inference
        from engine.providers import Providers
        from engine.session import Session

        observed = []
        emit = Session.emit

        async def watch(session, kind, *args, **kw):
            if kind == "drained":
                observed.append(kw["renderConfirmed"])
            return await emit(session, kind, *args, **kw)

        spy = patch.object(Session, "emit", watch)
        spy.start()
        self.addCleanup(spy.stop)
        os.environ["WHISPER_FILE"] = "ggml-base.bin"
        worker = TestServer(inference.create())
        await worker.start_server()
        self.addAsyncCleanup(worker.close)
        os.environ["VOICE_STT_URL"] = str(worker.make_url("/"))
        self.back = Providers()
        await self.launch()
        ws = await self.open(start())
        speech = b"".join(
            [slin16(w) async for w in synthesize("Can you hear me?", "flite-rms")]
        )
        captured = []
        original = self.back.transcribe

        async def observe(*args, **kw):
            result = await original(*args, **kw)
            captured.append(result[0])
            return result

        self.back.transcribe = observe
        await self.talk(ws, speech + QUIET * 35)
        response = bytearray()
        marks = 0
        async with asyncio.timeout(25):
            while not (await self.totals()).get("drained"):
                try:
                    msg = await ws.receive(timeout=0.2)
                except TimeoutError:
                    continue
                if msg.type == WSMsgType.BINARY:
                    response.extend(msg.data)
                else:
                    self.assertEqual(msg.type, WSMsgType.TEXT)
                    self.assertEqual(msg.json()["command"], "MARK_MEDIA")
                    marks += 1
                    await ws.send_json(
                        {
                            "event": "MEDIA_MARK_PROCESSED",
                            "correlation_id": msg.json()["correlation_id"],
                        }
                    )
        self.assertIn("can you hear me", captured[-1].lower())
        self.assertGreater(level(response), 100)
        self.assertGreater(marks, 1)
        self.assertEqual(observed, [False])
        print(
            json.dumps(
                {
                    "inputMs": len(speech) / 32,
                    "outputMs": len(response) / 32,
                    "marks": marks,
                    "rms": round(level(response), 1),
                }
            )
        )
