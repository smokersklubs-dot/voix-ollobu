"""Fail closed on CUDA Whisper startup using pinned whisper.cpp native evidence."""

import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory


def requested():
    value = os.getenv("VOICE_WHISPER_DEVICE", "legacy")
    if value not in ("legacy", "cuda", "cpu"):
        raise ValueError("VOICE_WHISPER_DEVICE invalide")
    return value


def cuda_evidence(log):
    # Positive GPU setting, device allocation and initialized backend are all
    # required. CUDA_Host denotes host RAM and is not a GPU allocation.
    lines = log.splitlines()
    if "whisper_init_with_params_no_state: use gpu    = 1" not in lines:
        return None
    if "whisper_init_with_params_no_state: use gpu    = 0" in lines:
        return None
    devices = set()
    buffers = set()
    for line in lines:
        match = re.fullmatch(r"whisper_backend_init_gpu: using (CUDA[0-9]{1,3}) backend", line)
        if match:
            devices.add(match[1])
        elif line.startswith("whisper_backend_init_gpu: failed"):
            return None
        match = re.fullmatch(
            r"whisper_model_load: +(CUDA[0-9]{1,3}) total size = +([0-9]+\.[0-9]{2}) MB", line
        )
        if match and float(match[2]) > 0:
            buffers.add(match[1])
    if len(devices) != 1 or devices != buffers:
        return None
    return {"requested": "cuda", "backend": "cuda", "device": next(iter(devices))}


def cpu_evidence(log):
    # Observed in the pinned CPU-only pywhispercpp startup on the VPS.
    # A host allocation by itself also occurs on GPU; require the explicit
    # native no-GPU record and no positive GPU initialization.
    lines = log.splitlines()
    if "whisper_backend_init_gpu: no GPU found" not in lines:
        return None
    if any(line.startswith("whisper_backend_init_gpu: using ") for line in lines):
        return None
    for line in lines:
        match = re.fullmatch(r"whisper_model_load: +CPU total size = +([0-9]+\.[0-9]+) MB", line)
        if match and float(match[1]) > 0:
            return {"requested": "cpu", "backend": "cpu", "device": "CPU"}
    return None


def load_whisper(factory, path, **options):
    if requested() == "legacy":
        return factory(path, redirect_whispercpp_logs_to=None, **options), {
            "requested": "legacy", "backend": "unverified"
        }
    # Called only by the serial STT model lane during strict startup warmup.
    # Do not expose native logs (they include local paths).
    with TemporaryDirectory(prefix="ollobu-whisper-") as directory:
        log = Path(directory) / "native.log"
        model = factory(path, redirect_whispercpp_logs_to=str(log), **options)
        with log.open("rb") as stream:
            raw = stream.read(131073)
        verifier = cuda_evidence if requested() == "cuda" else cpu_evidence
        proof = verifier(raw.decode("utf-8", errors="replace")) if len(raw) <= 131072 else None
        if proof is None:
            del model
            raise RuntimeError("Chargement Whisper demandé non confirmé")
    return model, proof
