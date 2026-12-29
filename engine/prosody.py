"""French diction and streaming controls for conversational neural voices."""

import os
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


# Restrict the experiment to the two selected Kitten profiles. Check before
# diction (digits) and after it (currency words). Never rewrite spoken text.
_CAUTION = re.compile(
    r"\d|[€$£¥%]|\b(?:prix|tarifs?|montants?|euros?|centimes?|dollars?|yuans?|"
    r"paiements?|virements?|factures?|devis|erreurs?|échecs?|échou\w*|refus\w*|"
    r"annul\w*|impossible|problèmes?|retards?|indisponible|perdu\w*|"
    r"malheureusement|mauvaise nouvelle|pannes?|introuvable|invalide|"
    r"accidents?|urgences?|danger|décès|deuil|hospitalisé\w*|blessé\w*|"
    r"condoléances|remboursements?|fraude|prélevé\w*|prélèvements?|"
    r"pas (?:du tout |vraiment )?(?:bravo|bien joué|terrible|formidable)|"
    r"pas (?:\w+ ){0,3}(?:bonne|super|réussi|excellente|gagné|génial))\b",
    re.IGNORECASE,
)
_COMFORT = re.compile(
    r"\b(?:prenez votre temps|ne (?:t'inquiète|vous inquiétez) pas|"
    r"à (?:ton|votre) rythme|on va y aller doucement|je suis là)\b"
)
_SUCCESS = re.compile(
    r"\b(?:bonne nouvelle|c'est (?:gagné|réussi)|tu as réussi|vous avez réussi)\b"
)


def emotion_enabled(voice):
    return voice in ("ff_amelie", "fm_theo") and os.getenv("VOICE_V21_EMOTION") == "1"


def _emotion_kind(text):
    kind = intent(text)
    line = text.casefold().replace("’", "'")
    if kind == "statement" and _COMFORT.search(line):
        return "reassure"
    if kind == "statement" and _SUCCESS.search(line):
        return "celebrate"
    return kind


def delivery_style(text, style, voice):
    if style == "neutral" or not emotion_enabled(voice):
        return style
    if _CAUTION.search(text):
        return "neutral"
    if style == "lively" and _emotion_kind(text) == "reassure":
        return "warm"
    return style


# Only respond to explicit cues in this turn. Never score a caller, infer
# affect from their audio or attach a label to their history.
_SLOW_DOWN = re.compile(
    r"\b(?:je (?:suis|me sens) (?:très |un peu |vraiment )?"
    r"(?:stressé[e]?|angoissé[e]?|triste|inqui(?:et|ète)|débordé[e]?|en colère)|"
    r"j'ai peur|je panique|je n'en peux plus|ça (?:me stresse|m'inquiète)|"
    r"(?:parle|explique)[rz]?(?:-moi)? (?:plus )?(?:doucement|calmement|lentement))\b"
)
_PATIENCE = re.compile(
    r"\b(?:je (?:ne )?comprends (?:toujours )?(?:pas|plus|rien)|"
    r"je (?:ne )?sais (?:toujours )?pas (?:comment|par où)|"
    r"je n'y arrive pas|ça (?:ne )?marche (?:toujours )?pas|"
    r"j'ai du mal|aide[z]?-moi (?:pas à pas|à comprendre))\b"
)


def call_style(question, reply, style, voice):
    """Select a temporary delivery style, never a new persona or preference."""
    if style == "neutral" or not emotion_enabled(voice):
        return style
    line = " ".join(question.casefold().replace("’", "'").split())
    style = delivery_style(reply, style, voice)
    if style == "neutral" or _CAUTION.search(line):
        return "neutral"
    if _SLOW_DOWN.search(line):
        return "calm"
    if _PATIENCE.search(line):
        if _emotion_kind(reply) == "celebrate":
            return "calm"
        if style == "lively":
            return "warm"
    return style


def _delivery_kind(text, style, voice):
    kind = intent(text)
    # A calm request must also suppress the automatic bright filter and
    # acceleration on a congratulation, including on an unaligned fallback.
    if kind == "celebrate" and style == "calm" and emotion_enabled(voice):
        return "statement"
    return kind


def contextual_rate(text, speed, style, *, voice=None):
    kind = _delivery_kind(text, style, voice)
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

    def __init__(
        self, text, style, hz, *, breathe=False, tapered_air=False, voice=None
    ):
        super().__init__(
            text.translate(str.maketrans("。？！：；，、", ".?!:;,,")), style, hz
        )
        self.tapered_air = tapered_air
        self.kind = _delivery_kind(text, style, voice)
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


