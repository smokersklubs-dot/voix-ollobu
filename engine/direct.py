"""Experimental single-turn English speech-to-speech. No network, no transcript."""

import hashlib
import os
import stat
import struct
import subprocess
import tempfile
from io import BytesIO
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import perf_counter
from zipfile import ZipFile

import numpy as np

from .audio import wav
from .isolate import offline

REVISION = "7d525f883a077e20afb782f2ff618edcae0e39e4"
RUNNER = "llama-liquid-audio-ubuntu-x64"
MODEL = "LFM2.5-Audio-1.5B-Q4_0.gguf"
# LiquidAI/LFM2.5-Audio-1.5B-GGUF, Hugging Face LFS sizes and SHA-256.
FILES = {
    RUNNER + ".zip": (
        13241089,
        "e587627538182b23b7aa3a37fdeea7a858b4edf38aeaa89637cc87300d209d3e",
    ),
    MODEL: (
        695750880,
        "3583bee853be20331ca342b0593fefd8acc43fb61a41ec6f1a1dc7465823e0d8",
    ),
    "mmproj-" + MODEL: (
        219511136,
        "6b483682c263b100f8cc8022d61507e446b1d320b9febc328e7960f72d03f7ea",
    ),
    "tokenizer-" + MODEL: (
        50546112,
        "01ec6afe4578bb1e02a4d43d87e7e5827d6b3d94d2d36912ee931b9c3050f1c1",
    ),
    "vocoder-" + MODEL: (
        108986560,
        "423cfcb054f41b69a5706226c243abc96d2531c3aff1121f7a2ed17149b79c95",
    ),
}
MAX_REPLY = 44 + 4 * 24000 * 30


@dataclass(frozen=True)
class DirectReply:
    audio: bytes
    elapsed_ms: float
    run_ms: float


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise CancelledError()


def _verify(file, expected, cancel, retain=False):
    size, digest = expected
    info = os.fstat(file.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_size != size:
        raise ValueError("Taille du modèle direct incorrecte")
    actual = hashlib.sha256()
    # Keep a verified copy of executable code, even if an administrator later
    # writes to the original archive. Model data stays on its verified descriptor.
    archive = BytesIO() if retain else None
    while block := file.read(2 * 1024 * 1024):
        _check(cancel)
        actual.update(block)
        if archive is not None:
            archive.write(block)
    if actual.hexdigest() != digest:
        raise ValueError("Empreinte du modèle direct incorrecte")
    file.seek(0)
    return archive


def _convert(data):
    # This pinned runner emits canonical mono IEEE float WAV. Reject any other format.
    if not 44 < len(data) <= MAX_REPLY or len(data) % 4:
        raise ValueError("Taille de la réponse directe incorrecte")
    header = struct.unpack_from("<4sI8sIHHIIHH4sI", data)
    if header != (
        b"RIFF",
        len(data) - 8,
        b"WAVEfmt ",
        16,
        3,
        1,
        24000,
        96000,
        4,
        32,
        b"data",
        len(data) - 44,
    ):
        raise ValueError("Format de réponse directe incorrect")
    signal = np.frombuffer(data, dtype="<f4", offset=44)
    peak = float(np.abs(signal).max())
    if not 0.001 <= peak <= 8.0:
        raise ValueError("Signal direct vide ou non fini")
    pcm = np.rint(signal * (32767.0 / max(1.0, peak))).astype("<i2")
    return wav(pcm.tobytes(), 24000)


def _execute(args, folder, runner, fds, cancel):
    env = {
        "LD_LIBRARY_PATH": str(runner),
        "HOME": str(folder),
        "LANG": "C.UTF-8",
        "OMP_NUM_THREADS": "2",
    }
    _check(cancel)
    start = perf_counter()
    with subprocess.Popen(
        args,
        cwd=folder,
        env=env,
        pass_fds=fds,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    ) as process:
        try:
            while process.poll() is None:
                _check(cancel)
                if perf_counter() - start > 60:
                    raise TimeoutError("Délai du modèle direct dépassé")
                if os.fstat(fds[1]).st_size > MAX_REPLY:
                    raise ValueError("Réponse directe trop longue")
                try:
                    process.wait(timeout=0.02)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            raise RuntimeError("Échec du moteur audio direct")
    return (perf_counter() - start) * 1000


def _worker(source, directory, cancel, start):
    offline()
    _check(cancel)
    with tempfile.TemporaryDirectory() as work, ExitStack() as stack:
        folder = Path(work).resolve()
        runner = folder / RUNNER
        binary = runner / "llama-liquid-audio-cli"
        # Only pass anonymous memory to the CLI. Keep its temporary file names fixed.
        fds = []
        for name in ("input.wav", "output.wav"):
            fd = os.memfd_create(name)
            stack.callback(os.close, fd)
            fds.append(fd)
            (folder / name).symlink_to(f"/proc/self/fd/{fd}")
        if os.pwrite(fds[0], source, 0) != len(source):
            raise OSError("Écriture PCM incomplète")
        for name, expected in FILES.items():
            fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            file = stack.enter_context(os.fdopen(fd, "rb"))
            distribution = _verify(file, expected, cancel, retain=name.endswith(".zip"))
            if distribution is not None:
                # Only extract the byte-for-byte authenticated official distribution.
                with ZipFile(distribution) as archive:
                    archive.extractall(folder)
                binary.chmod(0o700)
            else:
                fds.append(fd)
                (folder / name).symlink_to(f"/proc/self/fd/{fd}")
        args = [
            str(binary),
            "-m",
            MODEL,
            "-mm",
            "mmproj-" + MODEL,
            "-mv",
            "vocoder-" + MODEL,
            "--tts-speaker-file",
            "tokenizer-" + MODEL,
            "-sys",
            "Respond with interleaved text and audio.",
            "--audio",
            "input.wav",
            "--output",
            "output.wav",
            "--offline",
            "--log-disable",
            "-t",
            "2",
            "-tb",
            "2",
            "-c",
            "1024",
            "-n",
            "160",
            "-s",
            "42",
        ]
        run_ms = _execute(args, folder, runner, fds, cancel)
        _check(cancel)
        audio = _convert(os.pread(fds[1], MAX_REPLY + 1, 0))
    _check(cancel)
    return DirectReply(audio, (perf_counter() - start) * 1000, run_ms)


def respond(source: bytes, directory: Path, cancel: Event | None = None) -> DirectReply:
    """Blocking, one utterance in English. Use a serial worker and set cancel on disconnect."""
    start = perf_counter()
    _check(cancel)
    if not isinstance(source, bytes) or not 44 + 6400 <= len(source) <= 44 + 15 * 32000:
        raise ValueError("Audio direct attendu entre 0,2 et 15 secondes")
    pcm = source[44:]
    if (
        len(pcm) % 2
        or wav(pcm, 16000) != source
        or np.max(np.abs(np.frombuffer(pcm, "<i2").astype(np.int32))) < 104
    ):
        raise ValueError("WAV direct non canonique ou silencieux")
    with ThreadPoolExecutor(1, initializer=offline) as pool:
        return pool.submit(_worker, source, Path(directory), cancel, start).result()
