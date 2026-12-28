"""Optional, account-bound text inference. One outbound PC socket per owner.

Only the conversation provider can submit work. No tools, audio, URLs or file
operations are represented by this protocol. A remote answer is atomic so that
loss of a PC can never splice two different model completions into one turn.
"""

import asyncio
import hashlib
import json
import re
import secrets
import sqlite3
import time
from contextlib import aclosing, suppress
from dataclasses import dataclass

from aiohttp import WSMsgType, web

MODEL = "qwen3:0.6b"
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
    cooldown: float = 0

    def available(self):
        return (
            self.ready
            and time.monotonic() - self.last < FRESH
            and self.expires > time.time()
            and not self.ws.closed
        )

    def settle(self, result=None):
        if self.work:
            _, future = self.work
            if not future.done():
                future.set_result(result)

    def drop(self):
        self.ready = False
        self.settle()

    def received(self, packet):
        if not isinstance(packet, dict):
            raise ValueError("protocol")
        if (
            packet.get("type") == "state"
            and type(packet.get("ready")) is bool
            and packet.get("model") == MODEL
        ):
            self.ready = packet["ready"]
            self.last = time.monotonic()
            if not self.ready:
                self.settle()
            return
        if packet.get("type") not in {"result", "failed"}:
            raise ValueError("protocol")
        if not self.work or packet.get("id") != self.work[0]:
            return
        answer = packet.get("text")
        if (
            packet["type"] == "result"
            and self.available()
            and valid_text(answer)
            and packet.get("model") == MODEL
        ):
            self.settle(answer)
        else:
            self.cooldown = time.monotonic() + 3
            self.settle()


class Binding:
    """A ticket authorizes a particular pairing, never a future replacement."""

    def __init__(self, pool, account, identity):
        self.pool, self.account, self.identity = pool, account, identity
        self.reason = "offline"

    def note(self, reason):
        self.reason = reason
        self.pool.state.counts[self.account]["pc_" + reason] += 1

    async def route(self, messages, draft, cpu):
        peer = self.pool.peers.get(self.account)
        if not peer or peer.identity != self.identity or not peer.available():
            self.note("offline")
        elif peer.work or peer.cooldown > time.monotonic():
            self.note("busy")
        else:
            async with aclosing(self.race(peer, messages, draft, cpu)) as stream:
                async for part in stream:
                    yield part
            return
        async with aclosing(cpu()) as stream:
            async for part in stream:
                yield part

    async def race(self, peer, messages, draft, cpu):
        loop = asyncio.get_running_loop()
        ident = secrets.token_hex(16)
        response = loop.create_future()
        deadline = loop.time() + DEADLINE
        started = loop.time()
        peer.work = (ident, response)
        first = None
        stream = None

        async def first_word():
            async for word in stream:
                if word.strip():
                    return word
            raise RuntimeError("Réponse locale vide")

        try:
            self.pool.state.counts[self.account]["pc_requests"] += 1
            try:
                async with asyncio.timeout(HEDGE):
                    await peer.ws.send_json(
                        {
                            "type": "generate",
                            "id": ident,
                            "draft": draft,
                            "messages": messages,
                        }
                    )
            except (TimeoutError, ConnectionError, RuntimeError):
                peer.drop()
            await asyncio.wait(
                [response], timeout=max(0, started + HEDGE - loop.time())
            )
            if not response.done():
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
                and response.result()
                and peer.available()
                and self.pool.peers.get(self.account) is peer
                and loop.time() <= deadline
            ):
                self.note("answer")
                if first:
                    first.cancel()
                # Release before delivery. Nothing can be appended by the PC.
                peer.work = None
                yield response.result()
                return
            if response.done():
                self.note("unavailable")
            elif (
                first
                and first.done()
                and not first.cancelled()
                and not first.exception()
            ):
                self.note("cpu_first")
            else:
                peer.cooldown = loop.time() + 3
                self.note("timeout")
            await self.release(peer, ident, response)
            if first:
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
    def __init__(self, state, path):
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
        return web.json_response(
            {
                "paired": True,
                "pcId": row[0],
                "name": row[1],
                "expires": row[2],
                "connected": bool(peer and not peer.ws.closed),
                "ready": ready,
                "busy": bool(ready and peer.work),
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
            heartbeat=8, timeout=1, compress=False, max_msg_size=8192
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
