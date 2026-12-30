"""Private CPU benchmark. The samples and raw model files stay outside Git."""

import argparse
import asyncio
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from time import perf_counter

import numpy as np
from aiohttp.test_utils import TestClient, TestServer

from engine import world
from engine.audio import pcm_info
from engine.inference import create


async def run(folder, pack):
    folder.mkdir(exist_ok=False, parents=True)
    records = []
    async with TestClient(TestServer(create())) as client:
        async with client.get("/v1/audio/voices") as response:
            response.raise_for_status()
            profiles = (await response.json())["voices"]
        for row in profiles:
            voice = row["id"]
            lang = row["lang"]
            if pack == "super":
                # Rotate through the ten vendor presets, one recording per language.
                if (
                    voice not in world.TONIC
                    or row["sources"][0]
                    != world.STYLES[sorted(set(world.LANGS) - {"zh"}).index(lang) % 10]
                ):
                    continue
            elif pack == "kitten":
                if voice not in world.KIT:
                    continue
            elif pack == "creations":
                if voice not in world.MIXES:
                    continue
            elif voice in world.PROFILES:
                continue
            record = {
                "voice": voice,
                "lang": lang,
                "kind": row["kind"],
                "source": row["sources"],
                "license": row["license"],
            }
            before = perf_counter()
            async with client.post(
                "/v1/audio/speech",
                json={
                    "voice": voice,
                    "input": world.LANGS[lang][2],
                    "response_format": "wav",
                },
            ) as res:
                if res.status != 200:
                    record["error"] = res.status
                else:
                    sound = await res.read()
                    elapsed = round(1000 * (perf_counter() - before), 1)
                    data, _ = pcm_info(sound, 24000)
                    pcm = np.frombuffer(data, "<i2").astype(float)
                    rms = np.sqrt(np.mean(pcm**2))
                    if not np.isfinite(rms) or rms < 20:
                        record["error"] = "silent"
                    else:
                        record.update(
                            durationMs=round(len(pcm) / 24, 1),
                            wavMs=elapsed,
                            sha256=hashlib.sha256(sound).hexdigest(),
                            rms=round(float(rms), 1),
                            saturated=int(np.sum(np.abs(pcm) >= 32767)),
                        )
                        (folder / (voice + ".wav")).write_bytes(sound)
            records.append(record)
            print(
                len(records),
                voice,
                record.get("error", record.get("durationMs")),
                flush=True,
            )
    expected = {
        "kitten": len(world.KIT),
        "super": len(world.LANGS) - 1,
        "base": 66,
        "creations": 2,
    }[pack]
    done = [r for r in records if "error" not in r]
    report = {
        "scope": "loopback HTTP, CPU, one stock line per language, no mic, no LLM, synthesis only",
        "pack": pack,
        "expected": expected,
        "received": len(done),
        "languages": dict(sorted(Counter(r["lang"] for r in done).items())),
        "distinctWavs": len({r["sha256"] for r in done}),
        "records": records,
    }
    (folder / "measurements.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if (
        len(done) != expected
        or len(records) != expected
        or report["distinctWavs"] != expected
    ):
        raise SystemExit(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--pack", choices=["kitten", "base", "super", "creations"], required=True
    )
    args = parser.parse_args()
    os.environ.update(VOICE_QWEN="0", VOICE_DIRECT="0", MODEL_WARMUP="0")
    asyncio.run(run(args.folder, args.pack))
