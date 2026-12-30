"""Generate four private listening samples offline from installed studio models."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np

from engine.audio import pcm_info, wav
from engine.catalogue import profile
from engine.inference import BASE, Models
from engine.kitten import KITTEN_FR
from engine.levels import balance, voice_gain
from scripts.models import FILES, verify

PHRASES = {
    "fr": "Bonjour, on essaie une nouvelle voix ensemble ?",
    "en": "Hello, shall we try a new voice together?",
    "zh": "你好，我们一起试试新的声音，好吗？",
}
VOICES = ("ff_amelie", "fm_theo", "af_heart", "zf_xiaobei")


def render(models, voice):
    row = KITTEN_FR[voice] if voice in KITTEN_FR else profile(voice)
    text = PHRASES[row["lang"]]
    raw = models.speak(text, voice, 1.0)
    audio = wav(balance(raw, voice_gain(voice)), 24000)
    pcm, rate = pcm_info(audio, 24000)
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float64) / 32768
    rms = math.sqrt(float(np.mean(samples**2)))
    peak = float(np.max(np.abs(samples)))
    if not (rate <= samples.size <= 10 * rate and 0.003 < rms < peak < 0.999):
        raise ValueError(f"Son hors limites pour {voice}")
    return audio, {
        "voiceId": voice,
        "name": row["name"].split(" · ")[0],
        "lang": row["lang"],
        "provider": row.get("provider", "kokoro"),
        "text": text,
        "file": f"{voice}.wav",
        "durationMs": round(1000 * samples.size / rate),
        "sampleRate": rate,
        "rmsDbfs": round(20 * math.log10(rms), 2),
        "peakDbfs": round(20 * math.log10(peak), 2),
        "modelLicense": row["license"],
        "sha256": hashlib.sha256(audio).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Nouveau dossier privé hors Git")
    out = parser.parse_args().directory.resolve()
    if out.is_relative_to(Path(__file__).resolve().parents[1]):
        raise SystemExit("Exporter les extraits privés en dehors du dépôt.")
    # Kitten verifies its three Pico resources in the existing model loader.
    for name in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin"):
        verify(BASE / name, *FILES[name][1:])
    os.environ.update(VOICE_KITTEN_FR="pico", VOICE_KITTEN_LEVELS="1")
    models = Models()
    try:
        clips = [render(models, voice) for voice in VOICES]
    finally:
        for pool in models.pools.values():
            pool.shutdown(wait=True)
    if len({row["sha256"] for _, row in clips}) != len(VOICES):
        raise ValueError("Extraits identiques")
    index = {row["voiceId"]: row for _, row in clips}
    out.mkdir(mode=0o700)
    for audio, row in clips:
        (out / row["file"]).write_bytes(audio)
    (out / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
