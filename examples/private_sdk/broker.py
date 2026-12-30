"""Mount one application-authenticated endpoint in an existing aiohttp host."""

import asyncio
import hashlib
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, DummyCookieJar, web

Authorize = Callable[[web.Request, str, str], Awaitable[str | None]]


@dataclass
class _Gate:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    cutoff: int = 0


def _check_origin(value: str) -> None:
    url = urlsplit(value)
    if (
        not url.hostname
        or url.username is not None
        or url.password is not None
        or value != f"{url.scheme}://{url.netloc}"
        or url.port == 0
        or (
            url.scheme != "https"
            and not (
                url.scheme == "http"
                and url.hostname in ("localhost", "127.0.0.1", "::1")
            )
        )
    ):
        raise ValueError("Origine HTTPS ou boucle locale attendue")


def _response(status: int, ticket: str | None = None) -> web.Response:
    return web.json_response(
        {"ticket": ticket} if ticket else {},
        status=status,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


def install_ticket_broker(
    app: web.Application, *, origin: str, engine: str, authorize: Authorize
) -> Callable[[str], Awaitable[None]]:
    """authorize(request, bot_id, mode) returns the session's engine key or None.

    Both origins come exclusively from trusted server configuration. The host
    authenticates its own session and checks membership on every ticket request.
    Never accept a key, account or destination from the request body.
    On logout, deny new grants in authorize first. Then await revoke(key) using
    the server-only callback returned here. This covers one broker and one studio.
    """
    _check_origin(origin)
    _check_origin(engine)

    # A key identifies one configured account. Track the revocation epoch
    # without keeping another copy of a long-lived secret in this dictionary.
    gates: dict[bytes, _Gate] = {}
    epoch = 0

    def gate_for(secret: str) -> _Gate:
        return gates.setdefault(hashlib.sha256(secret.encode()).digest(), _Gate())

    async def exchange(request: web.Request) -> web.Response:
        started = epoch
        if (
            request.headers.getall("Origin", []) != [origin]
            or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            or request.query_string
        ):
            return _response(403)
        if (
            request.content_type != "application/json"
            or "Content-Encoding" in request.headers
        ):
            return _response(415)
        if request.content_length is None or request.content_length > 1024:
            return _response(413)
        try:
            body = json.loads(await request.read())
        except (ValueError, RecursionError):
            return _response(400)
        if not isinstance(body, dict) or set(body) != {"botId", "mode", "consent"}:
            return _response(400)
        bot, mode = body["botId"], body["mode"]
        if not isinstance(bot, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", bot):
            return _response(400)
        if mode not in ("call", "preview", "dictation") or body["consent"] is not True:
            return _response(403)

        # The host's cookies and headers never go upstream, including on redirects.
        secret = await authorize(request, bot, mode)
        if not secret:
            return _response(403)
        gate = gate_for(secret)
        async with gate.lock:
            if started < gate.cutoff:
                return _response(403)
            result = await grant(secret, bot, mode)
            return _response(403) if started < gate.cutoff else result

    async def grant(secret: str, bot: str, mode: str) -> web.Response:
        async with (
            ClientSession(cookie_jar=DummyCookieJar(), trust_env=False) as client,
            client.post(
                engine + "/v1/tickets",
                allow_redirects=False,
                headers={"Authorization": "Bearer " + secret},
                json={"botId": bot, "mode": mode, "consent": True},
            ) as response,
        ):
            if response.status == 409:  # Revoked during the engine's body read.
                return _response(403)
            if response.status in (401, 403, 429):
                return _response(response.status)
            if response.status != 200 or response.content_type != "application/json":
                return _response(502)
            raw = bytearray()
            async for chunk in response.content.iter_chunked(1024):
                raw.extend(chunk)
                if len(raw) > 8192:
                    return _response(502)
            payload = json.loads(raw)
            token = payload.get("ticket") if isinstance(payload, dict) else None
            if (
                not isinstance(token, str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token)
                or token == secret
            ):
                return _response(502)
            return _response(200, token)

    async def issue(request: web.Request) -> web.Response:
        try:
            async with asyncio.timeout(6):
                return await exchange(request)
        except web.HTTPException:
            return _response(403)
        except (TimeoutError, ClientError, ConnectionError):
            return _response(503)
        except Exception:  # noqa: BLE001 - never echo application/provider exceptions
            return _response(502)

    async def revoke(secret: str) -> None:
        nonlocal epoch
        gate = gate_for(secret)
        epoch += 1
        gate.cutoff = epoch
        # Finish any earlier upstream grant before revoking its ticket.
        # Requests still in application authentication will see the cutoff.
        async with (
            gate.lock,
            asyncio.timeout(6),
            ClientSession(cookie_jar=DummyCookieJar(), trust_env=False) as client,
            client.post(
                engine + "/v1/me/revoke",
                allow_redirects=False,
                headers={"Authorization": "Bearer " + secret},
            ) as response,
        ):
            payload = await response.json() if response.status == 200 else None
            if (
                not isinstance(payload, dict)
                or set(payload) != {"revoked"}
                or payload["revoked"] is not True
            ):
                raise RuntimeError("Révocation vocale non confirmée")

    app.router.add_post("/api/voice/ticket", issue)
    return revoke
