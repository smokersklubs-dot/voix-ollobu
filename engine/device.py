"""Explicit local compute policy. CUDA requires a working GPU runtime per backend."""

import ctypes
import os
import re
import threading
from contextlib import contextmanager

from .whisper_device import requested as whisper_requested

# llama.cpp's log callback belongs to the whole process. Only inspect the
# constructor on the worker's serial LLM lane, never a user's generation.
_LOAD = threading.Lock()


def policy():
    name = os.getenv("VOICE_DEVICE", "cpu")
    if name not in ("cpu", "cuda-tts", "cuda-llm", "cuda", "auto-llm"):
        raise ValueError("VOICE_DEVICE invalide")
    return {
        "stt": "cuda" if whisper_requested() == "cuda" else "cpu",
        "tts": "cuda" if name in ("cuda", "cuda-tts") else "cpu",
        "llm": {"cuda": "cuda", "cuda-llm": "cuda", "auto-llm": "auto"}.get(name, "cpu"),
    }


def speech_providers(rt, options):
    if policy()["tts"] == "cpu":
        return ["CPUExecutionProvider"]
    if "CUDAExecutionProvider" not in rt.get_available_providers():
        raise RuntimeError(
            "CUDA ONNX absent, choisir explicitement cpu ou installer la variante GPU"
        )
    # Refuse to silently run unsupported graphs entirely on CPU.
    options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
    return ["CUDAExecutionProvider"]


def layers(llama):
    """Requested offload count. This alone is not evidence of a CUDA load."""
    requested = policy()["llm"]
    if requested == "cpu":
        return 0
    if (os.path.exists("/dev/nvidiactl") or os.path.exists("/dev/dxg")) and llama.llama_supports_gpu_offload():
        return -1
    if requested == "auto":
        return 0
    raise RuntimeError("NVIDIA ou accélération llama.cpp absente")


def _total(chat):
    # The backend counts the output layer in addition to the repeating blocks.
    metadata = getattr(chat, "metadata", None)
    if isinstance(metadata, dict):
        blocks = metadata.get(str(metadata.get("general.architecture")) + ".block_count")
        if isinstance(blocks, str) and re.fullmatch(r"[1-9][0-9]{0,3}", blocks):
            return int(blocks) + 1
    return None


class _Evidence:
    """Read only fixed load records from llama-cpp-python 0.3.19."""

    def __init__(self):
        self.layers = None
        self.devices = set()
        self.buffers = set()
        self.invalid = False

    def observe(self, level, message, _data):
        # GGML_LOG_LEVEL_INFO in the native 0.3.19 vendored ggml.h is 2,
        # despite the older numbering in llama_cpp/_logger.py.
        if level != 2 or not message or len(message) > 512:
            return
        line = message.strip()
        if line.startswith(b"llama_model_load_from_file_impl: using device "):
            device = re.match(
                rb"llama_model_load_from_file_impl: using device (CUDA[0-9]{1,3}) ", line
            )
            if device:
                self.devices.add(device[1])
            else:
                self.invalid = True
        match = re.fullmatch(
            rb"load_tensors: offloaded ([0-9]{1,5})/([0-9]{1,5}) layers to GPU", line
        )
        if match:
            if self.layers is not None:
                self.invalid = True
            self.layers = (int(match[1]), int(match[2]))
        # CUDA_Host is pinned host RAM. Require allocated device memory.
        buffer = re.fullmatch(
            rb"load_tensors: +(CUDA[0-9]{1,3}) model buffer size ="
            rb" +([0-9]{1,9}\.[0-9]{2}) MiB",
            line,
        )
        if buffer and float(buffer[2]) > 0:
            self.buffers.add(buffer[1])

    def accepts(self, total):
        return (
            not self.invalid
            and bool(self.devices)
            and self.devices == self.buffers
            and total is not None
            and self.layers == (total, total)
        )


@contextmanager
def _observe_load(llama):
    evidence = _Evidence()
    previous = llama.llama_log_callback()
    data = ctypes.c_void_p()
    llama.llama_log_get(ctypes.byref(previous), ctypes.byref(data))
    # Keep a strong reference as long as native code holds this callback.
    callback = llama.llama_log_callback(evidence.observe)
    llama.llama_log_set(callback, None)
    try:
        yield evidence
    finally:
        llama.llama_log_set(previous, data)


def load_llm(llama, **options):
    """Load once, with at most one CPU retry and no replay after generation."""
    requested = policy()["llm"]
    if "n_gpu_layers" in options:
        raise ValueError("Le choix des couches appartient au moteur")
    reason = None
    with _LOAD:
        if requested != "cpu":
            reason = "cuda_unavailable"
            chat = None
            try:
                if layers(llama):
                    reason = "cuda_unverified"
                    with _observe_load(llama) as evidence:
                        reason = "cuda_load"
                        chat = llama.Llama(n_gpu_layers=-1, **options)
                        reason = "cuda_unverified"
                    total = _total(chat)
                    if evidence.accepts(total):
                        return chat, {
                            "requested": requested,
                            "backend": "cuda",
                            "offloadedLayers": total,
                            "totalLayers": total,
                            "fallback": None,
                        }
            except (
                AttributeError,
                ctypes.ArgumentError,
                MemoryError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
            ):
                # Native exceptions may contain a private path. Expose a code.
                pass
            if chat is not None:
                chat.close()
            if requested != "auto":
                raise RuntimeError(f"Chargement CUDA non confirmé ({reason})")
        chat = llama.Llama(n_gpu_layers=0, **options)
        return chat, {
            "requested": requested,
            "backend": "cpu",
            "offloadedLayers": 0,
            "totalLayers": _total(chat),
            "fallback": reason,
        }
