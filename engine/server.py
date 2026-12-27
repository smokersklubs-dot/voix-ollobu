"""Private lab UI, isolated accounts and versioned WebSocket transport."""

import asyncio
import json
import os
import re
import secrets
import sqlite3
import time
from collections import Counter, defaultdict, deque
from pathlib import Path
from aiohttp import web, WSMsgType
from .providers import Providers
from .session import Session, settings
from .tts import voices

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-zA-Z0-9_-]{1,80}")


class State:
    def __init__(self, keys, db, providers):
        if (
            not isinstance(keys, dict)
            or not keys
            or any(
                not NAME.fullmatch(a)
                or not isinstance(k, str)
                or not k.isascii()
                or not 24 <= len(k) <= 256
                for a, k in keys.items()
            )
            or len(set(keys.values())) != len(keys)
        ):
            raise ValueError(
                "VOICE_KEYS_JSON requiert une clé distincte de 24 caractères ou plus par compte"
            )
        self.keys = keys
        self.providers = providers
        self.clients = defaultdict(set)
        self.tickets = {}
        self.counts = defaultdict(Counter)
        self.windows = defaultdict(deque)
        self.early = os.getenv("VOICE_EARLY_STT", "1") == "1"
        self.partials = os.getenv("VOICE_PARTIALS", "1") == "1"
        self.origins = set(
            os.getenv(
                "VOICE_ORIGINS", "http://localhost:8765,http://127.0.0.1:8765"
            ).split(",")
        )
        if db != ":memory:":
            Path(db).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db)
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS prefs(account TEXT,bot TEXT,vals TEXT,PRIMARY KEY(account,bot))"
        )

    def account(self, r):
        key = r.headers.get("Authorization", "")
        for user, token in self.keys.items():
            if key.isascii() and secrets.compare_digest(key, "Bearer " + token):
                return user
        raise web.HTTPUnauthorized()

    def permit(self, account, kind):
        q = self.windows[(account, kind)]
        now = time.monotonic()
        while q and q[0] < now - 60:
            q.popleft()
        if len(q) >= {"ticket": 30, "turn": 24, "estimate": 32, "preview": 64}[kind]:
            return False
        q.append(now)
        return True

    def prefs(self, a, b):
        row = self.db.execute(
            "SELECT vals FROM prefs WHERE account=? AND bot=?", (a, b)
        ).fetchone()
        return json.loads(row[0]) if row else {}

    def save(self, a, b, opts):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO prefs VALUES (?,?,?)", (a, b, json.dumps(opts))
            )


