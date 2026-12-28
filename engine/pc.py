"""One outbound PC socket per owner. The active ticket scopes text and audio.

A complete PC result competes with the first CPU output or a spoken clause.
The caller can never receive two answers or a splice of two audio sources.
"""

import asyncio
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from collections import deque
from contextlib import aclosing, suppress
from dataclasses import dataclass, field

from aiohttp import WSMsgType, web

from . import pc_wire
from .pc_ollama import SUPPORTED

MODEL = "qwen3:0.6b"
AUDIO_HEDGE = 0.05
AUDIO_DEADLINE = {"stt": 0.65, "tts": 1.5}
PAIR_TTL = 180
LINK_TTL = 30 * 86400
FRESH = 6
# Start the existing CPU decoder after a short head start, not after a TCP timeout.
HEDGE = 0.085
DEADLINE = 0.55
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,47}")
ID = re.compile(r"[0-9a-f]{32}")


def digest(value):
    return hashlib.sha256(value.encode("ascii")).digest()


def valid_text(value):
    return (
        isinstance(value, str)
        and 0 < len(value) <= 1500
        and bool(value.strip())
        and not re.search(
            r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]|<\||\|>|</?think\b",
            value,
            re.IGNORECASE,
        )
    )


def credential(r):
    # The native agent never sends browser credentials. No query-string tokens.
    if r.query_string or "Origin" in r.headers or "Cookie" in r.headers:
        raise web.HTTPForbidden()
    values = r.headers.getall("Authorization", [])
    if (
        len(values) != 1
        or not values[0].startswith("Bearer ")
        or not TOKEN.fullmatch(values[0][7:])
    ):
        raise web.HTTPUnauthorized()
    return digest(values[0][7:])


@dataclass
class Peer:
    ws: web.WebSocketResponse
    identity: str
    expires: int
    last: float = 0
    ready: bool = False
    work: tuple | None = None
    cooldown: dict = field(default_factory=dict)
    model: str = MODEL
    services: tuple = ()

    def available(self, kind="generate"):
        return (
            (self.ready if kind == "generate" else kind in self.services)
            and time.monotonic() - self.last < FRESH
            and self.expires > time.time()
            and not self.ws.closed
        )

    def settle(self, result=None):
        if self.work:
            future = self.work[1]
            if not future.done():
                future.set_result(result)

    def drop(self):
        self.ready = False
        self.services = ()
        self.settle()

    def received(self, packet):
        if not isinstance(packet, dict):
            raise ValueError("protocol")
        if packet.get("type") == "state":
            services = packet.get("services", [])
            if (
                type(packet.get("ready")) is not bool
                or packet.get("model") not in SUPPORTED
                or not isinstance(services, list)
                or len(services) > 2
                or any(s not in pc_wire.KINDS for s in services)
                or (self.last and self.model != packet["model"])
            ):
                raise ValueError("protocol")
            self.ready = packet["ready"]
            self.model = packet["model"]
            self.services = tuple(services)
            self.last = time.monotonic()
            if self.work and not self.available(self.work[2]):
                self.settle()
            return
        if packet.get("type") not in {"result", "failed"}:
            raise ValueError("protocol")
        if not self.work or packet.get("id") != self.work[0] or self.work[1].done():
            return
        kind = self.work[2]
        if packet["type"] == "result" and self.available(kind):
            text = packet.get("text")
            if (
                kind == "generate"
                and packet.get("model") == self.model
                and valid_text(text)
            ):
                return self.settle(text)
            if (
                kind == "stt"
                and packet.get("task") == "stt"
                and valid_text(text)
                and packet.get("lang") == self.work[3]
                and packet.get("uncertain") is False
            ):
                from .providers import tidy

                if cleaned := tidy(text, packet["lang"]):
                    return self.settle(cleaned)
            if kind == "tts" and packet.get("task") == "tts":
                try:
                    return self.settle(pc_wire.decode(packet.get("pcm"), speech=True))
                except ValueError:
                    pass
        self.cooldown[kind] = time.monotonic() + 3
        self.settle()


