"""Strict Whisper evidence and WSL2 detection without physical hardware."""
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from engine.whisper_device import cuda_evidence, load_whisper
from engine.device import layers, policy

GPU = """whisper_init_with_params_no_state: use gpu    = 1
whisper_model_load:        CUDA0 total size =   145.00 MB
whisper_backend_init_gpu: using CUDA0 backend
"""


class WhisperCuda(unittest.TestCase):
    def test_device_evidence(self):
        self.assertEqual(cuda_evidence(GPU),
                         {"requested": "cuda", "backend": "cuda", "device": "CUDA0"})
        for invalid in ("", GPU.replace("CUDA0 total", "CUDA_Host total"),
                        GPU.replace("145.00", "0.00"),
                        GPU.replace("CUDA0 backend", "CUDA1 backend"),
                        GPU.replace("= 1", "= 0"),
                        GPU + "whisper_backend_init_gpu: failed to initialize CUDA0 backend\n"):
            self.assertIsNone(cuda_evidence(invalid))

    def test_strict_loader_does_not_retry_cpu(self):
        def fake(path, redirect_whispercpp_logs_to, **options):
            Path(redirect_whispercpp_logs_to).write_text(GPU if path == "good" else "")
            return object()
        factory = Mock(side_effect=fake)
        with patch.dict(os.environ, {"VOICE_WHISPER_DEVICE": "cuda"}):
            self.assertEqual(policy()["stt"], "cuda")
            _, status = load_whisper(factory, "good")
            self.assertEqual(status["backend"], "cuda")
            with self.assertRaises(RuntimeError):
                load_whisper(factory, "bad")
        self.assertEqual(factory.call_count, 2)

    def test_legacy_and_wsl(self):
        factory = Mock()
        with patch.dict(os.environ, {"VOICE_WHISPER_DEVICE": "legacy", "VOICE_DEVICE": "cuda-llm"}):
            _, status = load_whisper(factory, "base", n_threads=3)
            factory.assert_called_once_with("base", redirect_whispercpp_logs_to=None, n_threads=3)
            self.assertEqual(status["backend"], "unverified")
            with patch("engine.device.os.path.exists", side_effect=lambda p: p == "/dev/dxg"):
                self.assertEqual(layers(Mock()), -1)

    def test_flash_attention_only_in_strict_cuda(self):
        from engine.qwen import cuda_tuning
        with patch.dict(os.environ, {"VOICE_QWEN_CUDA_FAST": "1", "VOICE_DEVICE": "cpu"}):
            with self.assertRaises(ValueError):
                cuda_tuning()
            os.environ["VOICE_DEVICE"] = "cuda-llm"
            self.assertEqual(cuda_tuning(), {"flash_attn": True, "offload_kqv": True})
            os.environ["VOICE_QWEN_CUDA_FAST"] = "0"
            self.assertEqual(cuda_tuning(), {})
