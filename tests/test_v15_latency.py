"""CPU prompt allocation and optional integration with the installed Qwen model."""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from engine.qwen import memory_map, prompt_for, prompt_limits, routes


class CompactPrompt(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def test_explicit_cpu_only(self):
        self.assertEqual(prompt_limits(), (256, 128, 4096))
        os.environ["VOICE_QWEN_COMPACT"] = "1"
        self.assertEqual(prompt_limits(), (256, 128, 4096))
        os.environ["VOICE_LOW_LATENCY"] = "1"
        self.assertEqual(prompt_limits(), (64, 64, 1024))
        self.assertTrue(memory_map())
        os.environ["VOICE_QWEN_MMAP"] = "0"
        self.assertFalse(memory_map())
        for device in ["cuda", "cuda-llm"]:
            os.environ["VOICE_DEVICE"] = device
            self.assertEqual(prompt_limits(), (256, 128, 4096))
            self.assertTrue(memory_map())
        os.environ.update(VOICE_DEVICE="cpu", VOICE_QWEN_COMPACT="other")
        self.assertEqual(prompt_limits(), (256, 128, 4096))

    async def test_complete_history_survives_small_batch(self):
        settings = {}
        captured = []
        lifetimes = []

        class Model:
            n_tokens = 0

            def __init__(self, **options):
                settings.update(options)
                lifetimes.append(options["n_ctx"])

            def close(self):
                lifetimes.append("close")

            def reset(self):
                self.n_tokens = 0

            def create_completion(self, **params):
                captured.append(params)
                yield {"choices": [{"text": "Oui."}]}

        async def run(_kind, fn, *args):
            return fn(*args)

        os.environ.update(
            VOICE_LOW_LATENCY="1", VOICE_QWEN_COMPACT="1", VOICE_QWEN_MMAP="0"
        )
        self.enterContext(patch("engine.qwen_profiles.Profile.checked", return_value="fake.gguf"))
        self.enterContext(
            patch.dict(sys.modules, {"llama_cpp": SimpleNamespace(Llama=Model)})
        )
        app = web.Application()
        routes(app, SimpleNamespace(chat=None, run=run))
        history = [
            {"role": "system", "content": "Réponds en français."},
            *[
                {"role": who, "content": phrase * 4}
                for i in range(3)
                for who, phrase in [
                    ("user", f"Question numéro {i} sur le parc de la ville."),
                    ("assistant", f"Réponse numéro {i} au sujet de ce parc."),
                ]
            ],
            {"role": "user", "content": "Dans quelle ville se trouve ce parc ?"},
        ]
        async with TestClient(TestServer(app)) as client:
            short = history[:2]
            # A Chinese message can cross the byte threshold while still
            # fitting easily if incorrectly counted as Python characters.
            mixed = [{"role": "user", "content": "中国" * 150}]
            self.assertLess(len(prompt_for(mixed)), 896)
            for messages in [short, mixed, history, short]:
                response = await client.post(
                    "/v1/chat/completions", json={"messages": messages}
                )
                self.assertEqual(response.status, 200)
                result = await response.text()
                self.assertIn("Oui.", result)
                self.assertIn("[DONE]", result)
        self.assertEqual(lifetimes, [1024, "close", 4096])
        self.assertEqual(settings["n_batch"], 64)
        self.assertEqual(settings["n_ubatch"], 64)
        self.assertFalse(settings["use_mmap"])
        self.assertEqual(settings["n_ctx"], 4096)
        self.assertEqual(captured[1]["prompt"], prompt_for(mixed))
        self.assertEqual(captured[2]["prompt"], prompt_for(history))
        self.assertEqual(captured[1]["max_tokens"], 96)

    @unittest.skipUnless(os.getenv("VOICE_V15_MODELS") == "1", "Modèles locaux hors CI")
    async def test_real_context_promotion(self):
        from engine.inference import Models

        os.environ.update(
            VOICE_LOW_LATENCY="1", VOICE_QWEN_COMPACT="1", MODEL_WARMUP="1"
        )
        app = web.Application()
        models = Models()
        routes(app, models)
        try:
            async with TestClient(TestServer(app)) as client:
                system = {"role": "system", "content": "Réponds uniquement par le mot oui."}
                short = [system, {"role": "user", "content": "中国"}]
                unicode_turn = [system, {"role": "user", "content": "中国" * 150}]
                long_turn = [
                    system,
                    *[
                        {"role": role, "content": "Un chat. " * 150}
                        for role in ("user", "assistant", "user", "assistant")
                    ],
                    {"role": "user", "content": "Réponds oui."},
                ]
                def budget(messages):
                    return len(models.chat.tokenize(
                        prompt_for(messages).encode(), add_bos=True, special=True
                    )) + 128

                self.assertGreater(len(prompt_for(unicode_turn).encode()) + 128, 1024)
                self.assertLessEqual(await models.run("llm", budget, unicode_turn), 1024)
                self.assertGreater(await models.run("llm", budget, long_turn), 1024)
                self.assertLessEqual(await models.run("llm", budget, long_turn), 4096)
                for messages, expected in [(short, 1024), (unicode_turn, 1024),
                                           (long_turn, 4096), (short, 4096)]:
                    response = await client.post(
                        "/v1/chat/completions", json={"messages": messages}
                    )
                    self.assertEqual(response.status, 200)
                    self.assertTrue(
                        (await response.text()).endswith("data: [DONE]\n\n")
                    )
                    self.assertEqual(models.chat.n_ctx(), expected)
                    self.assertEqual(models.chat.n_batch, 64)
        finally:
            if models.chat is not None:
                await models.run("llm", models.chat.close)
            for pool in models.pools.values():
                pool.shutdown(wait=True)
