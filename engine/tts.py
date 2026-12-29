"""Synthèse locale. Un générateur correspond à une tentative pour une phrase.

Contrat compatible Ollobu pcmstream.ts. L'appelant détient le crédit de lecture,
la politique de repli, le cache et le numéro de tour.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import re
import shutil
import struct
import subprocess
import sys
from collections import deque
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager, suppress
from functools import lru_cache

import aiohttp

from . import kitten, pc_wire, world
from .alignment import MIME, PredictiveStream
from .audio import wav as _wav
from .catalogue import ALL_VOICES, AMBER_EXPRESSION, EXTRA_VOICES, extra_profiles
from .catalogue import profile as voice_profile
from .glossary import pronounce
from .levels import balance, voice_gain
from .local import local_url
from .prosody import (
    ConversationDelivery,
    contextual_rate,
    contour_for,
    delivery_style,
    french,
    french_phrases,
)

MAX_PCM = 8 * 1024 * 1024
MAX_TEXT = 1000
# Rythme relatif, hauteur eSpeak, marge de gain Flite, écart inter-mot eSpeak.
STYLES = {
    "neutral": (1.0, 50, 1.0, 0),
    "warm": (0.95, 46, 1.08, 1),
    "calm": (0.86, 43, 0.9, 2),
    "lively": (1.09, 58, 1.12, 0),
}
_PHONES = {"fr": "fr", "en": "en-us", "zh": "cmn"}
_HAS_WORKER = (
    bool(importlib.util.find_spec("espeakng_loader")) and sys.byteorder == "little"
)
_CLEAN_ENV = {"PATH": os.environ.get("PATH", os.defpath), "LANG": "C.UTF-8"}


@lru_cache(maxsize=1)
def _flite_voices() -> set[str]:
    """Probe the compiled-in filter and actual installed voices only once."""
    if not hasattr(os, "memfd_create") or not os.path.isdir("/proc/self/fd"):
        return set()
    try:
        # list_voices exits with nonzero status even on success.
        p = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-f",
                "lavfi",
                "-i",
                "flite=list_voices=1",
            ],
            capture_output=True,
            timeout=3,
            env=_CLEAN_ENV,
        )
        return set(
            re.findall(r"\] (slt|rms)\s*$", p.stderr.decode(errors="ignore"), re.M)
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()


def _endpoint() -> str:
    raw = os.getenv("VOICE_KOKORO_URL", "").strip()
    if not raw or any(os.getenv(k) == "0" for k in ("VOICE_KOKORO", "VOICE_LOCAL")):
        return ""
    try:
        return local_url(raw)
    except ValueError:
        return ""


# The installed eSpeak build spells Japanese kanji as English placeholders.
# Preserve the diagnostic selectors but never route a user's call to them.
ESPEAK_DISABLED = frozenset({"ja"})


def voices() -> list[dict]:
    """Available = moteur détecté ou endpoint privé configuré, sans test réseau."""
    ff = _flite_voices()
    es = _HAS_WORKER or bool(shutil.which("espeak-ng"))
    kk = bool(_endpoint())
    langs = {s.strip() for s in os.getenv("VOICE_KOKORO_LANGS", "fr,en,zh").split(",")}
    rows = []
    for short, gender in (("slt", "female"), ("rms", "male")):
        rows.append(
            dict(
                id=f"flite-{short}",
                name=f"CMU {short.upper()}",
                lang="en",
                provider="flite",
                gender=gender,
                available=short in ff,
                license="CMU Flite",
            )
        )
    expanded = world.languages()
    for lang in [*_PHONES, *sorted(expanded - world.BASE_LANGS)]:
        for gender, label in (("female", "F3"), ("male", "M3")):
            rows.append(
                dict(
                    id=f"espeak-{lang}-{gender[0]}",
                    name=f"{lang.upper()} · {label}",
                    lang=lang,
                    provider="espeak",
                    gender=gender,
                    available=es and lang not in ESPEAK_DISABLED,
                    license="GPL-3.0-or-later",
                )
            )
    ids = {i.strip() for i in os.getenv("VOICE_KOKORO_IDS", "").split(",") if i.strip()}
    for code, (_, lang, _) in ALL_VOICES.items():
        meta = voice_profile(code)
        enabled = (
            kk
            and lang in langs
            and (not ids or code in ids or meta["modelVoice"] in ids)
            and (code != "fr-nacre" or os.getenv("VOICE_FR_NACRE") == "1")
            and (code != "mix-amber" or os.getenv("VOICE_KOKORO_MIX") == "1")
        )
        rows.append({**meta, "provider": "kokoro", "available": enabled})
    packs = kitten.enabled()
    for code, meta in kitten.KITTEN_FR.items():
        if meta["pack"] in packs:
            enabled = kk and "fr" in langs and (not ids or code in ids)
            rows.append({**meta, "available": enabled})
    if expanded:
        for meta in extra_profiles(EXTRA_VOICES):
            if meta["lang"] in expanded:
                rows.append(
                    {
                        **meta,
                        "provider": "kokoro",
                        "available": kk and (not ids or meta["id"] in ids),
                    }
                )
        for code, meta in world.PROFILES.items():
            if world.active(code):
                rows.append({**meta, "available": kk and (not ids or code in ids)})
    return rows


def _diction(text: str, lang: str, *, glossary=None) -> str:
    # Plain text, never user-supplied SSML, embedded phoneme commands or flags.
    text = re.sub(r"[<>\[\]\x00-\x1f]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(
        r"\bOllobu\b",
        {"fr": "Ollobou", "en": "Ollow boo", "zh": "奥洛布"}.get(lang, "Ollobu"),
        text,
        flags=re.I,
    )
    text = pronounce(text, lang, glossary)
    if lang == "fr":
        return french(text)
    return text.replace("…", ", ").replace(" — ", ", ")


@asynccontextmanager
async def _subprocess(argv: list[str], *, fd: int | None = None, stdin: bytes = b""):
    """Read with backpressure. Drain the pipe after kill to avoid Process.wait deadlocks."""
    opts = {"pass_fds": (fd,)} if fd is not None else {}
    p = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE if stdin else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=_CLEAN_ENV,
        limit=32768,
        **opts,
    )
    try:
        if stdin:
            p.stdin.write(stdin)
            p.stdin.close()
        yield p.stdout
        if await asyncio.wait_for(p.wait(), 2):
            raise RuntimeError("Échec du synthétiseur local")
    finally:
        if p.returncode is None:
            with suppress(ProcessLookupError):
                p.kill()
        # On early playback cancellation a dead process can still have a
        # paused output transport. Drain it even if returncode is known.
        while await p.stdout.read(65536):
            pass
        await p.wait()


@asynccontextmanager
async def _flite(text, voice, speed, gain):
    # FFmpeg flite=textfile needs a seekable input. Anonymous memory keeps
    # private content out of the command line, persistent files and logs.
    fd = os.memfd_create("speech")
    try:
        os.write(fd, text.encode())
        os.lseek(fd, 0, os.SEEK_SET)
        filters = [f"volume={gain:.3f}", "alimiter=limit=0.89:latency=1:level=0"]
        if speed != 1:
            filters.insert(0, f"atempo={speed:.4f}")
        args = [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-filter_threads",
            "1",
            "-f",
            "lavfi",
            "-i",
            f"flite=textfile=/proc/self/fd/{fd}:voice={voice}",
            "-af",
            ",".join(filters),
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "s16le",
            "pipe:1",
        ]
        async with _subprocess(args, fd=fd) as stream:
            yield stream, 16000
    finally:
        os.close(fd)


class _TimedStream:
    """Unpack the worker's bounded frame protocol, retaining absolute IPA onsets."""

    def __init__(self, stream):
        self.stream = stream
        self.marks = deque()

    async def read(self, size):
        try:
            frame = await self.stream.readexactly(4)
        except asyncio.IncompleteReadError as exc:
            if not exc.partial:
                return b""
            raise
        count, n = struct.unpack("<HH", frame)
        if not 0 < 2 * count <= size or n > 256:
            raise RuntimeError("Trame eSpeak invalide")
        events = await self.stream.readexactly(n * 12)
        for at, raw in struct.iter_unpack("<I8s", events):
            symbol = raw.rstrip(b"\0").decode(errors="ignore")
            if symbol:
                self.marks.append((at, symbol))
        return await self.stream.readexactly(2 * count)

    def take(self, start, end):
        result = []
        while self.marks and self.marks[0][0] < end:
            at, symbol = self.marks.popleft()
            if at >= start:
                result.append({"startMs": at - start, "phoneme": symbol})
        return result


