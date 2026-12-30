"""Opt-in PC speech lanes. Only the installer can fetch model files or wheels."""

import asyncio
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import pc_wire
from .audio import wav

ROOT = Path(__file__).resolve().parents[1]
STT = "ggml-base.bin"
TTS = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")
PACK = (STT, *TTS)
THREADS = max(1, min(4, (os.cpu_count() or 2) // 2))


def library_for(root, mode):
    if mode not in ("cpu", "cuda"):
        return None
    path = root / ("pc-audio-" + mode)
    marker = path / ".provider"
    if (
        path.is_symlink()
        or path.is_junction()
        or marker.is_symlink()
        or not marker.is_file()
        or marker.read_text(encoding="ascii") != mode
    ):
        return None
    return path


def _verified(directory, name):
    from scripts.models import FILES, verify

    path = directory / name
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("Modèle audio manquant")
    verify(path, *FILES[name][1:])
    return str(path.resolve())


def _offline():
    if sys.platform.startswith("linux"):
        from .isolate import offline

        offline()


def _onnx(rt, path, cuda):
    rt.disable_telemetry_events()
    options = rt.SessionOptions()
    if os.getenv("VOICE_ONNX_ARENA") == "0":
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
    options.intra_op_num_threads = THREADS
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    providers = ["CPUExecutionProvider"]
    if cuda:
        if "CUDAExecutionProvider" not in rt.get_available_providers():
            raise RuntimeError("Pilote CUDA absent")
        rt.preload_dlls()
        # Kokoro INT8 includes CPU operators. Prefer CUDA where supported.
        providers.insert(0, "CUDAExecutionProvider")
    session = rt.InferenceSession(path, sess_options=options, providers=providers)
    if session.get_providers()[0] != providers[0]:
        raise RuntimeError("Fournisseur audio inactif")
    session.disable_fallback()
    return session


class PCAudio:
    """One native worker per capability. Never queue private audio behind cancelled work."""

    def __init__(self, directory=None):
        self.directory = Path(directory) if directory is not None else ROOT / "models"
        self.backend = {}
        self._closed = False
        self._warming = asyncio.Lock()
        self._asr = self._synth = None
        self._pending = {}
        self._pools = {
            k: ThreadPoolExecutor(1, thread_name_prefix="pc-" + k, initializer=_offline)
            for k in pc_wire.KINDS
        }

    async def _run(self, kind, fn, *args):
        if self._closed:
            raise RuntimeError("Audio fermé")
        native = self._pending.get(kind)
        if native is not None and not native.done():
            raise RuntimeError("Calcul en cours")
        future = self._pools[kind].submit(fn, *args)
        self._pending[kind] = future
        # A cancelled asyncio waiter cannot stop an ongoing native call. Track
        # that actual future until it completes so the next turn can fail fast.
        loop = asyncio.get_running_loop()

        def release(done):
            # A completed future retains the WAV/transcript or the exception.
            # Do not keep it between conversations, even if its waiter left.
            if self._pending.get(kind) is done:
                self._pending.pop(kind)

        future.add_done_callback(lambda done: loop.call_soon_threadsafe(release, done))
        return await asyncio.wrap_future(future)

    def _warm_stt(self):
        path = _verified(self.directory, STT)
        from pywhispercpp.model import Model

        self._asr = Model(
            path,
            n_threads=THREADS,
            print_progress=False,
            print_realtime=False,
            print_timestamps=False,
            no_context=True,
            redirect_whispercpp_logs_to=None,
        )
        self._decode(bytes(64000), "fr")
        return "whisper.cpp-cpu"

    def _warm_tts(self, cuda):
        model, voices = (_verified(self.directory, name) for name in TTS)
        import onnxruntime as rt
        from kokoro_onnx import Kokoro

        for use_gpu in (True, False) if cuda else (False,):
            try:
                session = _onnx(rt, model, use_gpu)
                self._synth = Kokoro.from_session(session, voices)
                self._render("Bonjour.", "ff_siwis", 1.0)
                self._render("Hello.", "af_heart", 1.0)
                return "onnx-cuda+cpu" if use_gpu else "onnx-cpu"
            except Exception:
                self._synth = None
                if not use_gpu:
                    raise

    async def warm(self):
        async with self._warming:
            if self._closed:
                return set()
            cuda = False
            if sys.platform == "win32":
                marker = ROOT / ".pc-audio"
                if not marker.is_file() or marker.is_symlink():
                    return set()
                choice = marker.read_text(encoding="ascii")
                library = library_for(ROOT, choice)
                if library is None:
                    return set()
                cuda = choice == "cuda"
                if str(library) not in sys.path:
                    sys.path.insert(0, str(library))

            async def probe(kind, fn, *args):
                if kind in self.backend:
                    return
                try:
                    mode = await self._run(kind, fn, *args)
                except Exception:
                    # Missing wheels, drivers or models only disable this lane.
                    return
                if not self._closed:
                    self.backend[kind] = mode

            await asyncio.gather(
                probe("stt", self._warm_stt),
                probe("tts", self._warm_tts, cuda),
            )
            return set(self.backend)

    def _decode(self, pcm, lang):
        import numpy as np

        from .inference import whisper_probabilities, whisper_text

        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        # Bound encoder work for complete short, fixed-language utterances.
        ctx = 0
        if 20800 <= len(samples) <= 128000:
            ctx = min(512, max(192, len(samples) // 320 + 64))
        text = whisper_text(self._asr, samples, lang, ctx, "")
        probs = whisper_probabilities(self._asr)
        uncertain = (
            not text
            or "[" in text
            or "♪" in text
            or not probs
            or sum(probs) / len(probs) < 0.74
            or min(probs) < 0.105
        )
        return {"text": text, "lang": lang, "uncertain": uncertain}

    async def transcribe(self, pcm, lang):
        if (
            "stt" not in self.backend
            or lang not in pc_wire.LANGUAGES
            or not isinstance(pcm, bytes)
            or len(pcm) % 2
            or not 5760 <= len(pcm) <= pc_wire.MAX_INPUT
            or pcm.startswith(b"RIFF")
        ):
            raise ValueError("Demande de transcription refusée")
        return await self._run("stt", self._decode, pcm, lang)

    def _render(self, text, voice, speed):
        from .inference import kokoro_pcm

        pcm = kokoro_pcm(self._synth, text, voice, speed)
        if not 2400 <= len(pcm) <= pc_wire.MAX_OUTPUT or not any(pcm):
            raise ValueError("Durée ou niveau incorrect")
        return wav(pcm, 24000)

    async def speak(self, text, voice, speed):
        if (
            "tts" not in self.backend
            or not pc_wire.allowed(
                "tts", {"text": text, "voice": voice, "speed": speed}
            )
            or not text.strip()
            or "\0" in text
        ):
            raise ValueError("Demande de synthèse refusée")
        return await self._run("tts", self._render, text, voice, float(speed))

    async def close(self):
        self._closed = True
        for pool in self._pools.values():
            await asyncio.to_thread(pool.shutdown, wait=True, cancel_futures=True)
        self._pending.clear()
        self._synth = self._asr = None
        self.backend.clear()
