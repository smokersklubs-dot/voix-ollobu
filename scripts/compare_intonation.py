"""Private, paired V6/V7 renders through the actual local worker and SDK wire format."""

import argparse
import asyncio
import base64
import hashlib
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import numpy as np
from aiohttp.test_utils import TestServer

from engine import prosody, tts
from engine.audio import pcm_info
from engine.inference import Models, create
from scripts.compare_emotions import CASES, inner_quiet
from scripts.voice_catalogue import measure


def window_pitch(wav):
    """Descriptive pitch estimates. Re-evaluated independently on each final WAV."""
    raw, _ = pcm_info(wav, 24000)
    _, freq, quality = prosody.voiced_track(raw)
    clear = freq[quality >= 0.68]
    if len(clear) < 24:
        return None
    return {
        "first12Hz": round(float(np.median(clear[:12])), 1),
        "last12Hz": round(float(np.median(clear[-12:])), 1),
        "voicedFrames": len(clear),
    }


def listening_page(out, report, *, questions=False):
    """Bundle only the synthetic fixtures produced by this run, offline."""
    clips = []
    for row in report:
        raw = (out / row["file"]).read_bytes()
        pcm, _ = pcm_info(raw, 24000)
        x = np.abs(np.frombuffer(pcm, dtype="<i2").astype(float))
        peak = max(1, x.max())
        peaks = [
            round(float(part.max() / peak) ** 0.65, 3)
            for part in np.array_split(x, 105)
        ]
        clips.append({**row, "peaks": peaks, "wav": base64.b64encode(raw).decode()})
    page = Path(__file__).with_name("listening.html.in").read_text(encoding="utf-8")
    payload = json.dumps(clips, ensure_ascii=False).replace("<", r"\u003c")
    name = "Ollobu-Ecoute-V8.html" if questions else "Ollobu-Ecoute-PR4.html"
    page = page.replace("/*QUESTIONS*/false", "true" if questions else "false")
    (out / name).write_text(page.replace("/*SAMPLES*/", payload), encoding="utf-8")


async def compare(out):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = []
    synth = Models.speak
    worker = tts._kokoro

    @asynccontextmanager
    async def legacy(phrase, selected, speed, *, style=None):
        # Without the optional protocol the worker returns the same plain
        # PCM as in V6, processed here by the historical streaming contour.
        async with worker(phrase, selected, speed) as response:
            yield response

    source = {}
    counts = {}

    def paired(self, text, voice, speed):
        key = (text, voice, speed)
        if key not in source:
            source[key] = synth(self, text, voice, speed)
        counts[key] = counts.get(key, 0) + 1
        return source[key]

    raw_segments = []
    dsp = prosody.render_intonation

    def trace(pcm, phrase, style):
        result = dsp(pcm, phrase, style)
        if len(result) != len(pcm):
            raise RuntimeError("Durée modifiée pendant le traitement de hauteur")
        raw_segments.append(
            {
                "sha256": hashlib.sha256(pcm).hexdigest(),
                "beforeSamples": len(pcm) // 2,
                "afterSamples": len(result) // 2,
            }
        )
        return result

    with (
        patch.dict(
            os.environ,
            MODEL_WARMUP="0",
            VOICE_KITTEN_FR="pico",
            VOICE_QWEN="0",
            VOICE_BREATH="1",
            VOICE_KOKORO_LANGS="fr",
            VOICE_KOKORO_IDS="",
            VOICE_DIRECT_DIR="",
        ),
        patch.object(Models, "speak", paired),
        patch.object(prosody, "render_intonation", trace),
        patch.object(prosody, "_question_tail", return_value=False),
    ):
        async with TestServer(create()) as server:
            os.environ["VOICE_KOKORO_URL"] = str(server.make_url("/")).rstrip("/")
            for voice in ("ff_amelie", "fm_theo"):
                for slug, style, text in CASES:
                    source.clear()
                    counts.clear()
                    raw_segments.clear()
                    with patch.object(tts, "_kokoro", legacy):
                        before = [
                            w async for w in tts.synthesize(text, voice, style=style)
                        ]
                    after = [w async for w in tts.synthesize(text, voice, style=style)]
                    paired_hashes = [
                        hashlib.sha256(pcm).hexdigest() for pcm in source.values()
                    ]
                    if (
                        not raw_segments
                        or set(counts.values()) != {2}
                        or paired_hashes != [s["sha256"] for s in raw_segments]
                    ):
                        raise RuntimeError("Comparaison sans appariement neuronal")
                    for version, frames in (("v6", before), ("v7", after)):
                        data, metrics = measure(frames)
                        name = f"{voice}-{slug}-{version}.wav"
                        (out / name).write_bytes(data)
                        report.append(
                            {
                                "file": name,
                                "voice": voice,
                                "style": style,
                                "text": text,
                                "slug": slug,
                                "version": version,
                                "sourceSha256": paired_hashes,
                                "pitchProcessing": list(raw_segments)
                                if version == "v7"
                                else None,
                                "pitchEstimate": window_pitch(data),
                                "predictedMarks": sum(
                                    len(getattr(w, "phonemes", ())) for w in frames
                                ),
                                "longestInnerQuietMs": inner_quiet(data),
                                **metrics,
                            }
                        )
                        print(
                            name, metrics["durationMs"], metrics["peakDbfs"], flush=True
                        )
    (out / "intonation.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    listening_page(out, report)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    asyncio.run(compare(cli.parse_args().out))
