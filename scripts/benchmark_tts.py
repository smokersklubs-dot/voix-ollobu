"""Measure synthesis to WAV, never playback. Run from the repository root with -m."""

import argparse
import asyncio
import json
import math
from array import array
from pathlib import Path
from statistics import median
from time import perf_counter

from engine.audio import pcm_info, wav
from engine.tts import STYLES, synthesize, voices

# Deliberately fixed, synthetic fixtures. Do not feed real conversations here.
TEXT = {
    "en": "Good morning! What would you like to work on today?",
    "fr": "Bonjour, sur quoi voulez-vous travailler aujourd’hui ?",
    "zh": "你好，今天你想做什么？",
}


async def trial(profile, style):
    pieces = []
    first = None
    t0 = perf_counter()
    async for payload in synthesize(TEXT[profile["lang"]], profile["id"], style=style):
        if first is None:
            first = perf_counter()
        pieces.append(payload)
    elapsed = perf_counter() - t0
    if first is None:
        raise RuntimeError("Synthèse vide")
    rate = pcm_info(pieces[0])[1]
    audio = b"".join(pcm_info(p, rate)[0] for p in pieces)
    samples = array("h", audio)
    duration = len(samples) / rate
    peak = max(abs(x) for x in samples)
    if not peak:
        raise RuntimeError("Synthèse silencieuse")
    return {
        "firstWavMs": round((first - t0) * 1000, 1),
        "totalMs": round(elapsed * 1000, 1),
        "durationMs": round(duration * 1000, 1),
        "rtf": round(elapsed / duration, 4),
        "rateHz": rate,
        "peakDbfs": round(20 * math.log10(peak / 32768), 2),
        "samplesAtLimit": sum(x in (-32768, 32767) for x in samples),
        "phonemeOnsets": sum(len(getattr(p, "phonemes", ())) for p in pieces),
        "chunks": len(pieces),
    }, wav(audio, rate)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--voices", nargs="+", help="Voice IDs, defaults to local eSpeak and Flite"
    )
    parser.add_argument("--style", choices=STYLES, default="neutral")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--out", type=Path, help="New folder for previews and results")
    args = parser.parse_args()
    if not 1 <= args.runs <= 30:
        parser.error("--runs must be between 1 and 30")
    installed = {v["id"]: v for v in voices() if v["available"]}
    ids = list(
        dict.fromkeys(
            args.voices
            or [k for k, v in installed.items() if v["provider"] != "kokoro"]
        )
    )
    if not ids or any(k not in installed for k in ids):
        parser.error("Choose available voice(s) from " + ", ".join(installed))
    if args.out:
        args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = {"scope": "synthesis_only_no_playback", "style": args.style, "voices": {}}
    for key in ids:
        records = []
        for i in range(args.runs):
            row, sound = await trial(installed[key], args.style)
            records.append(row)
            if args.out and i == 0:
                (args.out / (key + ".wav")).write_bytes(sound)
        report["voices"][key] = {
            "text": TEXT[installed[key]["lang"]],
            "medianFirstWavMs": median(r["firstWavMs"] for r in records),
            "medianRtf": median(r["rtf"] for r in records),
            "trials": records,
        }
    raw = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        (args.out / "metrics.json").write_text(raw + "\n", encoding="utf-8")
    print(raw)


if __name__ == "__main__":
    asyncio.run(main())
