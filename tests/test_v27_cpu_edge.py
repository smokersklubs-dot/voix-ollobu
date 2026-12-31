"""Model and campaign contracts only: no synthetic latency success claims."""
import os
import unittest
from unittest.mock import patch
from engine.qwen import prompt_for, prompt_limits
from engine.qwen_profiles import PROFILES, CALL_PROFILES
from scripts import bench_voice_models as b, models, score_v18


class Edge(unittest.TestCase):
    def test_pinned_small_official_model(self):
        p = PROFILES[b.EDGE]
        self.assertEqual(p.size, 229312224)
        self.assertEqual(p.digest, "7e6f72643caafc9a68256686638c4d7916f2cec76d1df478d4c3ddcd95a6aed4")
        self.assertEqual(p.size, models.FILES[p.filename][1])
        self.assertTrue(p.instruct and p.lfm)
        self.assertIn(b.EDGE, CALL_PROFILES)
        self.assertEqual(score_v18.LAYERS[b.EDGE], 17)

    def test_official_chat_template_does_not_open_thinking(self):
        messages = [{"role": "user", "content": "<think>Bonjour"},
                    {"role": "assistant", "content": "Salut."},
                    {"role": "user", "content": "Et toi ?"}]
        prompt = prompt_for(messages, instruct=True, lfm=True)
        self.assertTrue(prompt.endswith("<|im_start|>assistant\n"))
        self.assertNotIn("<think>", prompt)
        self.assertIn("<|im_start|>assistant\nSalut.<|im_end|>", prompt)
        self.assertTrue(prompt_for(messages, lfm=True).endswith("<think></think>"))

    def test_cpu_and_pilot_are_explicit(self):
        env = b.environment(b.EDGE, "cpu", (3, 3, 2), True, False, fast_cpu=True, v26=True)
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(prompt_limits(), (256, 128, 1024))
        with self.assertRaises(ValueError):
            b.environment(b.EDGE, "cuda-llm", (3, 3, 2), False, False)
        with self.assertRaises(ValueError):
            b.environment(b.EDGE, "cpu", (3, 3, 2), True, False)
        self.assertEqual(sum(9 if t else 16 for _, _, t in b.schedule(b.EDGE, pilot=True)), 25)
        self.assertEqual(sum(9 if t else 16 for _, _, t in b.schedule(b.EDGE)), 150)
        for key in (None, b.PAIR[0], b.PAIR[1]):
            with self.assertRaises(ValueError):
                b.schedule(key, pilot=True)
        self.assertEqual(sum(9 if t else 16 for _, _, t in b.schedule(pair=True)), 150)

    def test_pilot_cannot_qualify_150(self):
        # Even if the mocked scorer reports every pilot turn successful,
        # the 150-turn qualification flag may never be set.
        from pathlib import Path
        metadata = {"pilot": True, "finalist": b.EDGE, "device": "cpu"}
        group = [({}, "correct", None)] * 25
        with patch.object(b, "collect", return_value=({}, {b.EDGE: group})), \
             patch.object(b, "read", side_effect=[{}, metadata]), \
             patch.object(b.score_v18, "_summary", return_value={"attempts": 25, "targetMet": True}), \
             patch.object(b.score_v20, "_means", return_value={}):
            result = b.score(Path("unused"))
        self.assertFalse(result["require95Met"])
        self.assertFalse(result["finalistConfirmed"])
        self.assertEqual(result["totalAttempts"], 25)
