"""Ephemeral two-device lab, always independent from the application accounts."""

import argparse
import asyncio
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import time
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlsplit

from aiohttp import web

from engine.qwen_profiles import check_dialogue
from engine.server import ROOT, app_for

COOKIE = "__Host-ollobu-lab"
WORKER = "http://127.0.0.1:8766"
PAIR_SECONDS = 300
LIFETIME = 900


def phone_page():
    """Deliver a locked page even while CSS, JavaScript or the API are offline."""
    html = (ROOT / "demo" / "index.html").read_text(encoding="utf-8")
    for source, target in (
        ("<body>", '<body data-phone="pair">'),
        ('id="pairing" class="card" hidden', 'id="pairing" class="card"'),
        ('class="card access"', 'class="card access" hidden'),
        ('id="key" type="password"', 'id="key" type="hidden"'),
        (
            '<p id="pairStatus" role="status"></p>',
            (
                '<p id="pairStatus" role="status">Chargement du test… '
                "Si le bouton reste inactif, vérifie JavaScript et recharge la page.</p>"
            ),
        ),
    ):
        if html.count(source) != 1:
            raise RuntimeError("Le studio a changé. Vérifie la page d’association.")
        html = html.replace(source, target)
    return html


def secure_origin(value):
    u = urlsplit(value)
    if (
        u.scheme != "https"
        or not u.hostname
        or not u.hostname.isascii()
        or not re.fullmatch(r"[a-z0-9.-]+", u.hostname)
        or u.username is not None
        or u.password is not None
        or u.path not in ("", "/")
        or u.query
        or u.fragment
        or u.port == 0
    ):
        raise ValueError("Origine HTTPS sans chemin ni identifiants requise")
    return "https://" + u.hostname + (f":{u.port}" if u.port not in (None, 443) else "")


def configure(origin):
    # The only network hop for any model is the existing local inference process.
    for name in tuple(os.environ):
        if name.startswith("VOICE_") and name not in (
            "VOICE_CREATIONS",
            "VOICE_V11_ENDPOINT",
            "VOICE_V19_ASR",
            "VOICE_V19_DIALOGUE",
            "VOICE_V20_DIRECT",
            "VOICE_V21_CALL",
            "VOICE_V21_EMOTION",
            "VOICE_V19_TURN",
            "VOICE_V17_DRAFT",
            "VOICE_V17_PICO",
            "VOICE_QWEN_PROFILE",
            "VOICE_DEVICE",
            "VOICE_QWEN_MMAP",
            "VOICE_QWEN_COMPACT",
            "VOICE_WARM_PREFIXES",
            "VOICE_WORLD",
            "VOICE_WORLD_DIR",
            "VOICE_WORLD_KITTEN",
            "VOICE_SUPERTONIC",
            "VOICE_KITTEN_FR",
            "VOICE_KITTEN_LEVELS",
            "VOICE_LOW_LATENCY",
            "VOICE_LOCAL_TOOLS",
            "VOICE_LLM_THREADS",
            "VOICE_BREATH",
        ):
            del os.environ[name]
    os.environ.update(
        VOICE_STT_URL=WORKER,
        VOICE_KOKORO_URL=WORKER,
        VOICE_LLM_URL=WORKER,
        VOICE_KOKORO_LANGS="fr,en,zh",
        VOICE_ORIGINS=origin,
        VOICE_REQUIRE_SCOPE="1",
    )
    os.environ.setdefault("VOICE_KITTEN_FR", "pico")
    os.environ.setdefault("VOICE_LOW_LATENCY", "1")


