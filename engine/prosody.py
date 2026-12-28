"""French diction and streaming controls for conversational neural voices."""

import re
from datetime import date

import numpy as np

_SMALL = [
    "zéro",
    "un",
    "deux",
    "trois",
    "quatre",
    "cinq",
    "six",
    "sept",
    "huit",
    "neuf",
    "dix",
    "onze",
    "douze",
    "treize",
    "quatorze",
    "quinze",
    "seize",
    "dix-sept",
    "dix-huit",
    "dix-neuf",
]
_TENS = ("", "", "vingt", "trente", "quarante", "cinquante", "soixante")
_MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


def _number(n):
    """French cardinal for a positive number with up to four digits, or zero."""
    if n < 20:
        return _SMALL[n]
    if n >= 1000:
        k, rem = divmod(n, 1000)
        prefix = "mille" if k == 1 else _number(k) + " mille"
    elif n >= 100:
        k, rem = divmod(n, 100)
        prefix = "cent" if k == 1 else _number(k) + (" cent" if rem else " cents")
    elif n >= 80:
        prefix, rem = "quatre-vingt", n - 80
        return prefix + "-" + _number(rem) if rem else "quatre-vingts"
    else:
        tens = min(n // 10, 6)
        prefix, rem = _TENS[tens], n - 10 * tens
        if rem in (1, 11):
            return prefix + " et " + _number(rem)
        return prefix + ("-" + _number(rem) if rem else "")
    return prefix + (" " + _number(rem) if rem else "")


def _clock(match):
    h, minute = int(match[1]), int(match[2] or 0)
    if h in (0, 12) and re.search(
        r"\b(à|vers|dès|après|avant|il est) $",
        match.string[: match.start()],
        re.IGNORECASE,
    ):
        hour = "minuit" if h == 0 else "midi"
    else:
        hour = "une heure" if h == 1 else _number(h) + (" heures" if h else " heure")
    return hour + (" " + _number(minute) if minute else "")


def _day(match):
    d, m, y = map(int, match.groups())
    try:
        date(y, m, d)
    except ValueError:
        return match[0]
    return " ".join(("premier" if d == 1 else _number(d), _MONTHS[m - 1], _number(y)))


def _money(match):
    euros = int(match[1].replace(" ", ""))
    cents = int((match[2] or "").ljust(2, "0"))
    if not euros and cents:
        return _number(cents) + (" centime" if cents == 1 else " centimes")
    whole = _number(euros) + (" euro" if euros < 2 else " euros")
    if 0 < cents < 10:
        return (
            whole
            + " et "
            + _number(cents)
            + (" centime" if cents == 1 else " centimes")
        )
    return whole + (" " + _number(cents) if cents else "")


def french(text: str) -> str:
    """Expand only unambiguous forms. Never edit the original transcript."""
    # Keep unrecognised values verbatim, e.g. versions, ratios or dates with short years.
    text = re.sub(r"(?<![\w/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\w/])", _day, text)
    text = re.sub(
        r"(?<![\w:])([01]?\d|2[0-3])(?:(?: *[hH] *|:)([0-5]\d)| *[hH](?! *\d))(?![\w:])",
        _clock,
        text,
    )
    text = re.sub(
        r"(?<![\w,./])(?<!\d )(\d{1,4}|\d \d{3})(?:,(\d{1,2}))? *(?:€|EUR\b)",
        _money,
        text,
    )
    text = re.sub(r"(?<=\d) *%", " pour cent", text)
    text = re.sub(r"(?<=\d) *°C\b", " degrés Celsius", text)
    text = re.sub(r"\bMme\.? (?=[A-ZÀ-Ü])", "Madame ", text)
    text = re.sub(r"\bM\. (?=[A-ZÀ-Ü])", "Monsieur ", text)
    text = re.sub(r"\bDr\.? (?=[A-ZÀ-Ü])", "Docteur ", text)
    text = re.sub(r"\bRDV\b", "rendez-vous", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(IA|PDF|TTC|TVA|SAV|API)\b", lambda m: " ".join(m[0]), text)
    text = re.sub(r"(?:\.{3,}|…| +[—–] +)", ", ", text)
    text = re.sub(r"(?<!\d) *,+", ",", text)
    return re.sub(r" +([!?.])", r"\1", " ".join(text.split())).strip()


# Current-sample weight, previous-sample weight, gain. Unit DC gain before trim.
# A mild high shelf for lively, a gentle low pass for quiet, slower speech.
_COLOUR = {
    "neutral": (1.0, 0.0, 1.0),
    "warm": (0.86, 0.14, 1.0),
    "calm": (0.80, 0.20, 0.92),
    "lively": (1.09, -0.09, 0.99),
}
# Minimum trailing low-energy interval in milliseconds for clause, statement, question.
_GAP = {
    "neutral": (55, 105, 125),
    "warm": (80, 145, 165),
    "calm": (110, 190, 210),
    "lively": (40, 75, 85),
}


class FrenchDelivery:
    """Per-utterance colour and punctuation pauses. No lookahead or time warping."""

    def __init__(self, text: str, style: str, hz: int):
        self.last = 0
        self.quiet = 0
        self.heard = False
        self.weight, self.memory, self.gain = _COLOUR[style]
        last = text.rstrip(' "»”’)').strip()[-1:]
        clause, sentence, question = _GAP[style]
        pause = {
            ",": clause,
            ":": clause,
            ";": clause,
            ".": sentence,
            "!": sentence,
            "?": question,
        }.get(last, 0)
        self.pause = round(hz * pause / 1000)

    def apply(self, pcm: bytes) -> bytes:
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        if self.memory:
            prev = np.empty_like(x)
            prev[0], prev[1:] = self.last, x[:-1]
            self.last = x[-1]
            x = (self.weight * x + self.memory * prev) * self.gain
            # Only compress material above -1 dBFS, without clipping peak transients.
            loud = np.abs(x) > 29200.0
            if loud.any():
                p = x[loud]
                x[loud] = np.sign(p) * (
                    29200.0 + 3000.0 * np.tanh((np.abs(p) - 29200.0) / 3000.0)
                )
            pcm = np.rint(x).astype("<i2").tobytes()
        signal = np.flatnonzero(np.abs(x) >= 104.0)  # approx. -50 dBFS
        if signal.size:
            self.heard = True
            self.quiet = len(x) - int(signal[-1]) - 1
        else:
            self.quiet += len(x)
        return pcm

    def tail(self) -> bytes:
        if not self.heard:
            return b""
        return bytes(max(0, self.pause - self.quiet) * 2)


# These are delivery cues from the answer, never a diagnosis of the speaker's mood.
_SOFT = re.compile(
    r"\b(je comprends|pas de souci|prends ton temps|on a le temps|je suis désolé[e]?|"
    r"take your time|no rush|i understand|i'm sorry|no worries)\b|别担心|慢慢来|不着急|我理解"
)
_UPBEAT = re.compile(
    r"\b(bravo|super|génial|félicitations|excellente nouvelle|bien joué|"
    r"well done|congratulations|great news|wonderful|excellent)\b|太好了|恭喜|真棒"
)


def intent(text: str) -> str:
    line = text.strip().casefold().replace("’", "'").rstrip(' "»”’）)')
    if _SOFT.search(line):
        return "reassure"
    if line.endswith(("?", "？")):
        return "question"
    if line.endswith(("!", "！")) and _UPBEAT.search(line):
        return "celebrate"
    if line.endswith((":", "：", ";", "；", ",", "，", "、")):
        return "continue"
    return "statement"


def contextual_rate(text, speed, style):
    kind = intent(text)
    factor = {
        "reassure": 0.94,
        "celebrate": 1.045,
        "question": 0.98,
        "continue": 1.015,
    }.get(kind, 1.0)
    # Keep an explicit slow/fast preference dominant over punctuation.
    if style in {"calm", "lively"}:
        factor = (factor + 1.0) / 2
    return min(1.4, max(0.7, speed * factor))


class ConversationDelivery(FrenchDelivery):
    """Streaming DSP on neural speech, local to the current utterance."""

    def __init__(self, text, style, hz, *, breathe=False, tapered_air=False):
        super().__init__(
            text.translate(str.maketrans("。？！：；，、", ".?!:;,,")), style, hz
        )
        self.tapered_air = tapered_air
        self.kind = intent(text)
        self.hz = hz
        if self.kind == "reassure":
            self.memory = min(0.24, self.memory + 0.05)
            self.weight = 1.0 - self.memory
            self.gain *= 0.97
            self.pause += round(hz * 0.045)
        elif self.kind == "celebrate":
            self.memory = max(-0.11, self.memory - 0.04)
            self.weight = 1.0 - self.memory
        # A breath is explicitly opt-in. Only permit it at a complete boundary,
        # after at least four seconds of actual audio. Never fake timing cues.
        self.breathe = (
            breathe
            and text.rstrip(' "»”’）)').endswith((".", "。", "!", "！"))
            and self.kind in ("statement", "reassure")
            and style in ("warm", "calm")
        )
        self.count = 0

    def apply(self, pcm):
        self.count += len(pcm) // 2
        return super().apply(pcm)

    def tail(self):
        if not (
            self.breathe
            and self.heard
            and self.count >= 4 * self.hz
            and self.quiet < 0.145 * self.hz
        ):
            return super().tail()
        # A very quiet, shaped exhalation from filtered noise. No human recordings.
        n = round(0.135 * self.hz)
        rng = np.random.default_rng(self.count)
        white = rng.standard_normal(n)
        air = np.convolve(
            white, [-0.1, -0.25, -0.15, 0.0, 0.15, 0.25, 0.1], mode="same"
        )
        u = np.linspace(0.0, 1.0, n)
        if self.tapered_air:
            # Rapid onset and a longer quiet release. No breath without opt-in.
            apex = 0.26 if self.kind == "reassure" else 0.37
            u = np.interp(u, [0, apex, 1], [0, 0.5, 1])
        air *= np.sin(np.pi * u) ** 2
        air *= 135.0 / max(0.001, float(np.max(np.abs(air))))
        start = max(0, round(0.045 * self.hz) - self.quiet)
        end = max(round(0.04 * self.hz), self.pause - self.quiet - start - n)
        return bytes(start * 2) + np.rint(air).astype("<i2").tobytes() + bytes(end * 2)


def french_phrases(source):
    """Honour one written hesitation. Keep unmarked text and dotted tokens intact."""
    split = re.split(r"(?<!\.)\.{3}(?!\.)\s+|…\s+", source.strip(), maxsplit=1)
    if len(split) == 2 and all(re.search(r"[^\W\d_]", part) for part in split):
        return [split[0].rstrip() + ",", split[1]]
    return [source]


# Seconds from actual speech onset, pitch in cents, level in dB. The contour
# controls rendering, never animation or alignment. Keep changes small because
# varying playback speed also moves formants. No artificial words or vowels.
_GESTURES = {
    "celebrate": (
        (0, 0, 0),
        (0.17, 138, 1.85),
        (0.44, 58, 0.6),
        (0.72, 15, 0),
        (1.11, 81, 1.05),
        (1.85, 15, 0.12),
        (2.6, 0, 0),
    ),
    "reassure": (
        (0, 0, 0),
        (0.26, -62, -0.95),
        (0.59, -8, 0.15),
        (1.0, -40, -0.42),
        (2.1, -12, 0.15),
        (3.0, 0, 0),
    ),
    "question": (
        (0, 0, 0),
        (0.28, 27, 0.45),
        (0.72, -21, -0.3),
        (1.35, 18, 0),
        (2.0, 125, 1.15),
        (2.8, 24, 0.12),
        (3.4, 0, 0),
    ),
    "warm": ((0, 0, 0), (0.31, 26, 0.6), (0.75, -24, -0.25), (1.4, 0, 0)),
    "calm": ((0, 0, 0), (0.31, -42, -0.7), (0.79, -10, 0), (1.25, 0, 0)),
    "lively": ((0, 0, 0), (0.21, 64, 0.9), (0.58, -10, 0), (1.1, 21, 0.3), (1.6, 0, 0)),
}


class FrenchContour:
    """Continuous time map across arbitrary signed 16-bit PCM fragments.

    Only the preceding sample and fractional clock survive a call. No lookahead
    and no guessed phoneme durations. The first 50 ms pass through immediately.
    """

    scale = 1 << 20

    def __init__(self, kind, style, hz, speed):
        self.hz, self.speed = hz, speed
        self.knots = np.asarray(_GESTURES[kind if kind in _GESTURES else style]).T
        self.origin = None
        self.count = self.phase = self.previous = 0

    def apply(self, pcm):
        x = np.frombuffer(pcm, dtype="<i2")
        if not len(x):
            return b""
        start = self.count
        self.count += len(x)
        if self.origin is None:
            audible = np.flatnonzero(np.abs(x.astype(np.int32)) >= 104)
            if not audible.size:
                return pcm
            self.origin = max(self.hz // 20, start + int(audible[0]))
        if self.count <= self.origin:
            self.previous = x[-1]
            return pcm
        if start < self.origin:
            split = self.origin - start
            self.previous = x[split - 1]
            x = x[split:]
            start = self.origin
        else:
            split = 0
        seconds, cents, db = self.knots
        t = (np.arange(len(x)) + start - self.origin) / self.hz
        pitch = np.interp(t, seconds, cents)
        tempo = np.clip(np.exp2(pitch / 1200), 0.7 / self.speed, 1.4 / self.speed)
        level = np.exp2(np.interp(t, seconds, db) / 6.0206)
        data = np.empty(len(x) + 1)
        data[0], data[1:] = self.previous, x * level
        self.previous = data[-1]
        # Fixed point keeps samples and timing invariant under TCP fragmentation.
        ticks = np.empty(len(data), dtype=np.int64)
        ticks[0] = self.phase
        ticks[1:] = self.phase + np.cumsum(np.rint(self.scale / tempo).astype(np.int64))
        self.phase = int(ticks[-1] % self.scale)
        y = np.interp(np.arange(self.scale, ticks[-1] + 1, self.scale), ticks, data)
        # Preserve headroom on strongly stressed vowels even with neutral colour.
        hot = np.abs(y) > 29200
        if hot.any():
            y[hot] = np.sign(y[hot]) * (
                29200 + 3000 * np.tanh((np.abs(y[hot]) - 29200) / 3000)
            )
        return bytes(pcm[: 2 * split]) + np.rint(y).astype("<i2").tobytes()


def contour_for(text, style, hz, speed):
    kind = intent(text)
    if style == "neutral" and kind not in {"celebrate", "reassure"}:
        return None
    return FrenchContour(kind, style, hz, speed)
