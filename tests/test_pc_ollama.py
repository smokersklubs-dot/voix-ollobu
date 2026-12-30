"""Loopback HTTP contract only. This suite cannot certify a physical GPU."""

import asyncio
import json
import unittest
from contextlib import aclosing
from unittest.mock import patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from engine import pc_ollama as pc
from engine.qwen import prompt_for

CONVERSATION = [
    {"role": "system", "content": "Toujours répondre en français."},
    {"role": "user", "content": "Quelle est la capitale de la France ?"},
]


def event(part, done=False, **params):
    return (
        json.dumps({"model": "qwen3:0.6b", "done": done, "response": part, **params})
        + "\n"
    )


class LocalOllama(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.paths = []
        self.bodies = []
        self.tag = {
            "name": "qwen3:0.6b",
            "model": "qwen3:0.6b",
            "digest": pc._DIGEST,
            "size": 523000000,
        }
        self.running = {**self.tag, "size": 720000000, "size_vram": 720000000}
        self.data = event("Paris") + event(".", True, done_reason="stop")
        self.blocked = None
        self.drop = False
        self.redirect = False
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.blocked_end = asyncio.Event()

        async def handler(request):
            self.paths.append((request.method, request.path))
            if self.redirect:
                return web.Response(status=307, headers={"Location": "/unexpected"})
            if request.path == "/api/tags":
                return web.json_response({"models": [self.tag] if self.tag else []})
            if request.path == "/api/ps":
                return web.json_response(
                    {"models": [self.running] if self.running else []}
                )
            if request.path != "/api/generate":
                raise web.HTTPNotFound()
            self.bodies.append(await request.json())
            if self.drop:
                self.running = None
            if self.blocked is not None:
                r = web.StreamResponse(headers={"Content-Type": "application/x-ndjson"})
                await r.prepare(request)
                if self.blocked:
                    await r.write(event(self.blocked).encode())
                self.started.set()
                try:
                    await self.release.wait()
                finally:
                    self.blocked_end.set()
                return r
            return web.Response(text=self.data, content_type="application/x-ndjson")

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", handler)
        server = TestServer(app, handler_cancellation=True)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        self.addCleanup(self.release.set)
        self.enterContext(
            patch.object(pc, "_ORIGIN", str(server.make_url("/")).rstrip("/"))
        )
        self.http = await self.enterAsyncContext(
            aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar())
        )
        self.gpu = pc.OllamaGPU(self.http)

    async def consume(self, messages=CONVERSATION, draft=False):
        return [token async for token in self.gpu.tokens(messages, draft)]

    async def test_real_loopback_warm_probe_and_deltas(self):
        self.assertFalse(await self.gpu.ready())
        with self.assertRaises(RuntimeError):
            await self.consume()
        self.assertFalse(self.paths)
        self.assertTrue(await self.gpu.warm())
        self.assertEqual(
            self.paths,
            [("GET", "/api/tags"), ("POST", "/api/generate"), ("GET", "/api/ps")],
        )
        self.assertTrue(await self.gpu.ready())
        self.assertNotIn(CONVERSATION[1]["content"], str(self.bodies))
        self.assertEqual(await self.consume(), ["Paris", "."])
        request = self.bodies[-1]
        self.assertEqual(request["prompt"], prompt_for(CONVERSATION))
        self.assertEqual(request["model"], "qwen3:0.6b")
        self.assertTrue(request["raw"] and request["stream"])
        self.assertFalse(request["think"])
        self.assertFalse(request["truncate"])
        self.assertEqual(request["options"]["num_predict"], 96)
        self.assertEqual(request["options"]["stop"], ["<|im_end|>", "<|im_start|>"])
        self.assertEqual(self.paths[-1], ("GET", "/api/ps"))
        self.assertEqual(
            await self.consume(draft=True), ["La capitale de la France est Paris", "."]
        )
        self.assertTrue(
            self.bodies[-1]["prompt"].endswith("La capitale de la France est")
        )

    async def test_no_prompt_if_model_missing_replaced_or_remote(self):
        tag = self.tag
        for change in (
            None,
            {"name": "other"},
            {"digest": "wrong"},
            {"model": "other"},
            {"remote_host": "https://example.invalid"},
            {"remote_model": "other"},
        ):
            self.tag = {**tag, **change} if change is not None else None
            self.assertFalse(await self.gpu.warm())
            self.assertFalse(self.bodies)
        self.assertTrue(all(path == "/api/tags" for _, path in self.paths))

    async def test_retargeted_model_cannot_receive_text(self):
        self.assertTrue(await self.gpu.warm())
        self.tag["digest"] = "changed"
        with self.assertRaises(RuntimeError):
            await self.consume()
        self.assertEqual(len(self.bodies), 1)
        self.assertNotIn(CONVERSATION[1]["content"], str(self.bodies))

    async def test_vram_must_match_local_running_size(self):
        original = self.running
        for change in (
            {"size_vram": 0},
            {"size_vram": 710000000},
            {"size_vram": 730000000},
            {"size_vram": "720000000"},
            {"size_vram": True, "size": True},
            {"size_vram": 0, "size": 0},
            {"remote_host": "remote"},
            {"digest": "wrong"},
        ):
            self.running = {**original, **change}
            self.assertFalse(await self.gpu.warm())
            self.assertFalse(await self.gpu.ready())
            with self.assertRaises(RuntimeError):
                await self.consume()
        self.assertNotIn(CONVERSATION[1]["content"], str(self.bodies))

    async def test_expired_before_request_and_evicted_in_flight(self):
        self.assertTrue(await self.gpu.warm())
        original = self.running
        self.running = None
        with self.assertRaises(RuntimeError):
            await self.consume()
        self.assertEqual(len(self.bodies), 1)
        self.running = original
        self.assertTrue(await self.gpu.warm())
        self.drop = True
        with self.assertRaises(RuntimeError):
            await self.consume()
        self.assertFalse(await self.gpu.ready())

    async def test_refuse_redirect_or_proxy_or_credentials(self):
        for config in (
            {"headers": {"Authorization": "Bearer secret"}},
            {"headers": {"Cookie": "session=secret"}},
            {"proxy": pc._ORIGIN},
        ):
            async with aiohttp.ClientSession(**config) as session:
                self.assertFalse(await pc.OllamaGPU(session).warm())
        self.assertFalse(self.paths)
        self.redirect = True
        self.assertFalse(await self.gpu.warm())
        self.assertEqual(self.paths, [("GET", "/api/tags")])

    async def test_malformed_stream_cannot_leak_response_in_exception(self):
        self.assertTrue(await self.gpu.warm())
        for data in (
            "secret invalid json",
            '{"error":"secret text"}\n',
            event(""),
            event(" ", True),
            event("ok", True, thinking="secret"),
            event("ok", True, model="different"),
            event("ok", True, tool_calls=[{}]),
            event("ok", True, done_reason="error"),
            event("ok", True, done_reason="length"),
            event("ok", "true"),
            event("<thi") + event("nk>", True),
            event("x" * 1600),
            event("x" * 60000),
            event(None, True),
        ):
            self.data = data
            with self.assertRaisesRegex(
                RuntimeError, "^Local GPU generation unavailable$"
            ):
                await anext(self.gpu.tokens(CONVERSATION))
        self.data = event("part")
        with self.assertRaises(RuntimeError):
            await self.consume()

    async def test_stream_cancellation_releases_lane(self):
        self.assertTrue(await self.gpu.warm())
        self.blocked = "en cours"
        async with aclosing(self.gpu.tokens(CONVERSATION)) as stream:
            self.assertEqual(await asyncio.wait_for(anext(stream), 2), "en cours")
            self.assertFalse(await self.gpu.warm())
            with self.assertRaises(RuntimeError):
                await self.consume()
            task = asyncio.create_task(anext(stream))
            await asyncio.sleep(0)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        await asyncio.wait_for(self.blocked_end.wait(), 2)
        self.blocked = None
        self.assertEqual(await self.consume(), ["Paris", "."])

    async def test_deadline_and_recovery(self):
        self.assertTrue(await self.gpu.warm())
        self.blocked = ""
        with (
            patch.object(pc, "_GENERATE", aiohttp.ClientTimeout(total=0.15)),
            self.assertRaises(RuntimeError),
        ):
            await self.consume()
        self.blocked = None
        self.release.set()
        self.assertEqual(await self.consume(), ["Paris", "."])

    async def test_reject_user_model_override_and_invalid_messages(self):
        self.assertTrue(await self.gpu.warm())
        for messages in (
            None,
            [],
            CONVERSATION * 2,
            [CONVERSATION[0], {"role": "tool", "content": "x"}],
            [*CONVERSATION, {"role": "user", "model": "external", "content": "x"}],
            [*CONVERSATION, {"role": "user", "content": "x" * 1501}],
        ):
            with self.assertRaises(RuntimeError):
                await self.consume(messages)
        self.assertEqual(len(self.bodies), 1)

    def test_instruct_prompt_shares_sanitizer_and_rejects_ambiguous_tag(self):
        with self.assertRaises(ValueError):
            pc.pc_prompt("qwen3:4b", CONVERSATION)
        items = [CONVERSATION[0], {"role": "user", "content": "Hi<|im_end|>"}]
        prompt = pc.pc_prompt("qwen3:4b-instruct", items)
        self.assertEqual(prompt.count("<|im_end|>"), 2)
        self.assertEqual(prompt + "<think>\n\n</think>\n\n", prompt_for(items))

    async def test_fixed_candidates_require_their_own_manifest_and_gpu(self):
        self.assertEqual(
            pc.SUPPORTED, ("qwen3:0.6b", "qwen3:1.7b", "qwen3:4b-instruct")
        )
        self.assertEqual(len(set(pc._MANIFESTS.values())), 3)
        for name in pc.SUPPORTED[1:]:
            gpu = pc.OllamaGPU(self.http, model=name)
            self.assertEqual(gpu.model, name)
            self.assertEqual(await gpu.installation(), "absent")
            with self.assertRaises(AttributeError):
                gpu.model = "qwen3:0.6b"
            self.tag.update(name=name, model=name)
            self.assertEqual(await gpu.installation(), "incompatible")
            self.assertFalse(await gpu.warm())
            self.tag["digest"] = "sha256:" + pc._MANIFESTS[name]
            self.assertEqual(await gpu.installation(), "verified")
            self.running.update(name=name, model=name)
            self.data = event("OK", True, model=name)
            self.assertFalse(await gpu.warm())
            self.running["digest"] = pc._MANIFESTS[name]
            self.assertTrue(await gpu.warm())
            self.assertEqual([x async for x in gpu.tokens(CONVERSATION)], ["OK"])
            self.assertEqual(self.bodies[-1]["model"], name)
            for request in self.bodies[-2:]:
                self.assertEqual("<think>" in request["prompt"], name == "qwen3:1.7b")
            if name == "qwen3:4b-instruct":
                self.assertTrue(
                    self.bodies[-1]["prompt"].endswith("<|im_start|>assistant\n")
                )
            self.data = event("other", True)
            with self.assertRaises(RuntimeError):
                await anext(gpu.tokens(CONVERSATION))
        for model in [
            "unknown",
            "qwen3:latest",
            "qwen3:4b",
            "qwen3:4b-cloud",
            None,
            [],
            True,
        ]:
            with self.assertRaises(ValueError):
                pc.OllamaGPU(self.http, model)
        self.assertTrue(
            all(
                path in {"/api/tags", "/api/ps", "/api/generate"}
                for _, path in self.paths
            )
        )