class TimedWav(bytes):
    """Synthesizer times relative to this WAV. Predicted token spans carry predicted=True."""

    phonemes: list[dict]


@asynccontextmanager
async def _espeak(text, profile, speed, pitch, gap):
    variant = "f3" if profile["gender"] == "female" else "m3"
    code = (
        _PHONES.get(
            profile["lang"], "pt-br" if profile["lang"] == "pt" else profile["lang"]
        )
        + "+"
        + variant
    )
    if _HAS_WORKER:
        script = os.path.join(os.path.dirname(__file__), "_espeak_worker.py")
        args = [
            sys.executable,
            "-I",
            script,
            code,
            str(round(170 * speed)),
            str(pitch),
            str(gap),
        ]
        async with _subprocess(args, stdin=text.encode()) as stream:
            (hz,) = struct.unpack(
                "<I", await asyncio.wait_for(stream.readexactly(4), 4)
            )
            if not 8000 <= hz <= 48000:
                raise RuntimeError("Cadence eSpeak invalide")
            yield _TimedStream(stream), hz
        return
    args = [
        "espeak-ng",
        "--stdout",
        "--stdin",
        "-b",
        "1",
        "-v",
        code,
        "-p",
        str(pitch),
        "-s",
        str(round(170 * speed)),
        "-a",
        "85",
        "-g",
        str(gap),
    ]
    async with _subprocess(args, stdin=text.encode()) as stream:
        # --stdout uses a placeholder RIFF length. Read until EOF, never trust that length.
        head = await asyncio.wait_for(stream.readexactly(44), 4)
        codec, channels, hz, _, align, depth = struct.unpack_from("<HHIIHH", head, 20)
        if (
            head[:4] != b"RIFF"
            or head[8:16] != b"WAVEfmt "
            or head[36:40] != b"data"
            or (codec, channels, align, depth) != (1, 1, 2, 16)
            or not 8000 <= hz <= 48000
        ):
            raise RuntimeError("Format eSpeak invalide")
        yield stream, hz


