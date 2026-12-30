"""Private worker HTTP integration without model downloads on CI."""

import hashlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from engine import inference
from engine.providers import LocalPiece, Providers
from engine.qwen_profiles import DEFAULT, PROFILES, Profile, check_dialogue, selected
from scripts import models, studio, telephones


class Profiles(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = Profile("Test", "test.gguf", 4, hashlib.sha256(b"test").hexdigest())

    def test_explicit_closed_inventory(self):
        self.assertEqual(selected(), DEFAULT)
        self.assertEqual(set(PROFILES), {DEFAULT, "qwen3:1.7b", "qwen3:4b-instruct",
                                        "minicpm5:2b-q4", "minicpm5:2b-q8", "lfm2.5:2.6b-q4",
                                        "lfm2.5:350m-q4"})
        for key, profile in PROFILES.items():
            os.environ["VOICE_QWEN_PROFILE"] = key
            self.assertEqual(Providers().model, key)
            self.assertEqual(models.FILES[profile.filename],
                             (profile.url, profile.size, profile.digest))
            if key.startswith("minicpm5:"):
                self.assertTrue(profile.url.startswith("https://huggingface.co/openbmb/"))
                self.assertTrue(profile.url.endswith(profile.filename))
                self.assertTrue(profile.assistant_history_think)
                self.assertFalse(profile.instruct)
            elif key.startswith("lfm2.5:"):
                self.assertTrue(profile.url.startswith("https://huggingface.co/LiquidAI/"))
                self.assertTrue(profile.lfm)
            elif key != DEFAULT:
                self.assertTrue(profile.url.endswith("sha256:" + profile.digest))
        os.environ["VOICE_QWEN_PROFILE"] = "../local.gguf"
        with self.assertRaises(ValueError):
            selected()

    def test_truncated_or_changed_weights_refused(self):
        target = self.root / "test.gguf"
        for data in (b"", b"bad", b"else", b"longer"):
            target.write_bytes(data)
            with self.assertRaises(RuntimeError):
                self.profile.checked(self.root)
        target.write_bytes(b"test")
        self.assertEqual(self.profile.checked(self.root), target)

    @unittest.skipIf(os.name == "nt", "Symlinks require Windows developer privileges")
    def test_link_refused_by_installer_and_loader(self):
        (self.root / "other").write_bytes(b"test")
        (self.root / "test.gguf").symlink_to(self.root / "other")
        with self.assertRaises(RuntimeError):
            self.profile.checked(self.root)
        with patch.dict(models.FILES, {"test.gguf": ("https://example.invalid", 4, self.profile.digest)}):
            with self.assertRaises(RuntimeError):
                models.fetch(self.root, "test.gguf", True)

    def test_download_atomic_and_pinned(self):
        url = self.profile.url
        with patch.dict(models.FILES, {"test.gguf": (url, 4, self.profile.digest)}):
            for target, data in [("http://example.invalid", b"test"), (url, b"fail"),
                                 (url, b"lower"), (url, b"ok")]:
                src = io.BytesIO(data)
                src.url = target
                with patch.object(models, "urlopen", return_value=src), self.assertRaises(RuntimeError):
                    models.fetch(self.root, "test.gguf", False)
                self.assertFalse(list(self.root.iterdir()))
            src = io.BytesIO(b"test")
            src.url = url
            with patch.object(models, "urlopen", return_value=src) as fetch:
                models.fetch(self.root, "test.gguf", False)
                models.fetch(self.root, "test.gguf", True)
                fetch.assert_called_once_with(url, timeout=180)

    def test_mobile_preserves_device_and_refuses_wrong_worker(self):
        key = "qwen3:4b-instruct"
        os.environ.update(VOICE_DEVICE="cuda-llm", VOICE_QWEN_PROFILE=key, VOICE_MODEL="other")
        telephones.configure("https://lab.invalid")
        self.assertEqual(os.environ["VOICE_DEVICE"], "cuda-llm")
        self.assertEqual(Providers().model, key)
        info = dict(profile=key, sha256=PROFILES[key].digest, backend="cuda")
        check_dialogue({"dialogue": info})
        for row in (None, {}, dict(info, backend="cpu"), dict(info, sha256="wrong"),
                    dict(info, profile=DEFAULT)):
            with self.assertRaises(ValueError):
                check_dialogue({"dialogue": row})

    def test_custom_model_is_not_a_local_profile(self):
        here, other = telephones.WORKER, "http://127.0.0.1:8800"
        os.environ.update(VOICE_LLM_URL=here, VOICE_STT_URL=here, VOICE_LOW_LATENCY="1")
        self.assertTrue(Providers().low_latency)
        os.environ.update(VOICE_MODEL="custom")
        self.assertFalse(Providers().low_latency)
        with self.assertRaises(SystemExit):
            studio.dialogue_model(here)
        self.assertEqual(studio.dialogue_model(other), "custom")
        os.environ.update(VOICE_MODEL=DEFAULT, VOICE_LLM_URL=other)
        self.assertFalse(Providers().low_latency)

    def test_opaque_worker_headers_never_reach_client(self):
        info = {"X-Ollobu-Profile": DEFAULT, "X-Ollobu-Backend": "cpu"}
        for headers in ({}, {**info, "X-Ollobu-Backend": "guess"},
                        {**info, "X-Ollobu-Fallback": "raw error"},
                        {**info, "X-Ollobu-Profile": "qwen3:1.7b"}):
            self.assertIsNone(LocalPiece.provenance(headers, DEFAULT))


class Worker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.key = "qwen3:4b-instruct"
        self.enterContext(patch.dict(os.environ, {
            "VOICE_QWEN": "1", "VOICE_QWEN_PROFILE": self.key,
            "VOICE_LOW_LATENCY": "1", "VOICE_DEVICE": "auto-llm",
        }, clear=True))
        self.enterContext(patch.dict(sys.modules, {"llama_cpp": SimpleNamespace()}))
        self.weights = self.enterContext(patch.object(Profile, "checked", return_value="fixture"))
        dialogue = SimpleNamespace(reset=lambda: None, create_completion=self.generate)
        self.load = self.enterContext(patch("engine.qwen.load_llm", return_value=(
            dialogue, dict(backend="cpu", requested="auto", fallback="cuda_unavailable",
                           totalLayers=37, offloadedLayers=0),
        )))
        self.finish = "stop"
        self.client = await self.enterAsyncContext(TestClient(TestServer(inference.create())))
        self.endpoint = str(self.client.make_url("/")).rstrip("/")
        os.environ.update(VOICE_STT_URL=self.endpoint, VOICE_LLM_URL=self.endpoint)
        self.data = {"model": self.key, "messages": [{"role": "user", "content": "Salut"}]}

    def generate(self, **kwargs):
        self.prompt = kwargs["prompt"]
        yield {"choices": [{"text": "Bonjour."}]}
        yield {"choices": [{"text": "", "finish_reason": self.finish}]}

    async def test_health_stream_and_provenance_match(self):
        async with self.client.get("/health") as r:
            self.assertIsNone((await r.json())["dialogue"])
        for draft in (False, True):
            parts = [part async for part in Providers()._local_answer(self.data, draft)]
            self.assertEqual(parts, ["Bonjour."])
            self.assertEqual(parts[0].provenance, {
                "llmProfile": self.key, "llmBackend": "cpu", "llmFallback": "cuda_unavailable",
            })
            self.assertTrue(self.prompt.endswith("<|im_start|>assistant\n"))
            self.assertNotIn("<think>", self.prompt)
        self.load.assert_called_once()
        async with self.client.get("/health") as r:
            check_dialogue(await r.json())

    async def test_refuse_mismatched_profile_before_generation(self):
        for body in (dict(self.data, model=DEFAULT), [], {}, None):
            async with self.client.post("/v1/chat/completions", json=body) as r:
                self.assertEqual(r.status, 400)
        self.weights.assert_not_called()
        self.load.assert_not_called()

    async def test_length_limit_cannot_complete_a_reply(self):
        self.finish = "length"
        with self.assertRaisesRegex(RuntimeError, "incomplete stream"):
            _ = [p async for p in Providers()._local_answer(self.data, False)]
