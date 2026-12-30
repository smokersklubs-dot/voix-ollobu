"""Static trims for the pinned French KittenTTS 2 packs, on mono s16le PCM."""

import os

import numpy as np

# Three neutral calibration lines per speaker. Median of the 15 integrated
# loudness medians (-23.6 LUFS), minus that speaker's median, limited to ±6 dB.
# Recheck with scripts.calibrate_kitten_levels before changing weights.
TRIM_DB = {
    "ff_amelie": 2.5,
    "ff_lea": -0.1,
    "fm_theo": 1.2,
    "fm_baptiste": -5.8,
    "ff_juliette": 0.0,
    "fm_gabriel": -5.9,
    "fm_nicolas": -0.5,
    "ff_camille": 3.7,
    "ff_chloe": 4.7,
    "ff_manon": 1.2,
    "fm_louis": 1.2,
    "fm_antoine": -3.5,
    "fm_julien": -5.5,
    "fm_mathis": -2.8,
    "fm_etienne": 4.6,
}

# Soft knee at -2 dBFS, asymptote at -1 dBFS. These are sample peaks,
# not a guarantee on true peaks reconstructed by playback hardware.
_KNEE = 26028.0
_SPAN = 29204.0 - _KNEE


def voice_gain(voice: str) -> float | None:
    """Resolve once per utterance. Other suppliers and the bypass stay untouched."""
    if voice not in TRIM_DB or os.getenv("VOICE_KITTEN_LEVELS", "1") != "1":
        return None
    return 10 ** (TRIM_DB[voice] / 20)


def balance(pcm: bytes, gain: float | None) -> bytes:
    """Same transfer function at every sample, independent of packet boundaries."""
    if gain is None:
        return pcm
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    x *= gain
    hot = np.abs(x) > _KNEE
    if hot.any():
        peaks = x[hot]
        x[hot] = np.sign(peaks) * (
            _KNEE + _SPAN * np.tanh((np.abs(peaks) - _KNEE) / _SPAN)
        )
    return np.rint(x).astype("<i2").tobytes()