@asynccontextmanager
async def _kokoro(text, voice, speed, *, style=None):
    endpoint = _endpoint()
    if not endpoint:
        raise ValueError("Kokoro local indisponible")
    data = {
        "model": world.PROFILES[voice]["provider"]
        if voice in world.PROFILES
        else ("kitten" if voice in kitten.KITTEN_FR else "kokoro"),
        "input": text,
        "speed": speed,
        "response_format": "pcm",
        "stream": True,
        "voice": AMBER_EXPRESSION if voice == "mix-amber" else voice,
    }
    headers = {"Accept-Encoding": "identity", "X-Ollobu-Diction": "ready"}
    formats = {"audio/pcm", "audio/x-pcm", "application/octet-stream"}
    if (
        voice in kitten.KITTEN_FR or voice in world.KIT or voice in world.MIXES
    ) and style is not None:
        # Keep the wire PCM raw. The studio trims once, after prosody.
        headers["X-Ollobu-Level"] = "client-v1"
        headers["X-Ollobu-Alignment"] = "kitten-v1"
        headers["X-Ollobu-Contour"] = style
        formats.add(MIME)
    timeout = aiohttp.ClientTimeout(total=30, connect=3, sock_read=10)
    async with aiohttp.ClientSession(
        timeout=timeout, trust_env=False, auto_decompress=False
    ) as session:
        async with session.post(
            endpoint + "/v1/audio/speech",
            json=data,
            allow_redirects=False,
            headers=headers,
        ) as res:
            if res.status != 200 or res.content_type not in formats:
                raise RuntimeError("Kokoro doit renvoyer du PCM 24 kHz")
            if (
                res.headers.get("Content-Encoding", "identity") != "identity"
                or (res.content_length or 0) > MAX_PCM
            ):
                raise RuntimeError("Flux Kokoro invalide")
            if res.content_type == MIME:
                yield (
                    PredictiveStream(
                        res.content,
                        contour=res.headers.get("X-Ollobu-Contour") == "pitch-v1",
                    ),
                    24000,
                )
            else:
                yield res.content, 24000