class Pairing:
    def __init__(self, origin, *, clock=time.monotonic):
        self.origin = secure_origin(origin)
        self.clock = clock
        self.until = clock() + PAIR_SECONDS
        self.keys = {name: secrets.token_urlsafe(32) for name in ("test1", "test2")}
        self.codes = {}
        for name in self.keys:
            code = self.new_code()
            while code in self.codes:
                code = self.new_code()
            self.codes[code] = name
        self.failed = 0
        self.leases = {}
        self.active = {}

    @staticmethod
    def new_code():
        return f"{secrets.randbelow(100_000_000):08d}"

    def admit(self, code):
        if self.clock() >= self.until or not self.codes:
            raise web.HTTPGone()
        if self.failed >= 8:
            raise web.HTTPTooManyRequests()
        if (
            not isinstance(code, str)
            or not re.fullmatch(r"[0-9]{8}", code)
            or code not in self.codes
        ):
            self.failed += 1
            raise web.HTTPUnauthorized()
        name = self.codes.pop(code)
        token = secrets.token_urlsafe(32)
        self.leases[token] = (name, self.clock() + LIFETIME)
        return token

    def revoke(self, token):
        self.leases.pop(token, None)
        for task in self.active.pop(token, set()):
            task.cancel()

    def authorize(self, token):
        if token in self.leases:
            name, expires = self.leases[token]
            if expires > self.clock():
                return name, expires
            self.revoke(token)
        raise web.HTTPUnauthorized()

    @web.middleware
    async def restrict(self, r, handler):
        path = r.path
        if r.host != self.origin.removeprefix("https://") or r.query_string:
            raise web.HTTPForbidden()
        if r.method == "GET" and path == "/":
            raise web.HTTPFound("/telephone")
        if r.method == "GET" and path == "/telephone":
            return web.Response(text=self.page, content_type="text/html")
        if r.method == "GET" and (
            path == "/v1/voices"
            or (
                path.startswith(("/demo/", "/sdk/"))
                and path.endswith((".css", ".mjs", ".js", ".svg"))
            )
        ):
            return await handler(r)
        if (
            r.headers.getall("Origin", []) != [self.origin]
            or "Authorization" in r.headers
        ):
            raise web.HTTPForbidden()
        if r.method == "POST" and path == "/telephone/associer":
            if r.content_type != "application/json":
                raise web.HTTPUnsupportedMediaType()
            body = await r.json()
            if not isinstance(body, dict) or set(body) != {"code"}:
                raise web.HTTPBadRequest()
            token = self.admit(body["code"])
            name, _ = self.authorize(token)
            response = web.json_response({"bot": name, "seconds": LIFETIME})
            response.set_cookie(
                COOKIE,
                token,
                path="/",
                secure=True,
                httponly=True,
                samesite="Strict",
                max_age=LIFETIME,
            )
            return response
        token = r.cookies.get(COOKIE)
        name, expires = self.authorize(token)
        if r.method == "POST":
            if path == "/telephone/quitter":
                self.revoke(token)
                response = web.json_response({"revoked": True})
                response.set_cookie(
                    COOKIE,
                    "",
                    path="/",
                    secure=True,
                    httponly=True,
                    samesite="Strict",
                    max_age=0,
                )
                return response
            if path == "/telephone/etat":
                return web.json_response(
                    {"bot": name, "seconds": max(0, int(expires - self.clock()))}
                )
            if path == "/v1/tickets":
                headers = r.headers.copy()
                headers["Authorization"] = "Bearer " + self.keys[name]
                scoped = r.clone(headers=headers)
                body = await scoped.json()
                self.authorize(token)
                if (
                    not isinstance(body, dict)
                    or body.get("botId") != name
                    or body.get("mode") not in ("preview", "call", "dictation")
                    or body.get("direct")
                    or set(body) - {"mode", "botId", "consent", "text"}
                ):
                    raise web.HTTPForbidden()
                response = await handler(scoped)
                return web.json_response(
                    {"ticket": json.loads(response.body)["ticket"]}
                )
        if r.method == "GET" and path == "/v1/voice/" + name:
            running = self.active.setdefault(token, set())
            if len(running) >= 2:
                raise web.HTTPTooManyRequests()
            task = asyncio.current_task()
            running.add(task)
            try:
                async with asyncio.timeout(expires - self.clock()):
                    return await handler(r)
            except TimeoutError:
                if r.transport:
                    r.transport.close()
                raise web.HTTPUnauthorized() from None
            finally:
                running.discard(task)
        raise web.HTTPForbidden()

    async def headers(self, r, response):
        csp = response.headers.get("Content-Security-Policy", "")
        ws = "wss://" + self.origin.removeprefix("https://")
        response.headers["Content-Security-Policy"] = (
            csp.replace("connect-src 'self';", f"connect-src 'self' {ws};")
            + "; form-action 'none'"
        )
        response.headers["Cache-Control"] = "private, no-store"

    def app(self, providers=None):
        self.page = phone_page()
        service = app_for(self.keys, ":memory:", providers)
        service.middlewares.append(self.restrict)
        service.on_response_prepare.append(self.headers)
        return service


