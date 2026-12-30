"""Loopback HTTP and WS contracts for an application with two signed-in users."""

import asyncio
import json
import secrets
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestClient, TestServer

from engine.server import app_for
from examples.private_sdk.broker import install_ticket_broker


class PrivateSDK(unittest.IsolatedAsyncioTestCase):
    async def serve(self, app):
        client = TestClient(TestServer(app))
        self.addAsyncCleanup(client.close)
        await client.start_server()
        return client

    async def asyncSetUp(self):
        self.keys = {
            account: secrets.token_urlsafe(32) for account in ("alpha", "beta")
        }
        self.access = {"left": "alpha", "right": "beta"}
        self.origin = "https://app.example.test"
        self.headers = {"Origin": self.origin}
        self.body = {"botId": "atelier", "mode": "call", "consent": True}
        self.checked = []

        async def authorize(request, bot, mode):
            account = self.access.get(request.cookies.get("session"))
            self.checked.append((account, bot, mode))
            if (
                account
                and bot == "atelier"
                and not (account == "beta" and mode == "dictation")
            ):
                return self.keys[account]
            return None

        self.authorize = authorize
        self.enterContext(
            patch(
                "engine.session.voices",
                return_value=[
                    {
                        "id": "test",
                        "lang": "fr",
                        "provider": "fixture",
                        "available": True,
                    }
                ],
            )
        )
        self.studio = await self.serve(
            app_for(
                self.keys,
                ":memory:",
                providers=SimpleNamespace(stt="fixture", llm="fixture"),
            )
        )
        self.host = await self.application(self.studio)

    async def application(self, upstream):
        app = web.Application()
        self.revoke = install_ticket_broker(
            app,
            origin=self.origin,
            engine=str(upstream.make_url("/")).rstrip("/"),
            authorize=self.authorize,
        )
        return await self.serve(app)

    async def issue(self, session, mode="call"):
        async with self.host.post(
            "/api/voice/ticket",
            json={**self.body, "mode": mode},
            headers=self.headers,
            cookies={"session": session},
        ) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            data = await response.json()
            self.assertEqual(set(data), {"ticket"})
            self.assertNotIn(data["ticket"], self.keys.values())
            return data["ticket"]

    async def connect(self, token, style, *, mode="call", closes=None):
        ws = await self.studio.ws_connect("/v1/voice/atelier")
        self.addAsyncCleanup(ws.close)
        await ws.send_json(
            {
                "type": "hello",
                "ticket": token,
                "sampleRate": 16000,
                "mode": mode,
                "lang": "fr",
                "voice": "test",
                "style": style,
            }
        )
        if closes:
            frame = await ws.receive(timeout=2)
            self.assertEqual((frame.type, frame.data), (WSMsgType.CLOSE, closes))
        else:
            ready = await ws.receive_json(timeout=2)
            self.assertEqual((ready["type"], ready["mode"]), ("ready", mode))
        return ws

    async def test_real_ticket_is_single_use_scoped_and_rechecked_after_disconnect(
        self,
    ):
        left, right = await asyncio.gather(self.issue("left"), self.issue("right"))
        self.assertNotEqual(left, right)
        a, b = await asyncio.gather(
            self.connect(left, "calm"), self.connect(right, "warm")
        )
        for account, style in (("alpha", "calm"), ("beta", "warm")):
            async with self.studio.get(
                "/v1/me/atelier",
                headers={"Authorization": "Bearer " + self.keys[account]},
            ) as response:
                self.assertEqual((await response.json())["style"], style)
        await a.close()
        await self.connect(left, "calm", closes=4401)
        renewed = await self.issue("left")
        self.assertNotEqual(left, renewed)
        again = await self.connect(renewed, "calm")
        await again.close()
        await self.connect(await self.issue("left", "dictation"), "warm", closes=4403)
        await self.connect("invalid", "warm", closes=4401)
        await self.connect(await self.issue("right", "preview"), "warm", mode="preview")
        self.access.pop("left")
        for session, mode in [("left", "call"), ("right", "dictation")]:
            async with self.host.post(
                "/api/voice/ticket",
                json={**self.body, "mode": mode},
                headers=self.headers,
                cookies={"session": session},
            ) as response:
                self.assertEqual(response.status, 403)
                self.assertEqual(await response.json(), {})
        self.assertFalse(b.closed)
        self.assertIn((None, "atelier", "call"), self.checked)

    async def test_explicit_origin_scope_and_consent_are_required(self):
        for headers, extra in [
            ({}, {}),
            ({"Origin": "https://other.example.test"}, {}),
            ({**self.headers, "Sec-Fetch-Site": "cross-site"}, {}),
            (self.headers, {"consent": 1}),
            (self.headers, {"mode": "other"}),
            (self.headers, {"direct": True}),
            (self.headers, {"account": "beta"}),
            (self.headers, {"botId": "a/b"}),
        ]:
            async with self.host.post(
                "/api/voice/ticket",
                json={**self.body, **extra},
                headers=headers,
                cookies={"session": "left"},
            ) as response:
                self.assertIn(response.status, (400, 403))
                self.assertEqual(await response.json(), {})
        self.assertFalse(self.checked)
        async with self.host.post(
            "/api/voice/ticket",
            json={**self.body, "botId": "private"},
            headers=self.headers,
            cookies={"session": "left"},
        ) as denied:
            self.assertEqual(denied.status, 403)

    async def test_upstream_private_fields_redirects_and_quota(self):
        seen = []
        token = secrets.token_urlsafe(32)

        async def issue(req):
            seen.append(
                (
                    req.headers.get("Authorization"),
                    req.headers.get("Cookie"),
                    await req.json(),
                )
            )
            data = {
                "account": "alpha",
                "preferences": {"private": True},
                "ticket": token,
            }
            if len(seen) == 1:
                return web.json_response(data)
            if len(seen) == 2:
                return web.json_response(
                    data, status=307, headers={"Location": "/redirect"}
                )
            if len(seen) == 3:
                return web.json_response(data, status=429)
            if len(seen) == 4:
                return web.json_response(data, status=409)
            return web.json_response({"ticket": self.keys["alpha"]})

        app = web.Application()
        app.router.add_post("/v1/tickets", issue)
        app.router.add_post("/redirect", issue)
        host = await self.application(await self.serve(app))
        for status in (200, 502, 429, 403, 502):
            async with host.post(
                "/api/voice/ticket",
                json=self.body,
                headers={**self.headers, "Authorization": "Bearer ignored"},
                cookies={"session": "left"},
            ) as response:
                self.assertEqual(response.status, status)
                self.assertEqual(
                    await response.json(), {"ticket": token} if status == 200 else {}
                )
        self.assertEqual(seen, [("Bearer " + self.keys["alpha"], None, self.body)] * 5)

    async def test_revoke_pending_and_active_only_for_calling_account(self):
        active = await self.connect(await self.issue("left"), "calm")
        other = await self.connect(await self.issue("right"), "warm")
        unused = await self.issue("left", "preview")
        protected = await self.issue("right", "preview")
        auth = {"Authorization": "Bearer " + self.keys["alpha"]}
        async with self.studio.post(
            "/v1/learning/atelier", headers=auth, json={"action": "enable"}
        ) as enabled:
            self.assertEqual(enabled.status, 200)
            book = await enabled.json()

        self.access.pop("left")
        _, closed = await asyncio.gather(
            self.revoke(self.keys["alpha"]), active.receive(timeout=3)
        )
        self.assertEqual((closed.type, closed.data), (WSMsgType.CLOSE, 4403))
        await self.connect(unused, "calm", mode="preview", closes=4401)
        await other.send_json({"type": "interrupt", "ack": 17})
        event = await other.receive_json(timeout=2)
        self.assertEqual((event["type"], event["ack"]), ("barge_in", 17))
        await self.connect(protected, "warm", mode="preview")
        async with self.studio.get("/v1/me/atelier", headers=auth) as prefs:
            self.assertEqual((await prefs.json())["style"], "calm")
        async with self.studio.get("/v1/learning/atelier", headers=auth) as answer:
            self.assertEqual((await answer.json())["enabled"], book["enabled"])
        # Credentials stay on the backend, which may authorize a fresh login.
        self.access["left"] = "alpha"
        await self.connect(await self.issue("left"), "calm")

    async def test_revoke_is_bearer_only_and_has_no_target_selector(self):
        path = "/v1/me/revoke"
        auth = {"Authorization": "Bearer " + self.keys["alpha"]}
        for headers, options, expected in [
            ({}, {}, 401),
            (auth, {"params": {"account": "beta"}}, 400),
            (auth, {"json": {"account": "beta"}}, 400),
            (auth, {}, 200),
            (auth, {}, 200),
        ]:
            async with self.studio.post(path, headers=headers, **options) as response:
                self.assertEqual(response.status, expected)
                if expected == 200:
                    self.assertEqual(await response.json(), {"revoked": True})

    async def test_revoke_during_real_streaming_ticket_body_is_scoped(self):
        reading = asyncio.Event()
        release = asyncio.Event()
        original = web.Request.json
        readers = 0

        async def watch(request, *args, **kwargs):
            nonlocal readers
            if request.path == "/v1/tickets":
                readers += 1
                if readers == 2:
                    reading.set()
            return await original(request, *args, **kwargs)

        async def body():
            yield b'{"botId":"atelier","mode":"call",'
            await release.wait()
            yield b'"consent":true}'

        async def post(account):
            headers = {
                "Authorization": "Bearer " + self.keys[account],
                "Content-Type": "application/json",
            }
            async with self.studio.post(
                "/v1/tickets", headers=headers, data=body()
            ) as result:
                if result.status == 200:
                    self.assertIn("ticket", await result.json())
                return result.status

        with patch.object(web.Request, "json", watch):
            pending = asyncio.gather(post("alpha"), post("beta"))
            try:
                await asyncio.wait_for(reading.wait(), 2)
                await self.revoke(self.keys["alpha"])
            finally:
                release.set()
            self.assertEqual(await pending, [409, 200])

    async def test_revoke_during_application_authorization(self):
        entered = asyncio.Event()
        release = asyncio.Event()

        async def delayed(request, bot, mode):
            key = self.keys[self.access[request.cookies["session"]]]
            entered.set()
            await release.wait()
            return key

        self.authorize = delayed
        app = await self.application(self.studio)

        async def pending():
            async with app.post(
                "/api/voice/ticket",
                headers=self.headers,
                json=self.body,
                cookies={"session": "left"},
            ) as result:
                self.assertEqual(result.status, 403)
                self.assertEqual(await result.json(), {})

        task = asyncio.create_task(pending())
        try:
            await asyncio.wait_for(entered.wait(), 2)
            self.access.pop("left")
            await self.revoke(self.keys["alpha"])
        finally:
            release.set()
        await task

    async def test_revoke_while_granted_ticket_is_still_on_the_way(self):
        issued = asyncio.Event()
        release = asyncio.Event()
        order = []
        token = None

        @web.middleware
        async def hold_reply(request, handler):
            nonlocal token
            response = await handler(request)
            order.append(request.path)
            if request.path == "/v1/tickets":
                token = json.loads(response.text)["ticket"]
                issued.set()
                await release.wait()
            return response

        studio = app_for(
            self.keys,
            ":memory:",
            providers=SimpleNamespace(stt="fixture", llm="fixture"),
        )
        studio.middlewares.append(hold_reply)
        self.studio = await self.serve(studio)
        app = await self.application(self.studio)

        async def pending():
            async with app.post(
                "/api/voice/ticket",
                headers=self.headers,
                json=self.body,
                cookies={"session": "left"},
            ) as result:
                self.assertEqual(result.status, 403)
                self.assertEqual(await result.json(), {})

        task = asyncio.create_task(pending())
        try:
            await asyncio.wait_for(issued.wait(), 2)
            self.access.pop("left")
            revocation = asyncio.create_task(self.revoke(self.keys["alpha"]))
            await asyncio.sleep(0)
            self.assertFalse(revocation.done())
        finally:
            release.set()
        await asyncio.gather(task, revocation)
        self.assertEqual(order, ["/v1/tickets", "/v1/me/revoke"])
        await self.connect(token, "calm", closes=4401)

    async def test_revoke_refuses_unconfirmed_upstream(self):
        invalid = [
            {"revoked": False},
            {"revoked": 1},
            {"revoked": True, "extra": "private"},
            {},
            [True],
        ]
        replies = iter(invalid)

        async def malformed(req):
            return web.json_response(next(replies))

        app = web.Application()
        app.router.add_post("/v1/me/revoke", malformed)
        await self.application(await self.serve(app))
        for payload in invalid:
            with self.subTest(payload=payload), self.assertRaises(RuntimeError):
                await self.revoke(self.keys["alpha"])

    async def test_invalid_engine_destinations_are_rejected_on_setup(self):
        for value in (
            "http://example.test",
            "https://x:y@example.test",
            "https://example.test/path",
        ):
            with self.assertRaises(ValueError):
                install_ticket_broker(
                    web.Application(),
                    origin=self.origin,
                    engine=value,
                    authorize=self.authorize,
                )
