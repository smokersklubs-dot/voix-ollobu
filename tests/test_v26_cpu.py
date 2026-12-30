"""Experimental CPU candidate: contracts, not actual latency evidence."""
import os
import unittest
from unittest.mock import patch

from engine.inference import TINY_SHA256, tiny_confident, v26_cpu_enabled
from engine.qwen import prompt_limits
from scripts import bench_voice_models as b, models


class V26(unittest.TestCase):
    def test_strict_opt_in(self):
        for profile in b.PAIR:
            env = b.environment(profile, "cpu", (3, 3, 2), True, False, fast_cpu=True, v26=True)
            with patch.dict(os.environ, env, clear=True):
                self.assertTrue(v26_cpu_enabled())
                self.assertEqual(prompt_limits(), (256, 128, 1024))
            with patch.dict(os.environ, {k: v for k,v in env.items() if k != "VOICE_V26_CPU_FAST"}, clear=True):
                self.assertFalse(v26_cpu_enabled())
                self.assertEqual(prompt_limits(), (64, 64, 1024))
        for model, device, compact, fast in ((b.PAIR[0], "cuda-llm", True, True),
                                              (b.PAIR[0], "cpu", False, True),
                                              (b.PAIR[0], "cpu", True, False),
                                              (b.MODELS[0], "cpu", True, True)):
            with self.assertRaises(ValueError):
                b.environment(model, device, (3, 3, 2), compact, False, fast_cpu=fast, v26=True)

    def test_tiny_requires_conservative_confidence(self):
        self.assertTrue(tiny_confident("Comment vas-tu ?", [.96, .95, .92]))
        for text, probs in (("", [.99]*4), ("Bonjour", []),
                            ("Bonjour", [.9]), ("Bonjour", [.8]*4),
                            ("Bonjour", [1., 1., 1., 1., 1., 1., .2]),
                            ("12 mètres", [.99]*4), ("[musique]", [.99]*4)):
            self.assertFalse(tiny_confident(text, probs))
        self.assertEqual(TINY_SHA256, models.FILES["ggml-tiny.bin"][2])