def tls_config(bind, cert, key):
    if bind == "127.0.0.1" and not cert and not key:
        return None  # HTTPS/WSS terminated by an existing, trusted reverse proxy.
    ip = ipaddress.IPv4Address(bind)
    if not any(
        ip in ipaddress.ip_network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.1/32")
    ) or not (cert and key):
        raise ValueError(
            "Sur le réseau local, fournir une adresse IPv4 privée et le certificat HTTPS reconnu par les appareils."
        )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    return tls


async def local_models(app, *, factory=None, port=8766):
    # Reserve both ports before loading weights. Never join or kill a stranger's process.
    with socket.socket() as sock:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
            sock.listen()
        except OSError as exc:
            raise RuntimeError(
                "Port des modèles occupé. Si ton moteur local est déjà lancé, omets --start-models."
            ) from exc
        cores = (
            len(os.sched_getaffinity(0))
            if hasattr(os, "sched_getaffinity")
            else os.cpu_count() or 1
        )
        threads = "6" if cores >= 8 else "3"
        for name, value in {
            "MODEL_THREADS": "3",
            "VOICE_LLM_THREADS": threads,
            "WHISPER_THREADS": threads,
            "WHISPER_FR_SMALL": "1",
            "WHISPER_ADAPT": "1",
            "WHISPER_AUDIO_CTX": "512",
        }.items():
            os.environ.setdefault(name, value)
        os.environ.update(
            MODEL_DIR="models",
            MODEL_WARMUP="1",
            WHISPER_FILE="ggml-base.bin",
            VOICE_QWEN="1",
        )
        if factory is None:
            from engine.inference import create

            factory = create
        runner = web.AppRunner(factory(), access_log=None, handler_cancellation=True)
        try:
            await runner.setup()
            await web.SockSite(runner, sock).start()
            yield
        finally:
            await runner.cleanup()


def check_worker(parser):
    try:
        with closing(HTTPConnection("127.0.0.1", 8766, timeout=3)) as worker:
            worker.request("GET", "/health")
            response = worker.getresponse()
            if response.status != 200:
                raise ValueError()
            health = json.loads(response.read(8192))
            flags = health["loaded"]
            if not all(flags[field] for field in ("tts", "stt", "llm")):
                raise ValueError()
            try:
                check_dialogue(health)
            except ValueError as exc:
                parser.error(str(exc))
    except (OSError, ValueError, TypeError, KeyError, HTTPException):
        parser.error(
            "Démarrer les modèles locaux sur 127.0.0.1, port 8766 ou ajouter --start-models."
        )


def main():
    parser = argparse.ArgumentParser(
        description="Banc temporaire de deux téléphones, sans clé de production."
    )
    parser.add_argument(
        "--origin",
        required=True,
        help="Origine HTTPS déjà approuvée par les deux appareils",
    )
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--cert")
    parser.add_argument("--key", help="Chemin de clé TLS privée, jamais sa valeur")
    parser.add_argument(
        "--start-models",
        action="store_true",
        help="Charger les modèles déjà installés et les arrêter avec le banc",
    )
    args = parser.parse_args()
    try:
        origin = secure_origin(args.origin)
        tls = tls_config(args.bind, args.cert, args.key)
        if tls and urlsplit(origin).port != 8787:
            parser.error("En HTTPS direct, préciser le port :8787 dans --origin.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    configure(origin)
    if not args.start_models:
        check_worker(parser)
    lab = Pairing(origin)
    service = lab.app()
    if args.start_models:
        service.cleanup_ctx.append(local_models)

    def announce(_):
        lab.until = lab.clock() + PAIR_SECONDS
        print(f"Ouvrir {origin}/telephone dans Safari et Chrome.")
        for i, code in enumerate(lab.codes, 1):
            print(f"Téléphone {i}  ·  {code}")
        print(
            "Un code par appareil · 5 minutes pour associer · 15 minutes par session · Ctrl+C pour arrêter.",
            flush=True,
        )

    with socket.socket() as sock:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((args.bind, 8787))
            sock.listen()
        except OSError:
            parser.error(
                "Adresse indisponible ou port 8787 occupé. Vérifie l’adresse du banc et arrête le studio avant de réessayer."
            )
        web.run_app(
            service,
            sock=sock,
            ssl_context=tls,
            access_log=None,
            print=announce,
        )


if __name__ == "__main__":
    main()