def contour_for(text, style, hz, speed, *, voice=None):
    kind = _delivery_kind(text, style, voice)
    if style == "neutral" and kind not in {"celebrate", "reassure"}:
        return None
    return FrenchContour(kind, style, hz, speed)


def voiced_track(pcm):
    """Estimate F0 and local periodicity every 10 ms in a 24 kHz mono clause.

    A 40 ms frame spans at least three periods for F0 at 75 Hz. Search normalized
    autocorrelation peaks after averaging triples of samples. Never return an
    alignment from this analysis: these are acoustic cues for synthesis only.
    """
    raw = np.frombuffer(pcm, dtype="<i2")
    if len(raw) < 960:
        return np.empty((3, 0))
    x = raw[: len(raw) // 3 * 3].reshape(-1, 3).mean(axis=1)
    frames = np.lib.stride_tricks.sliding_window_view(x, 320)[::80]
    frames = frames - frames.mean(axis=1, keepdims=True)
    spec = np.fft.rfft(frames, n=512)
    cross = np.fft.irfft(spec.real**2 + spec.imag**2, n=512)[:, :110]
    power = np.cumsum(frames * frames, axis=1)
    total = power[:, -1:]
    # Two equal-length overlapping segments at each lag. No circular wrap.
    lags = np.arange(17, 110)
    norm = np.sqrt(np.maximum(1, power[:, 319 - lags] * (total - power[:, lags - 1])))
    similarity = cross[:, lags] / norm
    center = similarity[:, 1:-1]
    peaks = (center > similarity[:, :-2]) & (center >= similarity[:, 2:])
    scores = np.where(peaks, center, 0)
    # Choose the earliest high match to reduce subharmonic errors.
    idx = np.argmax(scores >= 0.93 * scores.max(axis=1, keepdims=True), axis=1) + 1
    k = np.arange(len(idx))
    low, mid, high = (similarity[k, idx + i] for i in (-1, 0, 1))
    fraction = np.clip(
        (high - low) / np.maximum(0.00001, 2 * (2 * mid - low - high)), -0.5, 0.5
    )
    freq = 8000 / (lags[idx] + fraction)
    quality = np.where(
        (total[:, 0] > 320 * 135**2) & (scores[k, idx - 1] > 0.58), mid, 0
    )
    # Suppress harmonics outside this clause's register. Keep uncertain
    # regions dry, rather than shifting a fricative at a spurious octave.
    valid = quality >= 0.68
    if np.any(valid):
        typical = np.median(freq[valid])
        quality[np.abs(np.log2(freq / typical)) > 0.78] = 0
    return 480 + 240 * k, freq, quality


# Fraction of the measured voiced span, pitch motion in cents, gain in dB.
# These profiles adjust only the periodic sounds. Their duration never changes.
_EXPRESSION = {
    "celebrate": (
        (0, 0, 0),
        (0.1, 200, 2.25),
        (0.24, 98, 0.9),
        (0.4, 22, 0),
        (0.63, 164, 1.25),
        (0.83, 88, 1.4),
        (1, -35, -0.3),
    ),
    "reassure": (
        (0, 0, 0),
        (0.10, -80, -0.5),
        (0.24, -26, 0.25),
        (0.44, -56, -0.1),
        (0.69, 0, 0.4),
        (0.85, -48, -0.4),
        (1, -125, -1.7),
    ),
    "question": (
        (0, 0, 0),
        (0.16, 52, 0.5),
        (0.46, -16, -0.1),
        (0.72, -38, -0.3),
        (0.85, 25, 0.35),
        (0.965, 252, 1.8),
        (1, 216, 1.1),
    ),
    "warm": (
        (0, 0, 0),
        (0.20, 38, 0.55),
        (0.39, -45, -0.3),
        (0.65, 25, 0.75),
        (1, -80, -0.8),
    ),
    "calm": ((0, 0, 0), (0.20, -42, -0.8), (0.61, -12, 0), (1, -94, -1.4)),
    "lively": (
        (0, 0, 0),
        (0.18, 108, 1.0),
        (0.42, -20, -0.25),
        (0.69, 82, 0.6),
        (1, -33, -0.55),
    ),
}


def _question_tail(source, freq, quality, pitch, level) -> bool:
    """Anchor a rise to the last periodic sound, even after long frication."""
    # Search only around the final reliable pitch. Recheck a weakly voiced
    # low register on a filtered copy. The synthesis retains the source timbre.
    anchors = np.flatnonzero(quality >= 0.68)
    last = anchors[-1]
    begin = max(0, last - 36)
    stop = min(last + 8, len(freq))
    register = np.median(freq[anchors])
    if register >= 150:
        return False
    window = np.hanning(61)
    excerpt = source[begin * 240 : stop * 240 + 720]
    low = (
        np.rint(np.convolve(excerpt, window / window.sum(), "same"))
        .astype("<i2")
        .tobytes()
    )
    _, smooth, confidence = voiced_track(low)
    # Reject octave jumps and isolated hum. Allow at most two frames
    # on either side of periodic samples detected in the source.
    band = slice(begin, stop)
    same = (quality[band] > 0) & (np.abs(np.log2(smooth / freq[band])) < 0.10)
    guarded = np.convolve(same.astype(float), [1, 1, 1, 1, 1], "same") >= 2
    in_register = np.abs(np.log2(smooth / register)) <= 0.78
    ok = guarded & in_register & (confidence > 0.70) & (confidence > quality[band])
    chosen = begin + np.flatnonzero(ok)

    voiced = np.union1d(anchors, chosen)
    # Limit the movement to the last uninterrupted vowel and the last
    # 240 ms. Keep very short or uncertain endings on the ordinary contour.
    gaps = np.flatnonzero(np.diff(voiced) > 2)
    span = voiced[gaps[-1] + 1 :] if gaps.size else voiced
    span = span[span >= span[-1] - 23]
    if len(span) < 6:
        return False
    start, end = span[0], span[-1]
    chosen = chosen[chosen >= start]
    quality[chosen] = confidence[chosen - begin]
    freq[chosen] = smooth[chosen - begin]
    onset = np.median(freq[span[:3]])
    release = np.median(freq[span[-3:]])
    motion = 1200 * np.log2(release / onset)
    # Avoid a second full accent when the model already raises the pitch.
    drop = np.clip(-motion, 0, 320)
    goal = np.clip(270 - 1.10 * motion, 55, 540)
    # Smoothstep bends the last voiced span without a discontinuity at
    # either endpoint. Limit the correction to 4.5 semitones.
    count = end - start + 1
    t = np.linspace(0, 1, count)
    t = t * t * (3 - 2 * t)
    base = 30 if motion < -75 else 80
    if start and quality[start - 1] > 0.58:
        base = pitch[start]
    pitch[start : end + 1] = base + t * (goal - base)
    pitch[end + 1 :] = goal
    gain = level[start] if start and quality[start - 1] > 0.58 else 0.5
    level[start : end + 1] = gain + t * (2.05 + drop / 178 - gain)
    level[end + 1 :] = level[end]
    return True


# Extra motion at a measured voiced crest, in cents and decibels. Keep the
# interrogative release exclusively under the existing question contour.
_ACCENT = {
    "celebrate": (85, 0.85),
    "reassure": (-54, -0.75),
    "lively": (65, 0.60),
    "warm": (39, 0.45),
    "calm": (-32, -0.40),
    "question": (36, 0.40),
}


def _voice_accents(source, freq, reliable, pitch, level, profile):
    """Shape up to two reliable voiced peaks. These are not word timings."""
    # One 10 ms energy frame at each pitch centre, smoothed over 70 ms.
    frames = source[: (len(freq) + 3) * 240].reshape(-1, 240)
    power = np.einsum("ij,ij->i", frames, frames)
    energy = np.convolve(power, [1, 2, 3, 4, 3, 2, 1], "same")
    energy = (energy[1:-2] + energy[2:-1]) / 32
    valid = np.zeros(len(freq), dtype=bool)
    valid[reliable] = True
    # Require periodic neighbours and reject quiet or isolated frames.
    eligible = np.convolve(valid.astype(int), np.ones(5), "same") >= 4
    eligible &= valid & (energy >= 0.10 * energy[reliable].max())
    if profile == "question":
        eligible[max(0, reliable[-1] - 42) :] = False
    if not eligible.any():
        return
    register = np.median(freq[reliable])
    cents, db = _ACCENT[profile]
    weights = np.hanning(33)
    for strength in (1.0, 0.65):
        if not eligible.any():
            break
        peak = int(np.argmax(energy * eligible))
        # Back off if the source already moves strongly in this direction.
        motion = np.sign(cents) * 1200 * np.log2(freq[peak] / register)
        amount = strength * np.clip(1.0 - motion / 300, 0.0, 1.0)
        left, right = max(0, peak - 16), min(len(freq), peak + 17)
        shape = amount * weights[left - peak + 16 : right - peak + 16]
        pitch[left:right] += cents * shape
        level[left:right] += db * shape
        eligible[max(0, peak - 35) : peak + 36] = False


def render_intonation(pcm, text, style, *, voice=None):
    """Pitch-synchronous sampling at the worker, without changing PCM length.

    Blend two neighbouring cycles at the same local phase. Near a phase wrap
    the displaced cycle has zero weight. For low periodicity keep the source.
    Only a complete neural clause enters here, before segmentation into packets.
    """
    style = delivery_style(text, style, voice)
    if style == "neutral" or len(pcm) > 24_000 * 2 * 12 or len(pcm) < 9600:
        return pcm
    centers, freq, quality = voiced_track(pcm)
    reliable = np.flatnonzero(quality >= 0.68)
    if len(reliable) < 8:
        return pcm
    source = np.frombuffer(pcm, dtype="<i2").astype(np.float64)
    first, last = centers[reliable[[0, -1]]]
    expressive = emotion_enabled(voice)
    kind = _emotion_kind(text) if expressive else intent(text)
    profile = kind if kind in _EXPRESSION else style
    if expressive and style == "calm" and profile == "celebrate":
        profile = "calm"
    shape = np.asarray(_EXPRESSION[profile]).T
    pos, cents, db = shape
    points = first + pos * (last - first)
    pitch = np.interp(centers, points, cents)
    level = np.interp(centers, points, db)
    if expressive:
        _voice_accents(source, freq, reliable, pitch, level, profile)
    adjusted = kind == "question" and _question_tail(
        source, freq, quality, pitch, level
    )
    if adjusted:
        reliable = np.flatnonzero(quality >= 0.68)
    ratio = np.exp2(pitch / 1200)
    certainty = np.clip((quality - 0.58) / 0.11, 0, 1)
    # Spread transitions across 20 ms, suppress unstable octave changes.
    f0 = np.interp(centers, centers[reliable], freq[reliable])
    jumps = np.abs(np.diff(np.log2(f0)))
    certainty[1:] *= np.clip(2 - jumps * 6, 0, 1)
    certainty[:-1] *= np.clip(2 - jumps * 6, 0, 1)
    certainty = np.convolve(certainty, [0.16, 0.68, 0.16], mode="same")
    certainty = np.clip((certainty - 0.08) / 0.7, 0, 1)
    certainty[:2] = certainty[-2:] = 0
    frames = np.arange(len(source))
    weight = np.interp(frames, centers, certainty)
    # A periodic 40 ms frame can straddle a digital pause. Keep every
    # sample of such a pause silent, fading to the original over 5 ms.
    edges = np.flatnonzero(np.diff(np.r_[False, source == 0, False])).reshape(-1, 2)
    for start, end in edges[edges[:, 1] - edges[:, 0] >= 960]:
        if not adjusted and (start == 0 or end == len(source)):
            continue
        left, right = max(0, start - 120), min(end + 120, len(source))
        weight[left:start] *= np.linspace(1, 0, start - left)
        weight[start:end] = 0
        weight[end:right] *= np.linspace(0, 1, right - end)
    local_hz = np.interp(frames, centers, f0)
    phase = np.cumsum(local_hz / 24000)
    # Reset phase at the onset of each isolated voiced span. This avoids
    # smearing the attack with an unrelated phase from a distant vowel.
    phase_change = np.cumsum(
        np.interp(frames, centers, (ratio - 1) * f0 / 24000) * weight
    )
    initial = np.maximum.accumulate(np.where(weight == 0, frames, 0))
    delta = (phase_change - phase_change[initial]) % 1
    next_cycle = np.interp(phase + delta, phase, source)
    prev_cycle = np.interp(phase + delta - 1, phase, source)
    blend = 0.5 - 0.5 * np.cos(np.pi * delta)
    converted = next_cycle + blend * (prev_cycle - next_cycle)
    gain = np.exp2(np.interp(frames, centers, level) / 6.0206)
    y = source + weight * (gain * converted - source)
    hot = (np.abs(y) > 29200) & (weight > 0)
    if hot.any():
        y[hot] = np.sign(y[hot]) * (
            29200 + 3000 * np.tanh((np.abs(y[hot]) - 29200) / 3000)
        )
    return np.rint(y).astype("<i2").tobytes()