def app_for(keys=None, db=None, providers=None):
    s = State(
        keys if keys is not None else json.loads(os.getenv("VOICE_KEYS_JSON", "{}")),
        db or os.getenv("VOICE_DB", "data/voices.db"),
        providers or Providers(),
    )

    @web.middleware
    async def guard(r, handler):
        origin = r.headers.get("Origin")
        if origin is not None and origin not in s.origins:
            raise web.HTTPForbidden()
        try:
            return await handler(r)
        except (ValueError, TypeError, KeyError):
            raise web.HTTPBadRequest() from None

    app = web.Application(client_max_size=8192, middlewares=[guard])

    async def headers(r, res):
        res.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; connect-src 'self'; worker-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
                "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
            }
        )

    app.on_response_prepare.append(headers)

    async def issue(r):
        account = s.account(r)
        body = await r.json()
        if not isinstance(body, dict) or body.get("consent") is not True:
            raise web.HTTPForbidden()
        bot = body.get("botId")
        if not NAME.fullmatch(bot):
            raise web.HTTPBadRequest()
        if not s.permit(account, "ticket"):
            raise web.HTTPTooManyRequests()
        now = time.monotonic()
        s.tickets = {k: v for k, v in s.tickets.items() if v[2] > now}
        ticket = secrets.token_urlsafe(32)
        s.tickets[ticket] = (account, bot, now + 30)
        return web.json_response(
            dict(account=account, ticket=ticket, preferences=s.prefs(account, bot))
        )

    async def prefs(r):
        return web.json_response(s.prefs(s.account(r), r.match_info["bot"]))

    async def delete(r):
        a = s.account(r)
        s.tickets = {k: v for k, v in s.tickets.items() if v[0] != a}
        with s.db:
            s.db.execute("DELETE FROM prefs WHERE account=?", (a,))
        active = list(s.clients[a])
        for call in active:
            call.closed = True
            call.invalidate()
        await asyncio.gather(*(call.socket.close(code=4403) for call in active))
        return web.json_response({"deleted": True})

    async def catalog(r):
        return web.json_response(
            dict(
                voices=voices(),
                stt=s.providers.stt,
                llm=s.providers.llm,
                direct=bool(getattr(s.providers, "direct_url", None)),
            )
        )

    async def health(r):
        return web.json_response(
            {"service": "voix-ollobu", "version": 1, "status": "up"}
        )

    async def metrics(r):
        a = s.account(r)
        return web.json_response(
            {"totals": dict(s.counts[a]), "connections": len(s.clients[a])}
        )

    async def socket(r):
        bot = r.match_info["bot"]
        ws = web.WebSocketResponse(
            max_msg_size=8192, heartbeat=20, compress=False, timeout=2
        )
        await ws.prepare(r)
        call = None
        try:
            hello = await ws.receive_json(timeout=6)
            if (
                not isinstance(hello, dict)
                or hello.get("type") != "hello"
                or hello.get("sampleRate") != 16000
            ):
                raise ValueError("hello")
            item = s.tickets.pop(hello.get("ticket"), None)
            if not item or item[1] != bot or item[2] <= time.monotonic():
                await ws.close(code=4401)
                return ws
            a = item[0]
            if len(s.clients[a]) >= 2:
                await ws.close(code=4429)
                return ws
            mode = hello.get("mode", "call")
            if mode not in ("dictation", "call", "preview"):
                raise ValueError("mode")
            opts = settings(hello, s.prefs(a, bot))
            direct = hello.get("direct", False)
            if type(direct) is not bool or (
                direct
                and (
                    mode != "call"
                    or hello.get("lang") != "en"
                    or not getattr(s.providers, "direct_url", None)
                )
            ):
                raise ValueError("direct")
            if not direct and mode != "preview" and s.providers.stt == "off":
                await ws.send_json(
                    dict(
                        type="error",
                        code="stt",
                        message="Reconnaissance locale non configurée.",
                    )
                )
                await ws.close(code=4409)
                return ws
            if mode != "preview" and not direct:
                s.save(a, bot, opts)
            call = Session(ws, s, a, bot, mode, opts, direct=direct)
            s.clients[a].add(call)
            s.counts[a]["sessions"] += 1
            await call.ready()
            start = second = last_audio = time.monotonic()
            n = size = controls = 0
            while not ws.closed and not call.closed:
                frame = await ws.receive(
                    timeout=120
                    if mode == "preview"
                    else min(
                        3600 - (time.monotonic() - start), 3600 if call.muted else 45
                    )
                )
                now = time.monotonic()
                if now - second >= 1:
                    n = size = controls = 0
                    second = now
                if now - start > 3600 or (
                    mode != "preview" and not call.muted and now - last_audio > 45
                ):
                    raise TimeoutError
                n += 1
                if frame.type == WSMsgType.BINARY:
                    size += len(frame.data)
                elif frame.type == WSMsgType.TEXT:
                    controls += 1
                else:
                    break
                if n > 165 or size > 80000 or controls > 75:
                    await ws.close(code=4429)
                    break
                if frame.type == WSMsgType.BINARY:
                    last_audio = now
                    await call.audio(frame.data)
                else:
                    msg = json.loads(frame.data)
                    if not isinstance(msg, dict):
                        raise ValueError("json")
                    if msg.get("type") == "bye":
                        break
                    if msg.get("type") == "mute":
                        last_audio = now
                    await call.receive(msg)
        except (TypeError, ValueError, KeyError, RecursionError):
            await ws.close(code=4400)
        except TimeoutError:
            await ws.close(code=4408)
        except ConnectionError:
            pass
        finally:
            if call:
                s.clients[call.account].discard(call)
                await call.close()
            await ws.close()
        return ws

    async def asset(r):
        rel = r.path[1:] or "demo/index.html"
        if not re.fullmatch(r"(demo|sdk)/[a-zA-Z0-9_-]+\.(html|mjs|js|css|svg)", rel):
            raise web.HTTPNotFound()
        return web.FileResponse(ROOT / rel)

    app.router.add_get("/healthz", health)
    app.router.add_get("/v1/metrics", metrics)
    app.router.add_get("/v1/voices", catalog)
    app.router.add_post("/v1/tickets", issue)
    app.router.add_get("/v1/me/{bot}", prefs)
    app.router.add_delete("/v1/me", delete)
    app.router.add_get("/v1/voice/{bot}", socket)
    app.router.add_get("/{path:.*}", asset)

    async def shutdown(app):
        for clients in list(s.clients.values()):
            for call in list(clients):
                await call.socket.close(code=1012)

    async def cleanup(app):
        s.db.close()

    app.on_shutdown.append(shutdown)
    app.on_cleanup.append(cleanup)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    web.run_app(
        app_for(), host=os.getenv("VOICE_BIND", "127.0.0.1"), port=8765, access_log=None
    )
