"""Loopback HTTP fixtures and reproducible scoring of the V16 CPU reference."""

import asyncio
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from engine import pc_compare as comparison
from engine import pc_ollama as adapter


class ProbeScoring(unittest.TestCase):
    def test_strict_and_accepted_reference(self):
        actual = [
            "Charlotte Brontë.",
            "7",
            "631",
            "The capital of Portugal is Lisbon.",
            "6 boxes can fit 6 cards.",
            "Order 294.",
            "北京。",
            "5箱共有45个盒子。",
            "批号735。",
        ]
        first = [1425, 1490, 1919, 1271, 1350, 1784, 1297, 1303, 1612]
        total = [1933, 1562, 2094, 1685, 1873, 2199, 1450, 1991, 2029]
        probes = comparison.PROBES
        self.assertEqual([q.lang for q in probes], ["fr"] * 3 + ["en"] * 3 + ["zh"] * 3)
        self.assertTrue(all(p.score(p.expected) == "exact" for p in probes))
        samples = [
            (q.score(a), f / 1000, d / 1000)
            for q, a, f, d in zip(probes, actual, first, total, strict=True)
        ]
        summary = comparison._summary(samples)
        for expected in [
            "6/9 réponses reconnues",
            "2/9 au format",
            "0/9 reconnues sous",
            "1425.0 ms",
            "1933.0 ms",
            "2199.0 ms",
        ]:
            self.assertIn(expected, summary)
        self.assertTrue(all(len(p.messages()) == 4 for p in probes[2::3]))
        self.assertEqual(probes[0].score("Ce n’est pas Victor Hugo."), "non reconnu")
        self.assertEqual(probes[6].score("不是北京。"), "non reconnu")
        self.assertEqual(probes[1].score("８４。"), "exact")
        self.assertEqual(probes[1].score("184"), "non reconnu")
        self.assertEqual(probes[3].score("Lisbon or Paris"), "non reconnu")

    def test_late_exact_match_or_fast_error_is_not_a_timely_success(self):
        samples = [
            ("exact", 0.01, comparison.DEADLINE),
            ("équivalent", 0.01, 0.02),
            ("non reconnu", 0.01, 0.02),
        ]
        text = comparison._summary(samples)
        self.assertIn("3/9 générations", text)
        self.assertIn("1/9 reconnues sous", text)


class Compare(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tagged = True
        self.drop = False
        self.calls = 0
        self.tags = [
            {
                "name": name,
                "model": name,
                "digest": digest,
                "size": 500,
                "size_vram": 500,
            }
            for name, digest in adapter._MANIFESTS.items()
        ]

        async def handler(request):
            if request.path == "/api/tags" or request.path == "/api/ps":
                return web.json_response({"models": self.tags if self.tagged else []})
            if request.path != "/api/generate" or request.method != "POST":
                raise web.HTTPNotFound()
            item = await request.json()
            model = item["model"]
            response = "ok"
            if item["options"]["num_predict"] != 8:
                self.calls += 1
                if self.drop and self.calls % 9 == 2:
                    return web.Response(status=500, text="Failure private text")
                probe = next(
                    p for p in comparison.PROBES if p.question in item["prompt"]
                )
                response = probe.expected
            return web.Response(
                text=json.dumps({"model": model, "response": response, "done": True})
                + "\n",
                content_type="application/x-ndjson",
            )

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", handler)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        self.enterContext(
            patch.object(adapter, "_ORIGIN", str(server.make_url("/")).rstrip("/"))
        )
        self.http = await self.enterAsyncContext(
            aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar())
        )
        self.output = self.enterContext(redirect_stdout(io.StringIO()))

    async def test_27_replays_real_http_but_simulated_model(self):
        self.assertEqual(await comparison.compare(self.http), 0)
        self.assertEqual(self.calls, 27)
        text = self.output.getvalue()
        self.assertEqual(text.count("9/9 au format"), 3)
        self.assertNotIn("Victor Hugo", text)
        self.assertNotIn("Misérables", text)

    async def test_unavailable_candidates_not_reported_as_success(self):
        self.tagged = False
        self.assertEqual(await comparison.compare(self.http), 2)
        self.assertEqual(self.output.getvalue().count("Modèle absent"), 3)
        self.assertEqual(self.calls, 0)
        self.tagged = True
        self.tags[0]["digest"] = "wrong"
        self.tags[1]["size_vram"] = 0
        self.drop = True
        self.assertEqual(await comparison.compare(self.http), 2)
        self.assertEqual(self.calls, 9)
        text = self.output.getvalue()
        self.assertIn("incompatible", text)
        self.assertIn("mémoire GPU", text)
        self.assertIn("8/9 générations", text)
        self.assertNotIn("private", text)

    async def test_cancellation_does_not_start_the_next_model(self):
        async def cancel(*args):
            raise asyncio.CancelledError

        with self.assertRaises(asyncio.CancelledError):
            await comparison.compare(self.http, cancel)
        self.assertNotIn("qwen3:4b-instruct", self.output.getvalue())
