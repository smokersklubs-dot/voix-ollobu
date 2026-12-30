"""Model loading is a startup phase, not a measured conversation."""
import os
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from engine.qwen import routes


class Backend:
    def reset(self):
        pass

    def create_completion(self, **kwargs):
        yield {"choices": [{"text": "Bonjour.", "finish_reason": None}]}
        yield {"choices": [{"text": "", "finish_reason": "stop"}]}


class Models:
    def __init__(self, fail=False):
        self.chat = Backend()
        self.llm_status = {"profile": "minicpm5:2b-q4", "backend": "cpu", "fallback": None}
        self.budgets = []
        self.fail = fail

    async def run(self, key, fn, *args, timeout=35):
        self.budgets.append(timeout)
        if self.fail:
            raise TimeoutError("cold load")
        return fn(*args)


class WarmupBudget(unittest.IsolatedAsyncioTestCase):
    def env(self, fast):
        return dict(VOICE_DEVICE="cpu", VOICE_QWEN_PROFILE="minicpm5:2b-q4",
                    MODEL_WARMUP="1", VOICE_LOW_LATENCY="1",
                    VOICE_WARM_PREFIXES="0", VOICE_V24_CPU_FAST="1" if fast else "0")

    async def test_v24_cold_start_budget_does_not_change_live_budget(self):
        models = Models()
        with patch.dict(os.environ, self.env(True), clear=True):
            app = web.Application()
            routes(app, models)
            async with TestClient(TestServer(app)) as client:
                self.assertEqual(models.budgets, [90])
                async with client.post("/v1/chat/completions", json={
                    "messages": [{"role": "user", "content": "Bonjour."}]
                }) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn("[DONE]", await response.text())
                self.assertTrue(models.budgets[1:])
                self.assertEqual(models.budgets[1:], [35] * (len(models.budgets)-1))

    async def test_legacy_startup_budget_unchanged(self):
        models = Models()
        with patch.dict(os.environ, self.env(False), clear=True):
            app = web.Application()
            routes(app, models)
            async with TestClient(TestServer(app)):
                self.assertEqual(models.budgets, [35])

    async def test_failed_warmup_remains_a_startup_failure(self):
        models = Models(fail=True)
        with patch.dict(os.environ, self.env(True), clear=True):
            app = web.Application()
            routes(app, models)
            app.on_startup.freeze()
            with self.assertRaisesRegex(TimeoutError, "cold load"):
                await app.startup()
            self.assertEqual(models.budgets, [90])
