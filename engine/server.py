"""Private lab UI, isolated accounts and versioned WebSocket transport."""

import asyncio
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, replace
from pathlib import Path

from aiohttp import WSMsgType, web

from . import pc, world
from .host import VoiceHost
from .learning import Conflict, Learning
from .providers import Providers
from .qwen_profiles import selected
from .session import Session, settings
from .tts import voices
from .workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-zA-Z0-9_-]{1,80}")


@dataclass(frozen=True)
class Ticket:
    account: str
    bot: str
    expires: float
    mode: str | None
    direct: bool
    preview_digest: bytes | None
    tenant: str | None = None
    pc_id: str | None = None
    pc_audio: bool = False

    @classmethod
    def issue(cls, account, bot, now, body, *, tenant=None):
        mode = body.get("mode")
        # Older studio clients did not specify a mode. The strict deployment
        # setting disables this compatibility path before accepting clients.
        if ("mode" in body or os.getenv("VOICE_REQUIRE_SCOPE") != "0") and mode not in (
            "call",
            "preview",
            "dictation",
        ):
            raise web.HTTPBadRequest()
        direct = body.get("direct", False)
        if type(direct) is not bool or (direct and mode != "call"):
            raise web.HTTPBadRequest()
        digest = None
        if "text" in body:
            text = body["text"]
            if (
                mode != "preview"
                or not isinstance(text, str)
                or not text.strip()
                or len(text) > 360
            ):
                raise web.HTTPBadRequest()
            digest = hashlib.sha256(text.encode("utf-8")).digest()
        return cls(account, bot, now + 30, mode, direct, digest, tenant)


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
        self.generation = Counter()
        self.windows = defaultdict(deque)
        self.early = os.getenv("VOICE_EARLY_STT", "1") == "1"
        self.quick_facts = os.getenv("VOICE_QUICK_FACTS") == "1"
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

        self.learning = Learning(
            self.db, ":memory:" if db == ":memory:" else str(db) + ".learning.db"
        )

    def account(self, r):
        key = r.headers.get("Authorization", "")
        for user, token in self.keys.items():
            if key.isascii() and secrets.compare_digest(key, "Bearer " + token):
                if getattr(self, "workspace", None):
                    with self.db:
                        self.workspace.claim(user)
                return user
        raise web.HTTPUnauthorized()

    def permit(self, account, kind):
        q = self.windows[(account, kind)]
        now = time.monotonic()
        while q and q[0] < now - 60:
            q.popleft()
        if (
            len(q)
            >= {
                "ticket": 30,
                "pc": 40,
                "turn": 24,
                "estimate": 32,
                "draft": 28,
                "preview": 64,
                "learning": 120,
                "workspace": 90,
            }[kind]
        ):
            return False
        q.append(now)
        return True

    def prefs(self, a, b, lang=None):
        if lang:
            specific = self.learning.scope(a, b).preferences(lang)
            if specific:
                return specific
        row = self.db.execute(
            "SELECT vals FROM prefs WHERE account=? AND bot=?", (a, b)
        ).fetchone()
        return json.loads(row[0]) if row else {}

    def save(self, a, b, opts):
        with self.db:
            self.learning.scope(a, b).save_preferences(opts)
            self.db.execute(
                "INSERT OR REPLACE INTO prefs VALUES (?,?,?)", (a, b, json.dumps(opts))
            )


