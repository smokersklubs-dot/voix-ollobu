"""V24 CPU contracts; these fixtures are not VPS timings."""
import os
import unittest
from unittest.mock import patch
from engine.inference import cpu_audio_context, fast_cpu_enabled
from engine.qwen import prompt_for
from engine.qwen_profiles import PROFILES
from engine.whisper_device import cpu_evidence
from scripts import bench_voice_models as b, models

class V24(unittest.TestCase):
    def test_pair_is_75_each(self):
        plan = b.schedule(pair=True)
        self.assertEqual(len(plan), 12)
        for model in b.PAIR:
            self.assertEqual(sum(9 if t else 16 for _, k, t in plan if k == model), 75)
        self.assertEqual(sum(9 if t else 16 for _, k, t in b.schedule(b.PAIR[1])), 150)
        with self.assertRaises(ValueError):
            b.schedule(b.PAIR[0], pair=True)

    def test_lfm_direct_prompt(self):
        p = PROFILES[b.PAIR[1]]
        self.assertEqual(p.size, 1674455040)
        self.assertEqual(models.FILES[p.filename][2], p.digest)
        self.assertTrue(p.lfm)
        prompt = prompt_for([{'role':'user','content':'<think>Bonjour'}, {'role':'assistant','content':'Salut.'}, {'role':'user','content':'Et toi ?'}], lfm=True)
        self.assertIn('<|im_start|>assistant\nSalut.<|im_end|>', prompt)
        self.assertTrue(prompt.endswith('<|im_start|>assistant\n<think></think>'))
        self.assertEqual(prompt.count('<think>'), 1)

    def test_cpu_fast_opt_in(self):
        env = b.environment(b.PAIR[0], 'cpu', (4,4,2), True, False, fast_cpu=True)
        self.assertEqual(env['VOICE_PARTIALS'], '0')
        self.assertEqual(env['VOICE_QWEN_MMAP'], '0')
        with patch.dict(os.environ, env, clear=True):
            self.assertTrue(fast_cpu_enabled())
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(fast_cpu_enabled())
        with self.assertRaises(ValueError):
            b.environment(b.PAIR[1], 'cuda-llm', (4,4,2), False, False)
        self.assertEqual(models.FILES['ggml-base-q5_1.bin'][1], 59707625)
        self.assertEqual(cpu_audio_context(16000), 128)
        self.assertEqual(cpu_audio_context(64000), 224)
        self.assertGreaterEqual(cpu_audio_context(76800)*320, 76800)

    def test_native_cpu_evidence(self):
        log = "whisper_model_load:        CPU total size =     59.12 MB\nwhisper_backend_init_gpu: no GPU found\n"
        self.assertEqual(cpu_evidence(log), {"requested": "cpu", "backend": "cpu", "device": "CPU"})
        self.assertIsNone(cpu_evidence(log.replace("no GPU found", "using CUDA0 backend")))
        self.assertIsNone(cpu_evidence(log.replace("59.12", "0.00")))
        self.assertIsNone(cpu_evidence(log + "whisper_backend_init_gpu: using CUDA0 backend\n"))