async def _packets(
    stream, hz: int, delivery=None, *, contour=None, limit=None, gain=None
) -> AsyncIterator[bytes]:
    # Preserve sample boundaries across arbitrary HTTP/process fragmentation.
    target = hz * 50 // 1000 * 2
    limit = min(MAX_PCM, limit) if limit is not None else MAX_PCM
    total = produced = 0
    odd = b""
    buf = bytearray()

    def frame(size):
        pcm = buf[:size]
        # Delivery tracks its own silence before gain, retaining pause length.
        rendered = delivery.apply(pcm) if delivery else pcm
        wav = _wav(balance(rendered, gain), hz)
        if isinstance(stream, _TimedStream):
            offset = total - len(buf)
            wav = TimedWav(wav)
            wav.phonemes = stream.take(
                round(offset * 500 / hz), round((offset + size) * 500 / hz)
            )
        elif isinstance(stream, PredictiveStream) and contour is None:
            # Source intervals remain valid only when DSP preserves sample count.
            offset = (produced - len(buf)) // 2
            wav = TimedWav(wav)
            wav.phonemes = stream.take(offset, offset + size // 2)
        return wav

    while part := await asyncio.wait_for(stream.read(16384), 12):
        total += len(part)
        if total > limit:
            raise RuntimeError("Flux audio trop long")
        if contour:
            part = odd + part
            end = len(part) - len(part) % 2
            odd = part[end:]
            part = contour.apply(part[:end])
        produced += len(part)
        if produced > limit:
            raise RuntimeError("Flux audio trop long")
        buf.extend(part)
        if produced == len(buf) and buf.startswith(b"RIFF"):
            raise RuntimeError("WAV reçu à la place du PCM")
        while len(buf) >= target:
            yield frame(target)
            del buf[:target]
            target = hz * 200 // 1000 * 2
    if not total or total % 2:
        raise RuntimeError("PCM vide ou tronqué")
    if buf:
        yield frame(len(buf))
    if delivery:
        silence = delivery.tail()
        if produced + len(silence) > limit:
            raise RuntimeError("Flux audio trop long")
        for offset in range(0, len(silence), target):
            yield _wav(balance(silence[offset : offset + target], gain), hz)


class _SelectedPCM:
    """Read the selected Kokoro source through the existing DSP/packetizer."""

    def __init__(self, chunks):
        self.chunks = chunks
        self.pending = b""

    async def read(self, size):
        if not self.pending:
            self.pending = await anext(self.chunks, b"")
        result, self.pending = self.pending[:size], self.pending[size:]
        return result


@asynccontextmanager
async def _select_speech(phrase, voice, chosen, style, pc, trace):
    job = {"type": "tts", "text": phrase, "voice": voice, "speed": chosen}
    if not pc or not pc.audio or not pc_wire.allowed("tts", job):
        async with _kokoro(phrase, voice, chosen, style=style) as stream:
            yield stream
        return

    async def cpu():
        async with _kokoro(phrase, voice, chosen, style=style) as (stream, hz):
            if hz != 24000:
                raise RuntimeError("Fréquence Kokoro invalide")
            while chunk := await stream.read(16384):
                yield chunk

    async with aclosing(pc.dispatch(job, cpu, trace)) as chunks:
        yield _SelectedPCM(chunks), 24000


async def synthesize(
    text: str,
    voice: str,
    speed: float = 1.0,
    style: str = "neutral",
    *,
    glossary=None,
    pc=None,
    trace=None,
) -> AsyncIterator[bytes]:
    """One attempt only. Use contextlib.aclosing if the caller may stop pulling chunks."""
    if (
        not isinstance(text, str)
        or len(text) > MAX_TEXT
        or not isinstance(style, str)
        or style not in STYLES
        or type(speed) not in (int, float)
        or not 0.7 <= speed <= 1.4
    ):
        raise ValueError("Paramètres vocaux invalides")
    profile = next((p for p in voices() if p["id"] == voice and p["available"]), None)
    if not profile:
        raise ValueError("Voix inconnue ou indisponible")
    original = text
    text = _diction(text, profile["lang"], glossary=glossary)
    if not text or len(text) > MAX_TEXT or not any(c.isalnum() for c in text):
        raise ValueError("Texte vocal vide ou trop long")
    style = delivery_style(original, style, voice)
    tempo, pitch, gain, gap = STYLES[style]
    rate = min(1.4, max(0.7, tempo * speed))
    if profile["provider"] == "flite":
        source = _flite(text, voice.split("-")[1], rate, gain)
    elif profile["provider"] == "espeak":
        source = _espeak(text, profile, rate, pitch, gap)
    else:
        french_voice = profile["lang"] == "fr"
        phrases = [text]
        if french_voice and len(pieces := french_phrases(original)) == 2:
            candidate = [_diction(part, "fr", glossary=glossary) for part in pieces]
            if (
                all(any(c.isalpha() for c in part) for part in candidate)
                and sum(map(len, candidate)) <= MAX_TEXT
            ):
                phrases = candidate
        budget = MAX_PCM
        trim = voice_gain(voice) if profile["provider"] == "kitten" else None
        for index, phrase in enumerate(phrases):
            chosen = contextual_rate(phrase, rate, style, voice=voice)
            async with _select_speech(phrase, voice, chosen, style, pc, trace) as (
                stream,
                hz,
            ):
                delivery = ConversationDelivery(
                    phrase,
                    style,
                    hz,
                    breathe=os.getenv("VOICE_BREATH") == "1",
                    tapered_air=french_voice,
                    voice=voice,
                )
                if index + 1 < len(phrases):
                    gap_ms = {"lively": 195, "neutral": 240, "warm": 285, "calm": 330}
                    delivery.pause = round(hz * gap_ms[style] / 1000)
                contour = (
                    contour_for(phrase, style, hz, chosen, voice=voice)
                    if french_voice and not getattr(stream, "contour", False)
                    else None
                )
                async for part in _packets(
                    stream, hz, delivery, contour=contour, limit=budget, gain=trim
                ):
                    budget -= len(part) - 44
                    yield part
        return
    async with source as (stream, hz):
        async for part in _packets(stream, hz):
            yield part
