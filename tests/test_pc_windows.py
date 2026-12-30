"""Portable agent checks. Native DPAPI and process tests live in pc-win.ps1."""

import asyncio
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web
from aiohttp.test_utils import TestServer

from scripts import pc_agent as agent

ORIGIN = "https://voice.example.org:8443"
CODE = "c" * 43
CREDENTIAL = {"token": "t" * 43, "pcId": "a" * 32, "expires": 4102444800}
LINK = {**CREDENTIAL, "name": "Bureau", "server": ORIGIN}


class Association(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.target = (
            Path(self.enterContext(tempfile.TemporaryDirectory())) / "link.json"
        )
        self.enterContext(patch.object(agent, "path", return_value=self.target))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))

    def tearDown(self):
        self.assertNotIn(CODE, self.output.getvalue())
        self.assertNotIn(CREDENTIAL["token"], self.output.getvalue())

    def test_https_origin_only(self):
        self.assertEqual(agent.origin(ORIGIN + "/"), ORIGIN)
        self.assertEqual(
            agent.origin("https://pc.example.org"), "https://pc.example.org"
        )
        for value in (
            None,
            "http://localhost",
            "https://",
            "https://name@pc.example.org",
            "https://pc.example.org:65536",
            "https://pc.example.org:0",
            ORIGIN + "/api",
            ORIGIN + "?token=x",
            ORIGIN + "#fragment",
            ORIGIN + "\n",
            ORIGIN + "\\other",
            ORIGIN + "//",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                agent.origin(value)

    async def pair(self, interactive=True):
        args = ["agent", "pair", "--server", ORIGIN, "--device", LINK["name"]]
        with (
            patch.object(sys, "argv", args),
            patch.object(sys, "stdin", Mock(isatty=lambda: interactive)),
        ):
            return await agent.main()

    async def test_no_prompt_on_redirected_input_or_existing_link(self):
        with patch.object(agent.getpass, "getpass") as prompt:
            with self.assertRaises(ValueError):
                await self.pair(interactive=False)
            self.target.write_bytes(b"existing")
            with self.assertRaises(ValueError):
                await self.pair()
            prompt.assert_not_called()
            self.assertEqual(self.target.read_bytes(), b"existing")

    async def test_local_storage_failure_revokes_claim(self):
        with (
            patch.object(agent.getpass, "getpass", return_value=CODE),
            patch.object(agent, "link_pc", return_value=LINK) as claim,
            patch.object(agent, "protect", side_effect=OSError("DPAPI unavailable")),
            patch.object(agent, "unlink_pc", return_value=True) as revoke,
            self.assertRaises(OSError),
        ):
            await self.pair()
        self.assertEqual(claim.await_args.args[1:], (ORIGIN, CODE, LINK["name"]))
        self.assertEqual(revoke.await_args.args[-1], LINK)
        self.assertFalse(self.target.exists())

    async def test_offline_unpair_deletes_local_link_and_warns(self):
        self.target.write_bytes(b"opaque")
        with (
            patch.object(sys, "argv", ["agent", "unpair"]),
            patch.object(agent, "load", return_value=LINK),
            patch.object(agent, "unlink_pc", side_effect=TimeoutError),
        ):
            self.assertEqual(await agent.main(), 0)
        self.assertFalse(self.target.exists())
        self.assertIn("VPS", self.output.getvalue())

    async def test_expired_link_never_probes_gpu_or_connects(self):
        self.target.write_bytes(b"opaque")
        with (
            patch.object(agent, "load", return_value={**LINK, "expires": 1}),
            patch.object(agent, "OllamaGPU", return_value=AsyncMock()) as gpu,
            patch.object(agent, "join") as join,
        ):
            self.assertEqual(await agent.run_agent(), 0)
        gpu.return_value.ready.assert_not_awaited()
        join.assert_not_awaited()


class LocalTransport(unittest.IsolatedAsyncioTestCase):
    """Loopback HTTP at the transport boundary only, with disposable credentials."""

    async def asyncSetUp(self):
        self.seen = []
        self.redirect = False
        self.reply = CREDENTIAL

        async def handler(request):
            self.seen.append(
                (
                    request.method,
                    request.path_qs,
                    request.headers.get("Authorization"),
                    request.headers.get("Cookie"),
                    await request.json() if request.can_read_body else None,
                )
            )
            if self.redirect and request.path != "/unexpected":
                return web.Response(status=307, headers={"Location": "/unexpected"})
            response = web.json_response(self.reply)
            response.set_cookie("irrelevant", "ignore")
            return response

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", handler)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        self.url = str(server.make_url("/")).rstrip("/")
        self.link = {**LINK, "server": self.url}
        self.http = await self.enterAsyncContext(agent.connection())

    async def claim(self):
        return await agent.link_pc(self.http, self.url, CODE, LINK["name"])

    async def test_scoped_bearers_no_cookie_or_server_override(self):
        self.reply = {
            **CREDENTIAL,
            "server": "https://unexpected.invalid",
            "name": "other",
        }
        self.assertFalse(self.http.trust_env)
        self.assertEqual(await self.claim(), self.link)
        self.assertTrue(await agent.unlink_pc(self.http, self.link))
        self.assertEqual(
            self.seen,
            [
                ("POST", "/v1/pc/link", "Bearer " + CODE, None, {"name": LINK["name"]}),
                ("DELETE", "/v1/pc/link", "Bearer " + LINK["token"], None, None),
            ],
        )

    async def test_redirect_blocked_on_claim_unlink_and_websocket(self):
        self.redirect = True
        with self.assertRaises(ValueError):
            await self.claim()
        self.assertFalse(await agent.unlink_pc(self.http, self.link))
        with self.assertRaises(ValueError):
            await agent.join(self.http, self.link, None, lambda: True)
        self.assertEqual(
            [request[:2] for request in self.seen],
            [("POST", "/v1/pc/link"), ("DELETE", "/v1/pc/link"), ("GET", "/v1/pc/ws")],
        )
        self.assertEqual(self.seen[-1][2], "Bearer " + LINK["token"])

    async def test_invalid_claim_never_leaves_pc(self):
        for code, name in ((CODE[:-1], "Bureau"), (CODE, "PC\nTest")):
            with self.assertRaises(ValueError):
                await agent.link_pc(self.http, self.url, code, name)
        self.assertFalse(self.seen)

    async def test_reject_oversized_or_invalid_credentials(self):
        for change in (
            {"token": "bad"},
            {"pcId": "bad"},
            {"expires": True},
            {"extra": "x" * 3000},
        ):
            self.reply = {**CREDENTIAL, **change}
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                await self.claim()

    async def test_real_websocket_busy_cancel_next_turn_and_invalid_job(self):
        started = asyncio.Event()
        cancelled = asyncio.Event()
        received = []
        calls = []

        def job(digit):
            return {
                "type": "generate",
                "id": digit * 32,
                "messages": [
                    {"role": "system", "content": "Réponds en français."},
                    {"role": "user", "content": digit},
                ],
                "draft": False,
            }

        async def tokens(messages, draft):
            calls.append(messages[-1]["content"])
            if len(calls) == 1:
                try:
                    yield "Partial answer"
                    started.set()
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()
            else:
                yield "Bon"
                yield "jour."

        async def session(request):
            socket = web.WebSocketResponse()
            await socket.prepare(request)
            try:
                received.append(await socket.receive_json())
                await socket.send_json(job("1"))
                await started.wait()
                await socket.send_json(job("2"))
                received.append(await socket.receive_json())
                await socket.send_json({"type": "cancel", "id": "1" * 32})
                await socket.send_json(job("3"))
                received.append(await socket.receive_json())
                # A non-protocol field must end the session before inference.
                await socket.send_json({**job("4"), "url": "https://example.invalid"})
                async for message in socket:
                    if message.json()["type"] != "state":
                        received.append(message.json())
            finally:
                await socket.close()
            return socket

        app = web.Application()
        app.router.add_get("/v1/pc/ws", session)
        server = await self.enterAsyncContext(
            TestServer(app, handler_cancellation=True)
        )
        link = {**LINK, "server": str(server.make_url("/")).rstrip("/")}
        gpu = Mock(ready=AsyncMock(return_value=True), tokens=tokens)
        with redirect_stdout(io.StringIO()):
            async with asyncio.timeout(5):
                await agent.join(self.http, link, gpu, lambda: True)
        self.assertTrue(cancelled.is_set())
        self.assertEqual(calls, ["1", "3"])
        self.assertEqual(
            received,
            [
                {"type": "state", "ready": True, "model": agent.MODEL},
                {"type": "failed", "id": "2" * 32},
                {
                    "type": "result",
                    "id": "3" * 32,
                    "text": "Bonjour.",
                    "model": agent.MODEL,
                },
            ],
        )


class LocalBenchmark(unittest.IsolatedAsyncioTestCase):
    async def test_config_without_reading_account_or_network(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home)
            (folder / "Runtime").mkdir()
            with (
                patch.object(agent, "user_directory", return_value=folder),
                patch.object(agent, "path", side_effect=AssertionError),
                patch.object(agent.sys, "platform", "win32"),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(agent.options(), (agent.MODEL, False))
                self.assertEqual(agent.configure("qwen3:4b-instruct", True), 0)
                self.assertEqual(agent.options(), ("qwen3:4b-instruct", True))
                with self.assertRaises(ValueError):
                    agent.configure("http://server", True)
                agent.settings_file().write_text(
                    '{"model":"qwen3:0.6b","audio":"true"}'
                )
                with self.assertRaises(ValueError):
                    agent.options()

    async def test_no_association_no_microphone_no_response_logs(self):
        class Fixture:
            async def warm(self):
                return True

            async def tokens(self, messages, draft):
                self.calls += 1
                yield "Private marker."
                if self.calls == 2:
                    raise RuntimeError("Private error.")

        gpu = Fixture()
        gpu.calls = 0
        output = io.StringIO()
        with (
            patch.object(agent, "OllamaGPU", return_value=gpu),
            patch.object(agent, "path", side_effect=AssertionError),
            patch.object(sys, "argv", ["agent", "benchmark"]),
            redirect_stdout(output),
        ):
            self.assertEqual(await agent.main(), 2)
        self.assertEqual(gpu.calls, 6)
        self.assertNotIn("Private", output.getvalue())
        self.assertIn("1 échec", output.getvalue())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(await agent.benchmark(gpu), 0)
            self.assertEqual(
                await agent.benchmark(AsyncMock(warm=AsyncMock(return_value=False))), 2
            )