def app_for(keys=None, db=None, providers=None, *, host: VoiceHost | None = None):
    # Optional listening room. Only serve bundled clips on a local workstation.
    room = None
    directory = os.getenv("VOICE_ATELIER_DIR")
    localhost = {"localhost", "127.0.0.1", "::1"}
    if directory and os.getenv("VOICE_BIND", "127.0.0.1") in localhost:
        from scripts.atelier import bundle

        page = (ROOT / "demo/atelier.html").read_text(encoding="utf-8")
        payload_json = bundle(Path(directory), ROOT / "docs/v16/rendu.json")
        room = page.replace("__DATASET__", payload_json)

    def room_available(r):
        return (
            room is not None
            and r.remote in {"127.0.0.1", "::1"}
            and r.url.host in localhost
            and not any(
                name.lower().startswith(("forwarded", "x-forwarded-", "x-real-ip"))
                for name in r.headers
            )
        )

    path = db or os.getenv("VOICE_DB", "data/voices.db")
    s = State(
        keys if keys is not None else json.loads(os.getenv("VOICE_KEYS_JSON", "{}")),
        path,
        providers or Providers(),
    )

    s.workspace = host if isinstance(host, Workspace) else None
    if s.workspace:
        try:
            s.workspace.bind(
                s.db,
                ":memory:" if path == ":memory:" else str(path) + ".desk.db",
                s.keys,
            )
        except Exception:
            s.db.close()
            raise

    @web.middleware
    async def guard(r, handler):
        origin = r.headers.get("Origin")
        if origin is not None and origin not in s.origins:
            raise web.HTTPForbidden()
        try:
            return await handler(r)
        except (ValueError, TypeError, KeyError):
            raise web.HTTPBadRequest() from None
        except sqlite3.Error:
            raise web.HTTPServiceUnavailable(
                text="Stockage vocal indisponible"
            ) from None

    app = web.Application(client_max_size=8192, middlewares=[guard])
    # Never substitute a personal PC for the application's authoritative host,
    # for mission execution, or for a custom/cloud dialogue model.
    pool = None
    if (
        os.getenv("VOICE_PC_AGENT") == "1"
        and host is None
        and isinstance(s.providers, Providers)
        and s.providers.llm == "local"
        and s.providers.model == selected()
    ):
        pool = pc.Pool(s, path, enable_audio=os.getenv("VOICE_PC_AUDIO") == "1")
        pool.install(app)
    storage = pool
    if not storage and Path(str(path) + ".pc.db").is_file():
        storage = pc.Pool(s, path)
        app.on_cleanup.append(storage.cleanup)

    async def headers(r, res):
        # A link for listening on a shared device can prohibit mic access more
        # strictly than the default. Keep the actual loopback origin unchanged.
        microphone = "()" if r.query.get("noMic") == "1" else "(self)"
        res.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; connect-src 'self'; worker-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
                "Permissions-Policy": f"microphone={microphone}, camera=(), geolocation=()",
            }
        )

    app.on_response_prepare.append(headers)

    async def payload(r, account):
        version = s.generation[account]
        data = await r.json()
        if version != s.generation[account]:
            raise web.HTTPConflict(text="Session révoquée pendant la requête")
        return data

    async def issue(r):
        account = s.account(r)
        body = await payload(r, account)
        if not isinstance(body, dict) or body.get("consent") is not True:
            raise web.HTTPForbidden()
        bot = body.get("botId")
        if not NAME.fullmatch(bot):
            raise web.HTTPBadRequest()
        if host is not None and (
            "mode" not in body
            or body.get("direct")
            or host.allows(account, bot) is not True
        ):
            raise web.HTTPForbidden()
        now = time.monotonic()
        member = s.workspace.members[account] if s.workspace else None
        grant = Ticket.issue(
            account, bot, now, body, tenant=member.tenant if member else None
        )
        if "pcAudio" in body and (
            type(body["pcAudio"]) is not bool or "pcId" not in body
        ):
            raise web.HTTPBadRequest()
        if "pcId" in body:
            if pool is None or grant.mode != "call" or grant.direct:
                raise web.HTTPForbidden()
            pool.validate(account, body["pcId"])
            audio = body.get("pcAudio", False)
            if audio and not pool.enable_audio:
                raise web.HTTPForbidden()
            grant = replace(grant, pc_id=body["pcId"], pc_audio=audio)
        if not s.permit(account, "ticket"):
            raise web.HTTPTooManyRequests()
        if s.workspace:
            s.workspace.meter.authorize(member, grant.mode)
            if grant.mode == "call":
                s.workspace.reserve(account)
        s.tickets = {k: v for k, v in s.tickets.items() if v.expires > now}
        ticket = secrets.token_urlsafe(32)
        s.tickets[ticket] = grant
        return web.json_response(
            dict(account=account, ticket=ticket, preferences=s.prefs(account, bot))
        )

    async def prefs(r):
        account, bot = s.account(r), r.match_info["bot"]
        if not NAME.fullmatch(bot):
            raise web.HTTPBadRequest()
        if host is not None and host.allows(account, bot) is not True:
            raise web.HTTPForbidden()
        lang = r.query.get("lang")
        if lang not in (None, "auto") and not world.supports(lang):
            raise web.HTTPBadRequest()
        return web.json_response(s.prefs(account, bot, lang))

    async def learning(r):
        account, bot = s.account(r), r.match_info["bot"]
        if not NAME.fullmatch(bot):
            raise web.HTTPBadRequest()
        if not s.permit(account, "learning"):
            raise web.HTTPTooManyRequests()
        member = s.workspace.members[account] if s.workspace else None
        data = await payload(r, account) if r.method == "POST" else None
        if host is not None and host.allows(account, bot) is not True:
            raise web.HTTPForbidden()
        # Consult live membership after the last await. No role, account or
        # permission advertised by an earlier report authorizes this request.
        can_decide = s.workspace is None or s.workspace.can_decide_learning(
            account, bot, member
        )
        book = s.learning.scope(account, bot)
        if r.method != "POST":
            return web.json_response(book.report(can_decide=can_decide))
        try:
            result = book.update(data, can_decide=can_decide)
        except PermissionError:
            raise web.HTTPForbidden() from None
        except Conflict:
            raise web.HTTPConflict() from None
        if data.get("action") in ("erase", "rollback", "apply", "keep"):
            for call in list(s.clients[account]):
                if call.bot == bot:
                    call.cache.clear()
        return web.json_response(result)

    async def workspace(r):
        account, bot = s.account(r), r.match_info["bot"]
        if not s.workspace.allows(account, bot):
            raise web.HTTPForbidden()
        if not s.permit(account, "workspace"):
            raise web.HTTPTooManyRequests()
        if r.method == "GET":
            return web.json_response(s.workspace.view(account, bot))
        body = await payload(r, account)
        if not s.workspace.allows(account, bot):
            raise web.HTTPForbidden()
        return web.json_response(s.workspace.change(account, bot, body))

    async def usage(r, *, previous=False):
        account, bot = s.account(r), r.match_info["bot"]
        if not s.workspace.allows(account, bot):
            raise web.HTTPForbidden()
        if r.query_string or r.can_read_body:
            raise web.HTTPBadRequest()
        if not s.permit(account, "workspace"):
            raise web.HTTPTooManyRequests()
        return web.json_response(
            s.workspace.meter.report(s.workspace.members[account], previous=previous)
        )

    async def previous_usage(r):
        return await usage(r, previous=True)

    async def disconnect(a):
        # Linearization point on this event loop. Every old ticket, pending
        # body read and active session is invalidated before the first await.
        s.generation[a] += 1
        s.tickets = {k: v for k, v in s.tickets.items() if v.account != a}
        active = list(s.clients[a])
        for call in active:
            call.closed = True
            call.invalidate()
        if storage:
            await storage.forget(a)
        await asyncio.gather(*(call.socket.close(code=4403) for call in active))

    async def revoke(r):
        account = s.account(r)
        if r.query_string or r.can_read_body:
            raise web.HTTPBadRequest()
        await disconnect(account)
        return web.json_response({"revoked": True})

    async def delete(r):
        a = s.account(r)
        with s.db:
            s.learning.erase(a)
            if s.workspace:
                s.workspace.erase(a)
            s.db.execute("DELETE FROM prefs WHERE account=?", (a,))
        await disconnect(a)
        return web.json_response({"deleted": True})

    async def catalog(r):
        return web.json_response(
            dict(
                voices=voices(),
                languages=[
                    {
                        "id": code,
                        "label": meta[0],
                        "sample": meta[2],
                        "experimental": True,
                        "call": world.can_call(code, s, host),
                    }
                    for code, meta in world.LANGS.items()
                    if code in world.languages() - world.BASE_LANGS
                ],
                workspace=s.workspace is not None,
                atelier=room_available(r),
                pcAgent=pool is not None,
                pcAudio=bool(pool and pool.enable_audio),
                stt=s.providers.stt,
                llm="host" if host is not None else s.providers.llm,
                direct=host is None and bool(getattr(s.providers, "direct_url", None)),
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
        call = admission = None
        try:
            hello = await ws.receive_json(timeout=6)
            if (
                not isinstance(hello, dict)
                or hello.get("type") != "hello"
                or hello.get("sampleRate") != 16000
            ):
                raise ValueError("hello")
            item = s.tickets.pop(hello.get("ticket"), None)
            if not item or item.bot != bot or item.expires <= time.monotonic():
                await ws.close(code=4401)
                return ws
            mode = hello.get("mode", "call")
            direct = hello.get("direct", False)
            if item.mode is not None and (
                item.mode != mode or direct is not item.direct
            ):
                await ws.close(code=4403)
                return ws
            preview_used = False
            a = item.account
            if host is not None and host.allows(a, bot) is not True:
                await ws.close(code=4403)
                return ws
            if s.workspace and s.workspace.members[a].tenant != item.tenant:
                await ws.close(code=4403)
                return ws
            if len(s.clients[a]) >= 2:
                await ws.close(code=4429)
                return ws
            if mode not in ("dictation", "call", "preview"):
                raise ValueError("mode")
            language = hello.get("lang")
            lang = language.lower().split("-")[0] if isinstance(language, str) else None
            opts = settings(hello, s.prefs(a, bot, lang))
            if mode == "call" and not world.can_call(opts["lang"], s, host):
                raise ValueError("Langue indisponible pour les missions")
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
            if s.workspace:
                admission = s.workspace.meter.admit(s.workspace.members[a], mode)
            if mode != "preview" and not direct:
                s.save(a, bot, opts)
            call = Session(ws, s, a, bot, mode, opts, direct=direct, host=host)
            if item.pc_id and pool:
                call.pc = pc.Binding(pool, a, item.pc_id, audio=item.pc_audio)
            s.clients[a].add(call)
            s.counts[a]["sessions"] += 1
            await call.ready()
            start = second = last_audio = time.monotonic()
            n = size = controls = 0
            while not ws.closed and not call.closed:
                wait = (
                    120
                    if mode == "preview"
                    else min(
                        3600 - (time.monotonic() - start), 3600 if call.muted else 45
                    )
                )
                if admission:
                    wait = min(wait, admission.plan.expires_at - s.workspace.clock())
                if wait <= 0:
                    raise TimeoutError
                frame = await ws.receive(timeout=wait)
                if call.closed:
                    break
                if host is not None and host.allows(a, bot) is not True:
                    await ws.close(code=4403)
                    break
                if s.workspace and s.workspace.members[a].tenant != item.tenant:
                    raise web.HTTPForbidden()
                if admission and s.workspace.clock() >= admission.plan.expires_at:
                    raise web.HTTPForbidden()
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
                    if admission and mode != "preview" and not call.muted:
                        if not 0 < len(frame.data) <= 6400 or len(frame.data) % 2:
                            raise ValueError("pcm")
                        admission.input(len(frame.data))
                    await call.audio(frame.data)
                else:
                    msg = json.loads(frame.data)
                    if not isinstance(msg, dict):
                        raise ValueError("json")
                    if msg.get("type") == "bye":
                        break
                    if msg.get("type") == "preview" and item.preview_digest is not None:
                        text = msg.get("text")
                        if (
                            preview_used
                            or not isinstance(text, str)
                            or not secrets.compare_digest(
                                hashlib.sha256(text.encode("utf-8")).digest(),
                                item.preview_digest,
                            )
                        ):
                            await ws.close(code=4403)
                            break
                        preview_used = True
                    if (
                        admission
                        and mode == "preview"
                        and not call.muted
                        and msg.get("type") == "preview"
                    ):
                        text = msg.get("text")
                        if (
                            not isinstance(text, str)
                            or not 1 <= len(text.strip()) <= 360
                        ):
                            raise ValueError("text")
                        admission.preview(text)
                    if msg.get("type") == "mute":
                        last_audio = now
                    await call.receive(msg)
        except (TypeError, ValueError, KeyError, RecursionError):
            await ws.close(code=4400)
        except (
            web.HTTPTooManyRequests,
            web.HTTPForbidden,
            TimeoutError,
            sqlite3.Error,
        ) as error:
            if call:
                call.closed = True
                call.invalidate()
            code = 4403
            if isinstance(error, sqlite3.Error):
                code = 4409
            elif isinstance(error, web.HTTPTooManyRequests):
                code = 4429
            elif isinstance(error, TimeoutError) and (
                not admission or s.workspace.clock() < admission.plan.expires_at
            ):
                code = 4408
            await ws.close(code=code)
        except ConnectionError:
            pass
        finally:
            if admission:
                admission.release()
            if call:
                s.clients[call.account].discard(call)
                await call.close()
            await ws.close()
        return ws

    async def asset(r):
        if r.path == "/atelier" and room_available(r):
            return web.Response(text=room, content_type="text/html")
        rel = r.path[1:] or "demo/index.html"
        if rel.lower() == "demo/atelier.html":
            raise web.HTTPNotFound()
        if not re.fullmatch(r"(demo|sdk)/[a-zA-Z0-9_-]+\.(html|mjs|js|css|svg)", rel):
            raise web.HTTPNotFound()
        return web.FileResponse(ROOT / rel)

    app.router.add_get("/healthz", health)
    app.router.add_get("/v1/metrics", metrics)
    app.router.add_get("/v1/voices", catalog)
    app.router.add_post("/v1/tickets", issue)
    app.router.add_get("/v1/learning/{bot}", learning, allow_head=False)
    app.router.add_post("/v1/learning/{bot}", learning)
    if s.workspace:
        app.router.add_get("/v1/usage/{bot}", usage, allow_head=False)
        app.router.add_get("/v1/usage/{bot}/previous", previous_usage, allow_head=False)
        app.router.add_get("/v1/workspace/{bot}", workspace, allow_head=False)
        app.router.add_post("/v1/workspace/{bot}", workspace)
    app.router.add_get("/v1/me/{bot}", prefs)
    app.router.add_post("/v1/me/revoke", revoke)
    app.router.add_delete("/v1/me", delete)
    app.router.add_get("/v1/voice/{bot}", socket)
    app.router.add_get("/{path:.*}", asset)

    async def maintenance(app):
        async def purge():
            while True:
                await s.learning.refresh()
                for _ in range(24):
                    await asyncio.sleep(3600)
                    s.learning.purge()
                    if s.workspace:
                        s.workspace.purge()

        job = asyncio.create_task(purge())
        try:
            yield
        finally:
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)

    app.cleanup_ctx.append(maintenance)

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
    config = os.getenv("VOICE_WORKSPACE_JSON")
    desk = (
        Workspace(json.loads(config), short_reads=os.getenv("VOICE_SHORT_READS") == "1")
        if config
        else None
    )
    web.run_app(
        app_for(host=desk),
        host=os.getenv("VOICE_BIND", "127.0.0.1"),
        port=8765,
        access_log=None,
    )
