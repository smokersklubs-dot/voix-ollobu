"""Loopback HTTP, simulated Ollama responses. No GPU or installed weights needed."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer

from engine import pc_ollama
from engine.pc_compare import PROBES
from scripts import pc_report as report

MODEL = pc_ollama.SUPPORTED[0]
ROOT = Path(__file__).resolve().parents[1]


def fixture():
    models = [
        report._entry(model, "absent", None, ()) for model in pc_ollama.SUPPORTED
    ]
    samples = [
        ("exact", 0.1, 0.549999), ("exact", 0.1, 0.55), ("non reconnu", 0.01, 0.02),
        *[("équivalent", 0.15, 0.6)] * 6,
    ]
    models[0] = report._entry(MODEL, "measured", (123, 123), samples)
    return report._document(models)


class Report(unittest.TestCase):
    def test_strict_complete_text_deadline_and_late_error(self):
        doc = fixture()
        self.assertTrue(report.verify(doc))
        self.assertEqual(doc["models"][0]["summary"], {
            "attempts": 9, "confirmed": 9, "recognized": 8, "recognizedBeforeDeadline": 1,
            "medianFirstTextUs": 150000, "medianCompleteUs": 600000,
            "p95CompleteUs": 600000,
        })
        self.assertFalse(doc["audioMeasured"])
        self.assertEqual(doc["measurement"], "text-only")

    def test_reject_inconsistency_in_evidence_order_totals_and_data(self):
        for mutate in (
            lambda v: v.update(model="custom"),
            lambda v: v.update(manifestSha256="1" * 64),
            lambda v: v.update(status="absent"),
            lambda v: v["ollamaPs"].update(size_vram=0),
            lambda v: v["ollamaPs"].update(size_vram=123.0),
            lambda v: v["ollamaPs"].update(size=True, size_vram=True),
            lambda v: v["trials"].pop(),
            lambda v: v["trials"].reverse(),
            lambda v: v["trials"][0].update(firstTextUs=-1),
            lambda v: v["trials"][0].update(completeUs=10),
            lambda v: v["trials"][0].update(score="free text"),
            lambda v: v["trials"][0].update(trial=True),
            lambda v: v["trials"][0].update(private="secret"),
            lambda v: v["summary"].update(recognizedBeforeDeadline=9),
        ):
            doc = fixture()
            mutate(doc["models"][0])
            with self.assertRaises(ValueError):
                report.verify(doc)
        for key, value in (("deadlineUs", 800000), ("audioMeasured", True),
                           ("models", []), ("name", "sensitive")):
            with self.assertRaises(ValueError):
                report.verify({**fixture(), key: value})

    def test_invalid_json_and_size_limits(self):
        for value in (b'{', b'{"a":1,"a":2}', b' ' * (report.MAX_BYTES + 1)):
            with self.assertRaises(ValueError):
                report.read(io.BytesIO(value))

    def test_does_not_replace_an_existing_report_or_write_sensitive_fields(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), (
            patch("scripts.pc_report.sys.platform", "linux")
        ), patch("scripts.pc_report.time.strftime", return_value="fixed"), (
            patch("scripts.pc_report.os.urandom", return_value=b"1234")
        ):
            doc = fixture()
            dest = Path("data") / report.save(doc)
            self.assertEqual(report.read(io.BytesIO(dest.read_bytes())), doc)
            with self.assertRaises(FileExistsError):
                report.save(doc)
            with self.assertRaises(ValueError):
                report.save({**doc, "account": "private"})
            self.assertEqual(list(dest.parent.iterdir()), [dest])

    def test_offline_cli_exit_codes(self):
        doc = fixture()
        unavailable = deepcopy(doc)
        unavailable["models"][0] = {"model": MODEL, "status": "unavailable"}
        for data, code in ((doc, 0), (unavailable, 2), ({"data": "private"}, 1)):
            result = subprocess.run(
                [sys.executable, "-E", "-s", "-m", "scripts.pc_report", "--verify"],
                cwd=ROOT, input=json.dumps(data).encode(), capture_output=True, timeout=15,
            )
            self.assertEqual(result.returncode, code)
            self.assertNotIn(b"private", result.stderr + result.stdout)


class LocalReport(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tag = {
            "model": MODEL, "name": MODEL, "size": 1000, "size_vram": 1000,
            "digest": pc_ollama.manifest_digest(MODEL), "other": "sensitive",
        }
        self.calls = 0
        self.drop_after = self.evicted_after = None
        self.paths = []

        async def handler(request):
            self.paths.append(request.path)
            if request.path in ("/api/tags", "/api/ps"):
                model = self.tag.copy()
                if request.path == "/api/ps" and self.evicted_after == self.calls:
                    model["size_vram"] -= 1
                return web.json_response({"models": [model]})
            if request.path != "/api/generate" or request.method != "POST":
                raise web.HTTPNotFound()
            item = await request.json()
            answer = "OK"
            if item["options"]["num_predict"] != 8:
                probe = PROBES[self.calls]
                self.calls += 1
                if self.calls == self.drop_after:
                    return web.Response(status=500, text="sensitive data")
                if probe.question not in item["prompt"]:
                    return web.Response(status=400)
                answer = "sensitive data" if self.calls == 2 else probe.expected
            return web.Response(
                text=json.dumps({"model": MODEL, "response": answer, "done": True}) + "\n",
                content_type="application/x-ndjson",
            )

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", handler)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        self.enterContext(patch.object(pc_ollama, "_ORIGIN", str(server.make_url("/")).rstrip("/")))
        self.console = self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, HTTP_PROXY="http://127.0.0.1:1", NO_PROXY=""))

    async def test_real_transport_sanitized_output_with_simulated_gpu(self):
        doc = await report.measure()
        self.assertTrue(report.verify(doc))
        self.assertEqual(self.calls, len(PROBES))
        first = doc["models"][0]
        self.assertEqual(first["summary"]["recognized"], 8)
        self.assertEqual(first["ollamaPs"], {"size": 1000, "size_vram": 1000})
        self.assertEqual(self.paths.count("/api/ps"), 1 + 2 * len(PROBES))
        self.assertEqual(set(self.paths), {"/api/tags", "/api/generate", "/api/ps"})
        for value in ("sensitive", "Victor Hugo", "Lisbon", "北京", "127.0.0.1"):
            self.assertNotIn(value, json.dumps(doc, ensure_ascii=False) + self.console.getvalue())

    async def test_hosted_or_replaced_model_rejected_before_warmup(self):
        self.tag["remote_host"] = "https://invalid.example"
        doc = await report.measure()
        self.assertFalse(report.verify(doc))
        self.assertEqual(doc["models"][0]["status"], "incompatible")
        self.assertEqual(set(self.paths), {"/api/tags"})

    async def test_absent_gpu_and_eviction_cannot_become_success(self):
        self.evicted_after = 0
        doc = await report.measure()
        self.assertFalse(report.verify(doc))
        self.assertEqual(doc["models"][0]["status"], "unconfirmed")
        self.assertEqual(self.calls, 0)
        self.evicted_after = 4
        doc = await report.measure()
        self.assertFalse(report.verify(doc))
        result = doc["models"][0]
        self.assertEqual(result["summary"]["confirmed"], 3)
        self.assertEqual(result["summary"]["attempts"], 9)
        self.assertEqual(result["trials"][3], {"trial": 4, "lang": "en", "score": "failed"})

    async def test_failed_generation_never_disappears_or_leaks_content(self):
        self.drop_after = 5
        doc = await report.measure()
        self.assertFalse(report.verify(doc))
        self.assertEqual(doc["models"][0]["summary"]["confirmed"], 8)
        self.assertEqual(doc["models"][0]["trials"][4]["score"], "failed")
        self.assertNotIn("sensitive", json.dumps(doc) + self.console.getvalue())
