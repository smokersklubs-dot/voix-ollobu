"""Private paired V7/V8 question renders from the same French Kitten PCM."""

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch

import numpy as np

from engine import prosody, tts
from engine.audio import wav
from engine.inference import Models
from scripts.compare_intonation import listening_page
from scripts.voice_catalogue import measure

QUESTIONS = (
    ("choix", "warm", "Tu veux que je te montre les deux versions ?"),
    ("reprise", "warm", "On reprend ?"),
    ("horaire", "calm", "La réunion est toujours prévue pour demain matin ?"),
    ("confirmation", "lively", "Tu as bien reçu le message ?"),
)


def terminal(raw):
    """Fixed acoustic windows from a common input, independent of the two renders."""
    source = np.frombuffer(raw, "<i2").astype(float)
    window = np.hanning(61)
    low = (
        np.rint(np.convolve(source, window / window.sum(), "same"))
        .astype("<i2")
        .tobytes()
    )
    time, pitch, confidence = prosody.voiced_track(low)
    return time, pitch, confidence


def slopes(reference, first, second):
    """Report only estimates from matched, sufficiently periodic frames."""
    time, _, conf = terminal(reference)
    _, pitch_a, quality_a = terminal(first)
    _, pitch_b, quality_b = terminal(second)
    indices = np.flatnonzero(conf > 0.68)
    if not len(indices) or indices[-1] < 12:
        return None, None
    end = indices[-1]
    result = ([], [])
    # Two groups of five frame centres 70 ms apart. Skip the final frame,
    # whose 40 ms window often runs into a fricative or trailing silence.
    for offset in (12, 5):
        group = np.arange(end - offset, end - offset + 5)
        ok = (
            (conf[group] > 0.65) & (quality_a[group] > 0.60) & (quality_b[group] > 0.60)
        )
        if ok.sum() < 2:
            for rows in result:
                rows.append(None)
            continue
        keep = group[ok]
        for rows, pitch in zip(result, (pitch_a, pitch_b)):
            rows.append(
                {
                    "centersMs": (time[keep] // 24).tolist(),
                    "hz": round(float(np.median(pitch[keep])), 1),
                }
            )
    return result


def render(out, source, voice, slug, style, text):
    line = tts._diction(text, "fr")
    with patch.object(prosody, "_question_tail", return_value=False):
        previous = prosody.render_intonation(source, line, style)
    current = prosody.render_intonation(source, line, style)
    if not len(source) == len(previous) == len(current):
        raise ValueError("Durée des échantillons modifiée")
    clips = []
    sounds = []
    for version, raw in (("v7", previous), ("v8", current)):
        delivery = prosody.ConversationDelivery(line, style, 24000, tapered_air=True)
        sound = delivery.apply(raw) + delivery.tail()
        sounds.append(sound)
        data, metrics = measure([wav(sound, 24000)])
        name = f"{voice}-{slug}-{version}.wav"
        (out / name).write_bytes(data)
        clips.append(
            {
                "file": name,
                "voice": voice,
                "style": style,
                "text": text,
                "slug": slug,
                "version": version,
                "sourceSha256": hashlib.sha256(source).hexdigest(),
                "samplesBeforePause": len(raw) // 2,
                "predictedMarks": len(source.alignment),
                **metrics,
            }
        )
    if len(sounds[0]) != len(sounds[1]):
        raise ValueError("Durée de pause différente entre les deux rendus")
    for clip, contour in zip(clips, slopes(source, *sounds)):
        clip["terminalF0"] = contour
    return clips


def export(out, report):
    (out / "questions.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    listening_page(out, report, questions=True)


async def compare(out):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = []
    with patch.dict(os.environ, VOICE_KITTEN_FR="pico"):
        model = Models()
        try:
            for voice in ("fm_theo", "ff_amelie"):
                for slug, style, text in QUESTIONS:
                    line = tts._diction(text, "fr")
                    speed = prosody.contextual_rate(line, tts.STYLES[style][0], style)
                    source = await model.run("tts", model.speak, line, voice, speed)
                    report.extend(render(out, source, voice, slug, style, text))
        finally:
            for pool in model.pools.values():
                pool.shutdown(wait=True)
    export(out, report)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    asyncio.run(compare(cli.parse_args().out))
