"""Reproduce an isolated synthetic English WAV-to-WAV experiment."""

import argparse
import asyncio
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from engine.audio import pcm_info, wav
from engine.direct import REVISION, respond
from engine.isolate import offline
from engine.tts import synthesize

QUESTION = "What is the capital of France? Give a short answer."


async def question():
    parts = [pcm_info(w, 16000)[0] async for w in synthesize(QUESTION, "flite-slt")]
    return wav(b"".join(parts))


def write(folder, name, data):
    raw, hz = pcm_info(data)
    x = np.frombuffer(raw, "<i2").astype(np.float64)
    (folder / name).write_bytes(data)
    return {
        "file": name,
        "rateHz": hz,
        "durationMs": round(1000 * len(x) / hz, 1),
        "peakDbfs": round(float(20 * np.log10(np.max(np.abs(x)) / 32768)), 2),
        "rmsDbfs": round(float(20 * np.log10(np.sqrt(np.mean(x**2)) / 32768)), 2),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def main(models, out):
    if out.exists():
        raise FileExistsError(out)
    with ThreadPoolExecutor(1, initializer=offline) as pool:
        source = pool.submit(lambda: asyncio.run(question())).result()
    answer = respond(source, models)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = {
        "model": "LiquidAI/LFM2.5-Audio-1.5B-GGUF Q4_0",
        "revision": REVISION,
        "question": QUESTION,
        "sourceVoice": "flite-slt",
        "lang": "en",
        "input": write(out, "question.wav", source),
        "output": write(out, "answer.wav", answer.audio),
        "elapsedMs": round(answer.elapsed_ms, 1),
        "runMs": round(answer.run_ms, 1),
    }
    report["rtf"] = round(answer.elapsed_ms / report["output"]["durationMs"], 4)
    content = json.dumps(report, ensure_ascii=False, indent=2)
    (out / "manifest.json").write_text(content + "\n", encoding="utf-8")
    print(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args()
    main(options.models, options.out)
