"""Verify streamed eSpeak PCM for both variants of each public studio language.

Run from the repository root with
python -m scripts.check_espeak_world --output docs/v9/espeak.json
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import wave
from unittest.mock import patch
from collections import Counter
from contextlib import aclosing
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from engine import tts, world
from engine.audio import level, pcm_info


async def measure(voice, text):
    # Validate each WAV envelope and hash only the concatenated sample bytes.
    # Nothing depends on where a stream happened to split between packets.
    pcm = bytearray()
    rate = None
    packets = marks = 0
    switches = Counter()
    async with asyncio.timeout(20), aclosing(tts.synthesize(text, voice)) as stream:
        async for block in stream:
            data, rate = pcm_info(block, rate)
            pcm.extend(data)
            packets += 1
            events = getattr(block, "phonemes", ())
            marks += len(events)
            for event in events:
                marker = re.fullmatch(r"\(([a-z-]+)\)", event["phoneme"])
                if marker:
                    switches[marker[1]] += 1
    if not rate or len(pcm) < rate // 2:
        raise ValueError("Less than 250 ms of PCM")
    rms = level(pcm)
    if rms < 20:
        raise ValueError("Silent or constant signal")
    return {
        "rateHz": rate,
        "samples": len(pcm) // 2,
        "durationMs": round(500 * len(pcm) / rate, 1),
        "rmsAc": round(rms, 1),
        "packets": packets,
        "phonemeEvents": marks,
        **({"languageMarkers": dict(switches)} if switches else {}),
        "pcmSha256": hashlib.sha256(pcm).hexdigest(),
    }


async def check():
    catalog = [v for v in tts.voices() if v["provider"] == "espeak"]
    expected = {
        f"espeak-{lang}-{gender[0]}": (lang, gender)
        for lang in world.LANGS
        for gender in ("female", "male")
    }
    if Counter(v["id"] for v in catalog) != Counter(expected.keys()):
        raise ValueError("Missing, duplicate or unexpected eSpeak selector")
    records = []
    for row in sorted(catalog, key=lambda v: v["id"]):
        voice = row["id"]
        lang, gender = expected[voice]
        result = {"voice": voice, "lang": lang}
        if (row["lang"], row["gender"]) != (lang, gender):
            result["error"] = "Incorrect selector metadata"
        elif not row["available"]:
            result["error"] = "eSpeak unavailable"
        else:
            try:
                result.update(await measure(voice, world.LANGS[lang][2]))
            except (OSError, EOFError, ValueError, RuntimeError, wave.Error) as exc:
                # Keep testing the other selectors without logging local paths.
                result["error"] = type(exc).__name__
        records.append(result)
    valid = [r for r in records if "error" not in r]
    distinct = len({r["pcmSha256"] for r in valid})
    try:
        loader = version("espeakng-loader")
    except PackageNotFoundError:
        loader = None
    return {
        "scope": "engine.tts.synthesize, one stock line per language, neutral, 1x. "
        "PCM validation only. No comprehension, listening, hardware or latency test.",
        "format": "mono PCM signed 16-bit little-endian, excluding WAV headers",
        "espeakngLoader": loader,
        "expected": len(expected),
        "received": len(valid),
        "distinctPcm": distinct,
        "languages": dict(sorted(Counter(r["lang"] for r in valid).items())),
        "passed": distinct == len(expected) and len(world.LANGS) >= 32,
        "records": records,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    os.environ.update(VOICE_WORLD="all", VOICE_KOKORO_URL="")
    # Isolated probe only. No studio process or call can use these overrides.
    blocked = sorted(tts.ESPEAK_DISABLED)
    with patch.object(tts, "ESPEAK_DISABLED", frozenset()):
        report = asyncio.run(check())
    report["excludedFromStudio"] = blocked
    encoded = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")
        print(report["received"], "/", report["expected"], "PCM streams verified")
    else:
        print(encoded)
    if not report["passed"]:
        raise SystemExit(2)
