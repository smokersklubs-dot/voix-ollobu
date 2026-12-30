"""One fixed French line per installed voice. Local HTTP process, no API key."""

import argparse
import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
from aiohttp.test_utils import TestServer

from engine.audio import pcm_info, wav
from engine.inference import BASE, THREADS, create
from engine.kitten import REV, installed
from engine.tts import synthesize

PHRASE = "La commande Dupont est prête."


def pitch(x):
    """Descriptive F0 proxy from autocorrelation, not a gender classifier."""
    estimates = []
    for i in range(0, len(x) - 1200, 480):
        window = x[i : i + 1200]
        if np.mean(window**2) < 0.00025:
            continue
        ac = np.correlate(window, window, mode="full")[1199:]
        peaks = np.flatnonzero((ac[1:-1] >= ac[:-2]) & (ac[1:-1] > ac[2:])) + 1
        plausible = peaks[(peaks >= 72) & (peaks <= 340)]
        if len(plausible):
            best = plausible[np.argmax(ac[plausible])]
            if ac[best] > 0.4 * ac[0]:
                estimates.append(24000 / best)
    return round(float(np.median(estimates))) if estimates else None


async def run(folder):
    folder.mkdir(parents=True, exist_ok=False)
    profiles = installed(BASE)
    if not profiles:
        raise RuntimeError("Installer puis activer le pack français")
    os.environ.update(MODEL_WARMUP="0", VOICE_QWEN="0", VOICE_KOKORO_LANGS="fr")
    results = []
    first = set()
    async with TestServer(create()) as server:
        os.environ["VOICE_KOKORO_URL"] = str(server.make_url("/")).rstrip("/")
        for row in profiles:
            voice = row["id"]
            start = time.perf_counter()
            clips = []
            async for packet in synthesize(PHRASE, voice):
                if not clips:
                    elapsed = time.perf_counter() - start
                clips.append(pcm_info(packet, 24000)[0])
            total = time.perf_counter() - start
            raw = b"".join(clips)
            output = wav(raw, 24000)
            (folder / (voice + ".wav")).write_bytes(output)
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
            peak = float(np.max(np.abs(samples)))
            if not 0.01 < peak < 0.99:
                raise RuntimeError("Niveau incorrect")
            info = {
                "voice": voice,
                "pack": row["pack"],
                "cold": row["pack"] not in first,
                "firstWavMs": round(1000 * elapsed),
                "totalMs": round(1000 * total),
                "durationMs": round(len(raw) / 48),
                "peak": round(peak, 3),
                "approxF0Hz": pitch(samples),
                "sha256": hashlib.sha256(output).hexdigest(),
            }
            first.add(row["pack"])
            print(voice, info["firstWavMs"], info["approxF0Hz"], flush=True)
            results.append(info)
    if len({r["sha256"] for r in results}) != len(results):
        raise RuntimeError("Doublon audio")
    data = {"text": PHRASE, "threads": THREADS, "source": REV, "voices": results}
    (folder / "kitten.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    asyncio.run(run(p.parse_args().folder))
