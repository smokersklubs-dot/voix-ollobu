"""LLM loader policy and native callback lifetime, without a GPU or GGUF."""

import ctypes
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from engine.device import layers, load_llm, policy


DEVICE = (
    b"llama_model_load_from_file_impl: using device CUDA0 (test) (id) - 7000 MiB free\n"
)
COUNTS = b"load_tensors: offloaded 29/29 layers to GPU\n"
BUFFER = b"load_tensors:        CUDA0 model buffer size =   723.00 MiB\n"


class Native:
    """Same C function pointer and opaque user data protocol as llama.cpp."""

    llama_log_callback = ctypes.CFUNCTYPE(
        None, ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p
    )

    def __init__(self):
        self.events = []
        self.original = self.callback = self.llama_log_callback(
            lambda _level, _text, _user: self.events.append("default")
        )
        self.data = ctypes.c_void_p(42)
        self.llama_supports_gpu_offload = Mock(return_value=True)
        self.messages = [DEVICE, COUNTS, BUFFER]
        self.metadata = {"general.architecture": "qwen3", "qwen3.block_count": "28"}
        self.error = None
        self.kwargs = []

    def llama_log_get(self, callback, user):
        ctypes.memmove(
            callback, ctypes.byref(self.callback), ctypes.sizeof(self.callback)
        )
        ctypes.memmove(user, ctypes.byref(self.data), ctypes.sizeof(self.data))

    def llama_log_set(self, callback, user):
        self.callback = callback
        self.data = user

    def Llama(self, **kwargs):
        self.kwargs.append(kwargs)
        if kwargs["n_gpu_layers"] == -1:
            self.events.append("gpu")
            for message in self.messages:
                self.callback(2, message, None)
            if self.error:
                raise self.error
        else:
            self.events.append("cpu")
        return SimpleNamespace(
            metadata=self.metadata, close=lambda: self.events.append("close")
        )


class Device(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"VOICE_DEVICE": "auto-llm"}))
        self.exists = self.enterContext(
            patch("engine.device.os.path.exists", return_value=True)
        )
        self.api = Native()

    def restored(self):
        self.assertEqual(self.api.data.value, 42)
        self.api.callback(1, b"", self.api.data)
        self.assertEqual(self.api.events.pop(), "default")

    def test_cpu_avoids_cuda_inspection_and_accepts_minimal_backend(self):
        factory = Mock(return_value=object())
        for mode in ("cpu", "cuda-tts"):
            os.environ["VOICE_DEVICE"] = mode
            chat, status = load_llm(SimpleNamespace(Llama=factory), verbose=False)
            self.assertIs(chat, factory.return_value)
            factory.assert_called_with(verbose=False, n_gpu_layers=0)
            self.assertIsNone(status["totalLayers"])
            self.assertIsNone(status["fallback"])
        self.exists.assert_not_called()

    def test_no_device_or_no_accelerator(self):
        self.assertEqual(policy(), {"tts": "cpu", "stt": "cpu", "llm": "auto"})
        for device, support in ((False, True), (True, False)):
            self.exists.return_value = device
            self.api.llama_supports_gpu_offload.return_value = support
            self.assertEqual(layers(self.api), 0)
            _, status = load_llm(self.api)
            self.assertEqual(status["fallback"], "cuda_unavailable")
            self.assertEqual(status["backend"], "cpu")
            self.assertEqual(status["offloadedLayers"], 0)
        self.assertEqual(self.api.events, ["cpu", "cpu"])

    def test_native_allocation_and_complete_offload_required(self):
        for mode in ("auto-llm", "cuda-llm", "cuda"):
            os.environ["VOICE_DEVICE"] = mode
            _, status = load_llm(self.api, n_ctx=4096, verbose=False)
            self.assertEqual(
                status,
                {
                    "requested": "auto" if mode == "auto-llm" else "cuda",
                    "backend": "cuda",
                    "totalLayers": 29,
                    "offloadedLayers": 29,
                    "fallback": None,
                },
            )
            self.restored()
        self.assertEqual(self.api.events, ["gpu"] * 3)

    def test_ambiguous_evidence_is_never_gpu_success(self):
        for records in (
            [],
            [DEVICE, BUFFER],
            [COUNTS, BUFFER],
            [DEVICE, COUNTS, COUNTS, BUFFER],
            [DEVICE, COUNTS, BUFFER.replace(b"CUDA0", b"CUDA_Host")],
            [DEVICE, COUNTS, BUFFER.replace(b"CUDA0", b"CUDA1")],
            [DEVICE, COUNTS, BUFFER.replace(b"723.", b"0.")],
            [DEVICE, COUNTS.replace(b"29/29", b"28/29"), BUFFER],
            [DEVICE, COUNTS.replace(b"29/29", b"28/28"), BUFFER],
            [DEVICE, COUNTS, BUFFER, DEVICE.replace(b"CUDA0", b"Vulkan0")],
        ):
            with self.subTest(records=records):
                self.api.messages = records
                _, status = load_llm(self.api)
                self.assertEqual(status["fallback"], "cuda_unverified")
                self.assertEqual(status["backend"], "cpu")
                self.assertEqual(self.api.events[-3:], ["gpu", "close", "cpu"])
                self.restored()

    def test_unsupported_binding_or_missing_metadata(self):
        self.api.metadata = {}
        _, result = load_llm(self.api)
        self.assertEqual(result["fallback"], "cuda_unverified")
        self.assertIsNone(result["totalLayers"])
        factory = Mock(return_value=object())
        minimal = SimpleNamespace(Llama=factory, llama_supports_gpu_offload=lambda: True)
        _, result = load_llm(minimal)
        factory.assert_called_once_with(n_gpu_layers=0)
        self.assertEqual(result["fallback"], "cuda_unverified")

    def test_load_error_retries_once_preserving_options_and_privacy(self):
        self.api.error = ValueError("device error /private/path")
        _, status = load_llm(self.api, n_batch=128, model_path="private")
        self.assertEqual(status["fallback"], "cuda_load")
        self.assertNotIn("private", str(status))
        self.assertEqual(self.api.events, ["gpu", "cpu"])
        self.assertEqual(
            self.api.kwargs,
            [dict(n_batch=128, model_path="private", n_gpu_layers=n) for n in (-1, 0)],
        )
        self.restored()

    def test_explicit_cuda_never_retries(self):
        for mode in ("cuda", "cuda-llm"):
            os.environ["VOICE_DEVICE"] = mode
            self.api.messages = []
            for error in (None, OSError("/private/path")):
                self.api.error = error
                with self.assertRaises(RuntimeError) as caught:
                    load_llm(self.api)
                self.assertNotIn("private", str(caught.exception))
                self.restored()
        self.assertNotIn("cpu", self.api.events)

    def test_no_implicit_provider_or_overriding_the_policy(self):
        with self.assertRaises(ValueError):
            load_llm(self.api, n_gpu_layers=-1)
        os.environ["VOICE_DEVICE"] = "auto"
        with self.assertRaises(ValueError):
            load_llm(self.api)
        self.assertFalse(self.api.events)
