"""Generate paired Siwis examples using fixed non-private French prompts."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import numpy as np

from engine.audio import pcm_info, wav
from engine.tts import STYLES, _diction, _kokoro, _packets, synthesize

PHRASES = [
    "Pour le rendez-vous à 14h05, ça te va ?",
    "Ça fait 12,50 €. Je te montre le détail ?",
    "D’accord, on prend le temps. Tu veux commencer par quoi ?",
]


async def baseline(text):
    # All three fixtures had verbatim passthrough before the diction update.
    async with _kokoro(text, "ff_siwis", 1.0) as (stream, hz):
        async for block in _packets(stream, hz):
            yield block


async def run(out):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = []
    for i, text in enumerate(PHRASES):
        labels = ["raw", "neutral"] if i != 2 else list(STYLES)
        for label in labels:
            parts = (
                baseline(text)
                if label == "raw"
                else synthesize(text, "ff_siwis", style=label)
            )
            pcm = b"".join([pcm_info(w, 24000)[0] async for w in parts])
            x = np.frombuffer(pcm, dtype="<i2").astype(np.int32)
            voiced = np.flatnonzero(np.abs(x) >= 104)
            if not voiced.size:
                raise RuntimeError("Synthèse muette")
            data = wav(pcm, 24000)
            name = f"{i + 1}-{label}.wav"
            (out / name).write_bytes(data)
            report.append(
                dict(
                    file=name,
                    voice="ff_siwis",
                    text=text,
                    spoken=text if label == "raw" else _diction(text, "fr"),
                    durationMs=round(len(x) / 24, 1),
                    trailingQuietMs=round((len(x) - 1 - int(voiced[-1])) / 24, 1),
                    peakDbfs=round(float(20 * np.log10(np.max(np.abs(x)) / 32768)), 2),
                    samplesAtLimit=int(np.count_nonzero((x == 32767) | (x == -32768))),
                    sha256=hashlib.sha256(data).hexdigest(),
                )
            )
    (out / "manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    asyncio.run(run(parser.parse_args().out))
