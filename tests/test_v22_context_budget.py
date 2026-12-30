"""Warm compact Qwen context: measure reloads via the local HTTP route."""
import os
import sys
import types
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from engine.qwen import routes, prompt_for
from engine.qwen_profiles import Profile


class Backend:
    def __init__(self, *, dense=False):
        self.dense = dense
        self.closed = False
        self.prompts = []

    def tokenize(self, raw, *, add_bos, special):
        assert add_bos and special
        return [0] * (1 + (len(raw) if self.dense else (len(raw) + 3) // 4))

    def reset(self):
        pass

    def close(self):
        self.closed = True

    def create_completion(self, **kw):
        self.prompts.append(kw["prompt"])
        yield {"choices": [{"text": "OK.", "finish_reason": None}]}
        yield {"choices": [{"text": "", "finish_reason": "stop"}]}


class Models:
    def __init__(self, backend):
        self.chat = backend
        self.llm_status = {"profile": "qwen3:1.7b", "backend": "cpu", "fallback": None}

    async def run(self, lane, fn, *args):
        assert lane == "llm"
        return fn(*args)


class ContextBudget(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, *, dense, tokenizer_available=True):
        backend = Backend(dense=dense)
        if not tokenizer_available:
            backend.tokenize = None
        replacement = Backend(dense=dense)
        models = Models(backend)
        messages = [{"role": "user", "content": "éducation " * 120}]
        expected = prompt_for(messages)
        self.assertGreater(len(expected.encode()), 1024)
        environment = {
            "VOICE_DEVICE": "cpu",
            "VOICE_LOW_LATENCY": "1",
            "VOICE_QWEN_COMPACT": "1",
            "VOICE_QWEN_PROFILE": "qwen3:1.7b",
            "VOICE_WARM_PREFIXES": "0",
        }
        with patch.dict(os.environ, environment, clear=True), \
             patch.dict(sys.modules, {"llama_cpp": types.ModuleType("llama_cpp")}), \
             patch.object(Profile, "checked", return_value="/unused.gguf"), \
             patch("engine.qwen.load_llm", return_value=(replacement, {
                 "backend": "cpu", "fallback": None
             })) as loader:
            app = web.Application()
            routes(app, models)
            async with TestClient(TestServer(app)) as client:
                for _ in range(2):
                    async with client.post("/v1/chat/completions", json={"messages": messages}) as r:
                        self.assertEqual(r.status, 200)
                        self.assertIn("data: [DONE]", await r.text())
            if dense or not tokenizer_available:
                self.assertTrue(backend.closed)
                self.assertEqual(loader.call_count, 1)
                self.assertEqual(loader.call_args.kwargs["n_ctx"], 4096)
                self.assertEqual(replacement.prompts, [expected] * 2)
            else:
                self.assertFalse(backend.closed)
                loader.assert_not_called()
                self.assertEqual(backend.prompts, [expected] * 2)

    async def test_warm_context_fits_tokenized_unicode_without_reload(self):
        await self.exercise(dense=False)

    async def test_warm_context_promotes_once_if_real_tokens_exceed_budget(self):
        await self.exercise(dense=True)


    async def test_without_tokenizer_preserves_conservative_byte_budget(self):
        await self.exercise(dense=False, tokenizer_available=False)
