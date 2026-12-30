"""Ephemeral device lab. No microphone, user data or external host."""

import asyncio
import os
import socket
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from scripts.telephones import (
    COOKIE,
    Pairing,
    configure,
    local_models,
    secure_origin,
    tls_config,
)
from tests.browser_studio_local import Fixtures

ORIGIN = "https://lab.invalid"
HEADERS = {"Origin": ORIGIN, "Host": "lab.invalid"}


class MobileLab(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {"VOICE_ORIGINS": ORIGIN}))
        self.now = 100
        self.lab = Pairing(ORIGIN, clock=lambda: self.now)
        self.codes = list(self.lab.codes)
        self.client = TestClient(TestServer(self.lab.app(Fixtures())))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def enroll(self, i=0):
        response = await self.client.post(
            "/telephone/associer", json={"code": self.codes[i]}, headers=HEADERS
        )
        self.assertEqual(response.status, 200)
        data = await response.json()
        self.assertEqual(data, {"bot": f"test{i + 1}", "seconds": 900})
        cookie = response.cookies[COOKIE]
        self.assertTrue(
            cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Strict"
        )
        self.assertEqual(cookie["max-age"], "900")
        self.assertNotIn(cookie.value, await response.text())
        return {**HEADERS, "Cookie": COOKIE + "=" + cookie.value}

    async def ticket(self, headers, bot="test1", status=200, **extra):
        body = {"consent": True, "mode": "call", "botId": bot, **extra}
        res = await self.client.post("/v1/tickets", headers=headers, json=body)
        self.assertEqual(res.status, status, await res.text())
        if status == 200:
            payload = await res.json()
            self.assertEqual(set(payload), {"ticket"})
            return payload["ticket"]
        return None

    async def test_no_keys_and_no_personal_routes(self):
        response = await self.client.get("/telephone", headers=HEADERS)
        text = await response.text()
        self.assertIn('id="pairCode"', text)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertIn("wss://lab.invalid", response.headers["Content-Security-Policy"])
        for key in [*self.lab.keys.values(), *self.codes]:
            self.assertNotIn(key, text)
        await self.ticket(HEADERS, status=401)
        h = await self.enroll()
        for path in [
            "/v1/workspace/test1",
            "/v1/learning/test1",
            "/v1/me/test1",
            "/v1/metrics",
            "/v1/voice/test2",
        ]:
            self.assertEqual((await self.client.get(path, headers=h)).status, 403)
        self.assertEqual((await self.client.delete("/v1/me", headers=h)).status, 403)
        await self.ticket(h, status=403, direct=True)
        await self.ticket(h, status=403, consent=False)
        await self.ticket(h, status=403, extra="payload")
        await self.ticket(h, status=403, bot="test2")
        await self.ticket(h, status=200, mode="preview", text="Hello.")
        await self.ticket(h, status=200, mode="dictation")
        await self.ticket(h, status=200)
        await self.ticket(
            {**h, "Authorization": "Bearer " + self.lab.keys["test1"]}, status=403
        )

    async def test_locked_even_before_javascript(self):
        response = await self.client.get("/telephone", headers=HEADERS)
        markup = await response.text()
        self.assertEqual(response.content_type, "text/html")
        self.assertIn('<body data-phone="pair">', markup)
        self.assertIn('<section id="pairing" class="card">', markup)
        self.assertIn('<section class="card access" hidden>', markup)
        self.assertNotIn('type="password"', markup)
        self.assertIn('id="key" type="hidden"', markup)
        self.assertIn('id="pairButton" disabled', markup)
        self.assertIn("Chargement du test", markup)

    async def test_status_never_extends_a_session(self):
        headers = await self.enroll()
        self.now += 875
        response = await self.client.post("/telephone/etat", json={}, headers=headers)
        self.assertEqual(await response.json(), {"bot": "test1", "seconds": 25})
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertFalse(response.cookies)
        self.now += 25
        response = await self.client.post("/telephone/etat", json={}, headers=headers)
        self.assertEqual(response.status, 401)

    async def test_one_time_expiry_and_isolation(self):
        h = await self.enroll()
        denied = await self.client.post(
            "/telephone/associer", json={"code": self.codes[0]}, headers=HEADERS
        )
        self.assertEqual(denied.status, 401)
        other = await self.enroll(1)
        await self.ticket(other, status=403)
        await self.ticket(other, bot="test2")
        self.now += 899
        await self.ticket(h)
        self.now += 1
        await self.ticket(h, status=401)

    async def test_expires_and_rejects_bad_origin(self):
        for headers in [
            {"Host": "lab.invalid"},
            {**HEADERS, "Origin": "https://other.invalid"},
            {**HEADERS, "Host": "other.invalid"},
        ]:
            denied = await self.client.post(
                "/telephone/associer", json={"code": self.codes[0]}, headers=headers
            )
            self.assertEqual(denied.status, 403)
        self.now += 300
        with self.assertRaises(web.HTTPGone):
            self.lab.admit(self.codes[0])

    async def test_guess_limit(self):
        for _ in range(8):
            with self.assertRaises(web.HTTPUnauthorized):
                self.lab.admit("bad")
        with self.assertRaises(web.HTTPTooManyRequests):
            self.lab.admit(self.codes[1])

    async def test_revoke_closes_websocket(self):
        h = await self.enroll()
        ticket = await self.ticket(h)
        async with self.client.ws_connect("/v1/voice/test1", headers=h) as ws:
            await ws.send_json(
                {
                    "type": "hello",
                    "mode": "call",
                    "lang": "en",
                    "voice": "flite-slt",
                    "sampleRate": 16000,
                    "ticket": ticket,
                }
            )
            self.assertEqual((await ws.receive_json())["type"], "ready")
            revoked = await self.client.post("/telephone/quitter", headers=h)
            self.assertEqual(revoked.status, 200)
            async with asyncio.timeout(3):
                await ws.receive()
            self.assertTrue(ws.closed)
        await self.ticket(h, status=401)

    async def test_active_socket_stops_at_deadline(self):
        h = await self.enroll()
        ticket = await self.ticket(h)
        token = next(iter(self.lab.leases))
        self.lab.leases[token] = ("test1", self.now + 0.6)
        async with self.client.ws_connect("/v1/voice/test1", headers=h) as ws:
            await ws.send_json(
                {
                    "type": "hello",
                    "mode": "call",
                    "lang": "en",
                    "voice": "flite-slt",
                    "sampleRate": 16000,
                    "ticket": ticket,
                }
            )
            self.assertEqual((await ws.receive_json())["type"], "ready")
            async with asyncio.timeout(3):
                await ws.receive()
            self.assertTrue(ws.closed)

    async def test_no_second_worker_on_occupied_port(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            ctx = local_models(None, factory=self.fail, port=other.getsockname()[1])
            with self.assertRaisesRegex(RuntimeError, "occupé"):
                await anext(ctx)

    async def test_optional_worker_shutdown(self):
        configure(ORIGIN)
        stopped = asyncio.Event()

        async def shutdown(_):
            stopped.set()

        worker = web.Application()
        worker.on_cleanup.append(shutdown)
        ctx = local_models(None, factory=lambda: worker, port=0)
        await anext(ctx)
        self.assertEqual(os.environ["VOICE_QWEN"], "1")
        self.assertFalse(stopped.is_set())
        await ctx.aclose()
        self.assertTrue(stopped.is_set())

    def test_trusted_origins_and_private_worker(self):
        for bad in [
            "http://lab.invalid",
            "https://user@lab.invalid",
            "https://lab.invalid/path",
            "https://lab.invalid?secret=x",
            "https://lab.invalid:#frag",
            "https://127.0.0.1:0",
        ]:
            with self.assertRaises(ValueError):
                secure_origin(bad)
        self.assertEqual(secure_origin("https://lab.invalid:443/"), ORIGIN)
        for ip in ["0.0.0.0", "203.0.113.1", "192.168.10.5"]:
            with self.assertRaises(ValueError):
                tls_config(ip, None, None)
        self.assertIsNone(tls_config("127.0.0.1", None, None))
        os.environ.update(
            VOICE_WORKSPACE_JSON="blocked",
            VOICE_KEYS_JSON="hidden",
            VOICE_LLM_URL="http://other.invalid:1234",
        )
        configure(ORIGIN)
        self.assertNotIn("VOICE_WORKSPACE_JSON", os.environ)
        self.assertNotIn("VOICE_KEYS_JSON", os.environ)
        self.assertEqual(os.environ["VOICE_LLM_URL"], "http://127.0.0.1:8766")