class _ClauseProbe:
    """Observe the real splitter without changing the stream handed to the caller."""

    MAX_PARTS = 24
    MAX_CHARS = 256

    def __init__(self, live, question):
        self.live, self.question = live, question
        self.parts = deque()
        self.passthrough = False
        self.won = False

    async def read(self, stream):
        from .providers import sentences

        # Stop exactly at the first spoken unit, EOF or either bound. Keep
        # original tokens (even spaces), never feed reconstructed text back
        # into the real splitter. One oversized SSE item passes through as-is.
        extra = None
        remaining = self.MAX_CHARS

        async def observe():
            nonlocal extra, remaining
            async for part in stream:
                if self.passthrough or len(part) > remaining:
                    extra = part
                    return
                self.parts.append(part)
                remaining -= len(part)
                yield part
                if not remaining or len(self.parts) == self.MAX_PARTS:
                    return

        async with (
            aclosing(observe()) as tokens,
            aclosing(
                sentences(tokens, live=self.live, question=self.question)
            ) as clauses,
        ):
            clause = await anext(clauses, None)
        at_limit = not remaining or len(self.parts) == self.MAX_PARTS
        if not (clause or extra or self.passthrough or at_limit):
            raise RuntimeError("Réponse locale vide")
        return extra


class Binding:
    """A ticket authorizes a particular pairing, never a future replacement."""

    def __init__(self, pool, account, identity, *, audio=False):
        self.pool, self.account, self.identity = pool, account, identity
        self.reason = "offline"
        self.model = None
        self.audio = audio and pool.enable_audio
        self.clause = os.getenv("VOICE_V18_PC_CLAUSE") == "1"

    def note(self, reason, kind, trace):
        if kind == "generate":
            self.reason = reason
        elif trace is not None:
            trace.setdefault("pc" + kind.upper(), reason)
        self.pool.state.counts[self.account][self.counter(kind, reason)] += 1

    @staticmethod
    def counter(kind, name):
        return "pc_" + ("" if kind == "generate" else kind + "_") + name

    def route(self, messages, draft, cpu, *, live=False, question=None):
        return self.dispatch(
            {"type": "generate", "messages": messages, "draft": draft},
            cpu,
            probe=_ClauseProbe(live, question) if self.clause else None,
        )

    async def dispatch(self, job, cpu, trace=None, *, probe=None):
        kind = job["type"]
        peer = self.pool.peers.get(self.account)
        if kind != "generate" and not self.audio:
            self.note("disabled", kind, trace)
        elif not peer or peer.identity != self.identity or not peer.available(kind):
            self.note("offline", kind, trace)
        elif peer.work or peer.cooldown.get(kind, 0) > time.monotonic():
            self.note("busy", kind, trace)
        else:
            async with aclosing(self.race(peer, job, cpu, trace, probe)) as stream:
                async for part in stream:
                    yield part
            return
        async with aclosing(cpu()) as stream:
            async for part in stream:
                yield part

    async def race(self, peer, job, cpu, trace, probe=None):
        kind = job["type"]
        hedge = HEDGE if kind == "generate" else AUDIO_HEDGE
        budget = DEADLINE if kind == "generate" else AUDIO_DEADLINE[kind]

        def note(value):
            if kind == "generate" and value == "answer":
                self.model = peer.model
            self.note(value, kind, trace)

        loop = asyncio.get_running_loop()
        ident = secrets.token_hex(16)
        response = loop.create_future()
        deadline = loop.time() + budget
        started = loop.time()
        peer.work = (ident, response, kind, job.get("lang"))
        first = None
        stream = None

        async def first_word():
            if probe is not None:
                extra = await probe.read(stream)
                probe.won = not response.done() and loop.time() <= deadline
                return extra
            async for word in stream:
                if kind != "generate" or word.strip():
                    return word
            raise RuntimeError("Réponse locale vide")

        try:
            self.pool.state.counts[self.account][self.counter(kind, "requests")] += 1
            if probe is not None:
                # The CPU starts immediately, even while the job is in flight.
                stream = cpu()
                first = asyncio.create_task(first_word())
            try:
                async with asyncio.timeout(hedge):
                    await peer.ws.send_json({**job, "id": ident})
            except (TimeoutError, ConnectionError, RuntimeError):
                peer.drop()
            if probe is None:
                await asyncio.wait(
                    [response], timeout=max(0, started + hedge - loop.time())
                )
            if not response.done():
                if first is None:
                    stream = cpu()
                    first = asyncio.create_task(first_word())
                await asyncio.wait(
                    [response, first],
                    timeout=max(0, deadline - loop.time()),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if (
                    first.done()
                    and not first.cancelled()
                    and first.exception()
                    and not response.done()
                ):
                    await asyncio.wait(
                        [response], timeout=max(0, deadline - loop.time())
                    )
            if (
                response.done()
                and response.result() is not None
                and not (probe and probe.won)
                and peer.available(kind)
                and self.pool.peers.get(self.account) is peer
                and loop.time() <= deadline
            ):
                note("answer")
                if first:
                    first.cancel()
                # Release before delivery. Nothing can be appended by the PC.
                peer.work = None
                yield response.result()
                return
            if probe is not None:
                probe.passthrough = True
            if probe and probe.won:
                note("cpu_first")
            elif response.done():
                note("unavailable")
            elif (
                probe is None
                and first
                and first.done()
                and not first.cancelled()
                and not first.exception()
            ):
                note("cpu_first")
            else:
                peer.cooldown[kind] = loop.time() + 3
                note("timeout")
            await self.release(peer, ident, response)
            if probe is not None:
                # A failed PC or expired deadline must flush the backlog
                # even if the decoder is suspended waiting for its next token.
                if first.done() and first.exception():
                    # Neither decoder succeeded. Never expose a failed prefix.
                    raise first.exception()
                while probe.parts:
                    yield probe.parts.popleft()
                extra = await first
                if extra is not None:
                    yield extra
            elif first:
                yield await first
            if stream is None:
                stream = cpu()
            async for word in stream:
                yield word
        finally:
            try:
                if first:
                    first.cancel()
                    await asyncio.gather(first, return_exceptions=True)
                if stream is not None:
                    await stream.aclose()
            finally:
                await self.release(peer, ident, response)

    @staticmethod
    async def release(peer, ident, response):
        if peer.work and peer.work[0] == ident:
            peer.work = None
            if not response.done():
                response.cancel()
                with suppress(TimeoutError, ConnectionError, RuntimeError):
                    async with asyncio.timeout(0.04):
                        await peer.ws.send_json({"type": "cancel", "id": ident})


class Pool:
    def __init__(self, state, path, *, enable_audio=False):
        self.enable_audio = enable_audio
        self.state = state
        self.db = sqlite3.connect(
            ":memory:" if path == ":memory:" else str(path) + ".pc.db", timeout=0.1
        )
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute("""CREATE TABLE IF NOT EXISTS pc(
            account TEXT PRIMARY KEY,identity TEXT UNIQUE, verifier BLOB UNIQUE,
            label TEXT,expires INTEGER,owner BLOB)""")
        self.pairs = {}
        self.peers = {}
        with self.db:
            for a, owner, expires in self.db.execute(
                "SELECT account,owner,expires FROM pc"
            ).fetchall():
                if (
                    a not in state.keys
                    or digest(state.keys[a]) != owner
                    or time.time() >= expires
                ):
                    self.db.execute("DELETE FROM pc WHERE account=?", (a,))

    def row(self, a):
        return self.db.execute(
            "SELECT identity,label,expires FROM pc WHERE account=? AND expires>?",
            (a, time.time()),
        ).fetchone()

    def validate(self, account, identity):
        row = self.row(account)
        if not row or identity != row[0]:
            raise web.HTTPForbidden()

    def manage(self, r):
        a = self.state.account(r)
        if r.query_string or r.can_read_body:
            raise web.HTTPBadRequest()
        if not self.state.permit(a, "pc"):
            raise web.HTTPTooManyRequests()
        return a

    async def status(self, r):
        a = self.manage(r)
        row = self.row(a)
        if not row:
            return web.json_response({"paired": False})
        peer = self.peers.get(a)
        ready = bool(peer and peer.identity == row[0] and peer.available())
        services = [
            kind
            for kind in pc_wire.KINDS
            if self.enable_audio
            and peer
            and peer.identity == row[0]
            and peer.available(kind)
        ]
        return web.json_response(
            {
                "paired": True,
                "pcId": row[0],
                "name": row[1],
                "expires": row[2],
                "connected": bool(peer and not peer.ws.closed),
                "ready": ready,
                "services": services,
                "model": peer.model if ready else None,
                "busy": bool((ready or services) and peer.work),
                "counts": {
                    k: v for k, v in self.state.counts[a].items() if k.startswith("pc_")
                },
            }
        )

    async def code(self, r):
        a = self.manage(r)
        if self.row(a):
            raise web.HTTPConflict(text="Dissocier d’abord le PC actuel")
        secret = secrets.token_urlsafe(32)
        self.pairs[a] = (digest(secret), time.monotonic() + PAIR_TTL)
        return web.json_response({"code": secret, "expiresIn": PAIR_TTL})

    async def claim(self, r):
        key = credential(r)
        packet = await r.json()
        if (
            not isinstance(packet, dict)
            or set(packet) != {"name"}
            or not isinstance(packet["name"], str)
            or not LABEL.fullmatch(packet["name"])
        ):
            raise web.HTTPBadRequest()
        account = next(
            (
                a
                for a, (token, expiry) in self.pairs.items()
                if secrets.compare_digest(key, token) and expiry > time.monotonic()
            ),
            None,
        )
        if not account:
            raise web.HTTPUnauthorized()
        del self.pairs[account]
        if self.row(account):
            raise web.HTTPConflict()
        token = secrets.token_urlsafe(32)
        identity = secrets.token_hex(16)
        expires = int(time.time() + LINK_TTL)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO pc VALUES(?,?,?,?,?,?)",
                (
                    account,
                    identity,
                    digest(token),
                    packet["name"],
                    expires,
                    digest(self.state.keys[account]),
                ),
            )
        return web.json_response({"token": token, "pcId": identity, "expires": expires})

    def agent(self, r):
        row = self.db.execute(
            "SELECT account,identity,expires FROM pc WHERE verifier=? AND expires>?",
            (credential(r), time.time()),
        ).fetchone()
        if not row:
            raise web.HTTPUnauthorized()
        return row

    async def forget(self, account):
        self.pairs.pop(account, None)
        with self.db:
            self.db.execute("DELETE FROM pc WHERE account=?", (account,))
        peer = self.peers.pop(account, None)
        if peer:
            peer.drop()
            await peer.ws.close(code=4403)

    async def remove(self, r):
        await self.forget(self.manage(r))
        return web.json_response({"paired": False})

    async def unlink(self, r):
        await self.forget(self.agent(r)[0])
        return web.json_response({"paired": False})

    async def connect(self, r):
        account, identity, expires = self.agent(r)
        if account in self.peers:
            raise web.HTTPConflict()
        ws = web.WebSocketResponse(
            heartbeat=8,
            timeout=1,
            compress=False,
            max_msg_size=pc_wire.MAX_SERVER_FRAME if self.enable_audio else 8192,
        )
        await ws.prepare(r)
        # Recheck after the upgrade, which yields to revocation and competing sockets.
        row = self.row(account)
        if row is None or row[0] != identity or account in self.peers:
            await ws.close(code=4403)
            return ws
        peer = Peer(ws, identity, expires)
        self.peers[account] = peer
        start = time.monotonic()
        frames = 0
        try:
            while not ws.closed and self.peers.get(account) is peer:
                limit = expires - time.time()
                if limit <= 0:
                    break
                msg = await ws.receive(timeout=min(FRESH + 1, limit))
                if msg.type != WSMsgType.TEXT:
                    break
                now = time.monotonic()
                if now - start >= 1:
                    start, frames = now, 0
                frames += 1
                if frames > 16:
                    break
                peer.received(json.loads(msg.data))
        except (ValueError, TypeError, RecursionError, TimeoutError, ConnectionError):
            pass
        finally:
            peer.drop()
            if self.peers.get(account) is peer:
                self.peers.pop(account, None)
            await ws.close()
        return ws

    async def shutdown(self, app):
        peers = list(self.peers.values())
        self.peers.clear()
        for p in peers:
            p.drop()
        await asyncio.gather(*(p.ws.close(code=1012) for p in peers))

    async def cleanup(self, app):
        self.db.close()

    def install(self, app):
        app[POOL_KEY] = self
        app.router.add_get("/v1/pc", self.status, allow_head=False)
        app.router.add_post("/v1/pc/pair", self.code)
        app.router.add_post("/v1/pc/link", self.claim)
        app.router.add_delete("/v1/pc/link", self.unlink)
        app.router.add_delete("/v1/pc", self.remove)
        app.router.add_get("/v1/pc/ws", self.connect, allow_head=False)
        app.on_shutdown.append(self.shutdown)
        app.on_cleanup.append(self.cleanup)


POOL_KEY = web.AppKey("pc", Pool)
