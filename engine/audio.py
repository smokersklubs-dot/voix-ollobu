"""16 kHz PCM capture, frame clock independent of network packet boundaries."""

import io
import math
import os
import sys
import wave
from array import array
from collections import deque

FRAME = 640  # 20 ms


def wav(pcm, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(pcm)
    return buf.getvalue()


def pcm_info(data, expected=None):
    with wave.open(io.BytesIO(data), "rb") as w:
        rate = w.getframerate()
        if (
            w.getnchannels() != 1
            or w.getsampwidth() != 2
            or not 8000 <= rate <= 48000
            or (expected and rate != expected)
            or not w.getnframes()
        ):
            raise ValueError("WAV PCM invalide")
        raw = w.readframes(w.getnframes())
        if len(raw) != w.getnframes() * 2:
            raise ValueError("WAV incomplet")
        return raw, rate


def level(pcm):
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    mean = sum(samples) / len(samples)
    return math.sqrt(max(0.0, sum(x * x for x in samples) / len(samples) - mean * mean))


class Endpoint:
    """Hysteresis, pre-roll and longer pauses while the phrase is still short."""

    _REGULAR = (54, 140, 250, 400, 600, 800, 1000)
    # A non-preemptible partial on the same lane as the private decoder can
    # delay a final result by its entire remaining compute time.
    _LIVE = (100, *_REGULAR[1:])
    _EXPERIMENT = (130, 195, *_REGULAR[2:])

    def __init__(self, early=False, *, short_reads=False):
        self.accelerate = False
        self.v11 = os.getenv("VOICE_V11_ENDPOINT") == "1"
        self.v21 = os.getenv("VOICE_V21_CALL") == "1"
        self.fast_turns = os.getenv("VOICE_V19_TURN") == "1" or self.v21
        self.question_ready = False
        self.live_previews = self._EXPERIMENT if self.v11 or self.fast_turns else self._LIVE
        self.short_reads = early and short_reads
        self.read_ready = False
        self.early = early
        self.extra = self.last_pause = self.attempts = 0
        self.preparing = False
        self.hint_voiced = 0
        self.rest = b""
        self.preroll = deque(maxlen=10)
        self.noise = 80.0
        self.speaking = False
        self.frames = []
        self.hot = self.quiet = self.voiced = self.count = 0

    def feed(self, pcm):
        self.rest += pcm
        while len(self.rest) >= FRAME:
            frame, self.rest = self.rest[:FRAME], self.rest[FRAME:]
            self.count += 1
            rms = level(frame)
            active = rms > max(
                265 if self.speaking else 470,
                self.noise * (2 if self.speaking else 3.2),
            )
            if not self.speaking:
                self.preroll.append(frame)
                self.hot = self.hot + 1 if active else 0
                if not active:
                    self.noise = 0.96 * self.noise + 0.04 * min(500, rms)
                if self.hot < 4:
                    continue
                self.frames = list(self.preroll)
                self.preroll.clear()
                self.voiced = self.hot
                self.attempts = self.extra = self.hint_voiced = 0
                self.preparing = False
                self.speaking = True
                self.question_ready = False
                self.read_ready = False
                yield "start", None
                continue
            self.frames.append(frame)
            self.voiced += int(active)
            self.quiet = 0 if active else self.quiet + 1
            n = len(self.frames)
            limit = 34 if self.voiced < 55 else 25
            if self.early:
                if active:
                    self.extra = 0
                # A resumption, or even a quiet trailing consonant after
                # precomputation, invalidates the provisional audio prefix.
                if self.preparing and (active or rms > max(135, self.noise * 1.35)):
                    self.read_ready = self.question_ready = False
                    self.preparing = False
                    yield "resume", None
                if self.accelerate and self.read_ready and self.preparing:
                    # Only a verified private draft or read-only result can
                    # shorten a long, clear turn. Breaths and uncertain words
                    # leave read_ready unset; renewed energy revokes it above.
                    limit = min(limit, 19 if self.v11 and self.voiced >= 55 else 21)
                elif self.short_reads and self.read_ready and self.preparing:
                    limit = min(limit, 19)
                if (
                    self.fast_turns and self.accelerate and self.question_ready
                    and self.preparing and not self.extra
                ):
                    # A complete local question after a single clear pause.
                    # Retain more silence on a short contextual follow-up.
                    limit = min(limit, 18 if self.voiced >= 55 else 26)
                wait = 5 if self.short_reads else 8
                if self.accelerate:
                    # A near-silent drop can start a private decode sooner. A
                    # quieter consonant still invalidates it on the next frame.
                    wait = 2 if rms < max(100, self.noise) and n >= 56 else 4
                if self.v21 and self.accelerate and n >= 56:
                    # Inside a word, a low-energy consonant can occupy the
                    # decoder past the real pause. Let the level settle before
                    # issuing speculative work. Silence still starts at 40 ms.
                    settled = rms < max(24, min(100, self.noise * 0.5))
                    probe = 2 <= self.quiet <= 6 and settled
                else:
                    probe = wait <= self.quiet <= (4 if self.accelerate else wait)
                if not self.preparing and (
                    probe or (self.accelerate and self.quiet == 8)
                ) and self.voiced >= 9:
                    if self.voiced <= self.hint_voiced:
                        self.extra = 18
                    size = n + limit - self.quiet
                    if 80 <= size <= 400 and self.attempts < (
                        4 if self.accelerate else 2
                    ):
                        self.attempts += 1
                        self.preparing = True
                        yield (
                            "prepare",
                            b"".join(self.frames) + bytes(FRAME * (limit - self.quiet)),
                        )
            if self.quiet >= limit + self.extra or n >= 1250:
                self.last_pause = self.quiet * 20
                segment = b"".join(self.frames) if self.voiced >= 9 else b""
                self.speaking = False
                self.frames = []
                self.hot = self.voiced = self.quiet = 0
                yield "end", segment
            elif (
                n in (self.live_previews if self.accelerate else self._REGULAR)
                and self.quiet < 5
                and not (self.v21 and self.accelerate and self.quiet)
                and not ((self.v11 or self.fast_turns) and self.accelerate and self.preparing)
            ):
                yield "partial", b"".join(self.frames)
