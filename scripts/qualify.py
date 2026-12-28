"""Reproducible, offline, fixed synthetic corpus. No user audio or credential needed."""

import asyncio
import json
import os
from pathlib import Path
import re
import statistics
import time
import unicodedata
import subprocess
from engine.audio import pcm_info
from engine.inference import Models
from engine.tts import synthesize

FIXTURES = [
    ("fr", "ff_siwis", "Bonjour, comment allez-vous aujourd’hui ?"),
    ("fr", "ff_siwis", "Quelle est la capitale de la France ?"),
    ("fr", "espeak-fr-m", "Je voudrais un café avec du lait."),
    ("en", "af_heart", "Hello, how are you today?"),
    ("en", "am_michael", "What is the capital of France?"),
    ("en", "flite-slt", "I would like a cup of coffee."),
    ("zh", "espeak-zh-f", "你好，你今天过得怎么样？"),
    ("zh", "espeak-zh-m", "法国的首都在哪里？"),
    ("zh", "espeak-zh-f", "我想喝一杯咖啡。"),
]


def units(s, lang):
    text = re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", s).casefold())
    return list(text.replace(" ", "")) if lang == "zh" else text.split()


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        nextrow = [i]
        for j, y in enumerate(b, 1):
            nextrow.append(min(row[j] + 1, nextrow[-1] + 1, row[j - 1] + (x != y)))
        row = nextrow
    return row[-1]


async def fixture(models, lang, voice, text):
    if "_" in voice or voice in ("fr-nacre", "mix-amber"):
        pcm = await models.run("tts", models.speak, text, voice, 1.0)
        rate = 24000
    else:
        raw = [pcm_info(w) async for w in synthesize(text, voice)]
        pcm = b"".join(p for p, r in raw)
        rate = raw[0][1]
    converted = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "s16le",
            "-ar",
            str(rate),
            "-i",
            "pipe:0",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=pcm,
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout
    return bytes(6400) + converted + bytes(16000)


async def main():
    report = {}
    m = Models()
    cases = [(args, await fixture(m, *args)) for args in FIXTURES]
    sweep = os.getenv("VOICE_SWEEP") == "1"
    experiments = (
        [("base", x) for x in (512, 256, 320, 384, 448)]
        if sweep
        else [("base", 0), ("base", 512), ("tiny", 0), ("tiny", 512)]
    )
    for name, ctx in experiments:
        m.asr = None
        os.environ["WHISPER_FILE"] = f"ggml-{name}.bin"
        os.environ["WHISPER_AUDIO_CTX"] = str(ctx)
        await m.run("stt", m.decode, cases[0][1], "fr")
        stats = []
        for (lang, voice, text), pcm in cases:
            start = time.monotonic()
            result = await m.run("stt", m.decode, pcm, lang)
            t = round((time.monotonic() - start) * 1000, 1)
            ref, got = units(text, lang), units(result, lang)
            stats.append(
                dict(
                    lang=lang,
                    voice=voice,
                    expected=text,
                    observed=result,
                    errors=distance(ref, got),
                    units=len(ref),
                    ms=t,
                    rtf=round(32 * t / len(pcm), 3),
                )
            )
        summary = {}
        for lang in ["fr", "en", "zh"]:
            items = [r for r in stats if r["lang"] == lang]
            summary[lang] = round(
                sum(x["errors"] for x in items) / sum(x["units"] for x in items), 4
            )
        summary["medianMs"] = statistics.median(r["ms"] for r in stats)
        summary["medianRTF"] = statistics.median(r["rtf"] for r in stats)
        report[f"{name}-{ctx}"] = dict(summary=summary, details=stats)
        print(name, ctx, summary, flush=True)
        Path("docs/v3/context.json" if sweep else "docs/asr.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        )


if __name__ == "__main__":
    asyncio.run(main())
