"""Private Kitten stream. Token intervals are estimates, never measured phones."""

import asyncio
import struct
from collections import deque

import numpy as np

MIME = "application/vnd.ollobu.kitten-v1"
_HEADER = struct.Struct("<4sII")
_CUE = struct.Struct("<II8s")
_LIMIT = 8 * 1024 * 1024
_HOP = 120  # 5 ms, always 24 kHz
_TOKEN = 600  # 25 ms per predicted frame, verified against the actual PCM
_VOWELS = "aeiouyɑɐæəɛɜɚɪɯøœɔʌʊɒɤ"


class PredictedAudio(bytes):
    """Mono s16le at 24 kHz and model-derived spans, in samples after trimming."""

    alignment: tuple


def _lag(samples, regions):
    """Align the predicted sonority envelope to the actual voice, within 150 ms.

    Only correct a global offset with sufficient evidence. Neither waveform
    energy nor the decoder's token boundaries identify ground-truth phonemes.
    """
    if len(samples) < 20 * _HOP:
        return 0
    signal = np.frombuffer(samples, dtype="<i2")
    windows = signal[: signal.size // _HOP * _HOP].reshape(-1, _HOP).astype(np.float32)
    rms = np.sqrt(np.mean(windows * windows, axis=1))
    measured = np.minimum(rms / max(200, float(rms.max()) * 0.45), 1.0)
    expected = np.zeros_like(measured)
    for start, end, sound in regions:
        weight = 1 if sound[0] in _VOWELS else 0.08 if sound[0] in "pbtdk" else 0.42
        expected[start // _HOP : end // _HOP] = weight
    norm = float(np.linalg.norm(expected) * np.linalg.norm(measured))
    if norm < 1:
        return 0
    # Positive lag moves the predicted intervals later in the PCM.
    scores = np.correlate(np.pad(measured, 30), expected, mode="valid") / norm
    best = int(scores.argmax())
    if scores[best] < 0.48 or scores[best] < scores[30] + 0.035 or best in (0, 60):
        return 0
    return (best - 30) * _HOP


def predict(ids, durations, symbols, original_length, pcm, crop):
    """Exclude sentinels, attach stress and nasal marks, then shift once."""
    if (
        durations is None
        or durations.shape != ids.shape
        or durations.dtype.kind not in "iu"
        or len(ids) < 4
        or np.any(durations <= 0)
        or np.any(durations > original_length // _TOKEN)
        or int(durations.sum()) * _TOKEN != original_length
    ):
        return []
    size = len(pcm) // 2
    regions = []
    pos = -crop
    stress = None
    for i, (token, n) in enumerate(zip(ids, durations, strict=True)):
        start = pos
        pos += int(n) * _TOKEN
        if not 0 < i < len(ids) - 2:
            continue
        sound = symbols.get(int(token), "")
        if sound in ("ˈ", "ˌ"):
            stress = start
            continue
        if sound in ("̃", "ː", "ˑ") and regions and regions[-1][1] == start:
            if len((regions[-1][2] + sound).encode()) <= 8:
                regions[-1][2] += sound
            regions[-1][1] = min(size, pos)
        elif sound.isalpha() and pos > 0 and start < size:
            begin = start if stress is None else stress
            regions.append([max(0, begin), min(size, pos), sound])
        stress = None
    delta = _lag(pcm, regions)
    return [
        (max(0, start + delta), min(size, end + delta), sound)
        for start, end, sound in regions
        if start + delta < size and end + delta > 0
    ]


def prefix(pcm, alignment):
    """Per-clause length and intervals. Sent only to opted-in local decoders."""
    return _HEADER.pack(b"KTV1", len(pcm), len(alignment)) + b"".join(
        _CUE.pack(start, end, symbol.encode()) for start, end, symbol in alignment
    )


class PredictiveStream:
    """Bounded framing, no transcript or duplicate audio buffer in memory."""

    def __init__(self, stream, *, contour=False):
        self.stream = stream
        self.contour = contour
        self.remaining = self.total = self.cues = 0
        self.marks = deque()

    async def read(self, size):
        if not self.remaining:
            try:
                raw = await self.stream.readexactly(_HEADER.size)
            except asyncio.IncompleteReadError as exc:
                if not exc.partial:
                    return b""
                raise
            magic, length, count = _HEADER.unpack(raw)
            if (
                magic != b"KTV1"
                or not length
                or length % 2
                or self.total + length > _LIMIT
                or count + self.cues > 8192
            ):
                raise ValueError("En-tête phonétique invalide")
            markers = await self.stream.readexactly(_CUE.size * count)
            previous = 0
            offset = self.total // 2
            for start, end, raw_symbol in _CUE.iter_unpack(markers):
                symbol = raw_symbol.rstrip(b"\0").decode()
                if not (
                    previous <= start < end <= length // 2
                    and symbol
                    and symbol[0].isalpha()
                    and all(c in "̃ːˑ" for c in symbol[1:])
                ):
                    raise ValueError("Repère phonétique invalide")
                self.marks.append((offset + start, offset + end, symbol))
                previous = end
            self.cues += count
            self.remaining = length
            self.total += length
        n = min(size, self.remaining)
        data = await self.stream.readexactly(n)
        self.remaining -= n
        return data

    def take(self, start, end):
        """Intersect with the local WAV. Repeat a crossing cue at offset zero."""
        result = []
        while self.marks and self.marks[0][0] < end:
            a, b, symbol = self.marks[0]
            left = round(max(a - start, 0) / 24, 3)
            right = round((min(b, end) - start) / 24, 3)
            if left < right:
                result.append(
                    {
                        "startMs": left,
                        "endMs": right,
                        "phoneme": symbol,
                        "predicted": True,
                    }
                )
            if b > end:
                break
            self.marks.popleft()
        return result
