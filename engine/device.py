"""Explicit local compute policy. CUDA requires a working GPU runtime per backend."""

import os


def policy():
    name = os.getenv("VOICE_DEVICE", "cpu")
    if name not in ("cpu", "cuda-tts", "cuda-llm", "cuda"):
        raise ValueError("VOICE_DEVICE invalide")
    return {
        "stt": "cpu",
        "tts": "cuda" if name in ("cuda", "cuda-tts") else "cpu",
        "llm": "cuda" if name in ("cuda", "cuda-llm") else "cpu",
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
    if policy()["llm"] == "cpu":
        return 0
    if not llama.llama_supports_gpu_offload() or not os.path.exists("/dev/nvidiactl"):
        raise RuntimeError("NVIDIA ou accélération llama.cpp absente")
    return -1
