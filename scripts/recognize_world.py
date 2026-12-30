"""Private local STT evaluation via the existing Whisper API and the studio dictation socket."""

import argparse
import asyncio
import hashlib
import json
import os
import secrets
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from engine import world
from engine.inference import create
from engine.server import app_for
from scripts.learning_demo import microphone
from scripts.qualify_languages import normalized


async def draft(client, key, lang, voice, pcm):
    async with client.post(
        "/v1/tickets",
        headers={"Authorization": "Bearer " + key},
        json={"botId": "world", "mode": "dictation", "consent": True},
    ) as r:
        r.raise_for_status()
        ticket = (await r.json())["ticket"]
    async with client.ws_connect("/v1/voice/world") as ws:
        await ws.send_json(
            {
                "type": "hello",
                "mode": "dictation",
                "lang": lang,
                "voice": voice,
                "ticket": ticket,
                "sampleRate": 16000,
            }
        )
        ready = await ws.receive_json(timeout=10)
        assert ready["type"] == "ready" and ready["mode"] == "dictation"
        # Bounded batches, synthetic PCM injected faster than real time. No
        # comparison against real-time conversational latency is meaningful.
        for offset in range(0, len(pcm), 6400):
            await ws.send_bytes(pcm[offset : offset + 6400])
            await asyncio.sleep(0.10)
        seen = False
        heard = None
        async with asyncio.timeout(35):
            while True:
                data = await ws.receive_json()
                kind = data["type"]
                if kind == "capture_ready":
                    seen = True
                if kind == "draft":
                    assert seen and data["lang"] == lang
                    heard = data["text"]
                if kind in ("reply", "audio", "final"):
                    raise AssertionError("Unexpected dictation operation")
                if kind in ("notice", "error"):
                    return None
                if kind == "metrics":
                    return heard


async def run(folder, mandarin, out):
    inputs = []
    data = json.loads((folder / "measurements.json").read_text())
    for row in data["records"]:
        inputs.append((row, folder))
    data = json.loads((mandarin / "langues.json").read_text())
    inputs.append(
        (next(r for r in data["results"] if r["voice"] == "zm_yunxi"), mandarin)
    )
    if {r["lang"] for r, _ in inputs} != set(world.LANGS) or len(inputs) != len(
        world.LANGS
    ):
        raise ValueError("Couverture incomplète")
    keys = {r["lang"]: secrets.token_urlsafe(34) for r, _ in inputs}
    results = []
    async with TestServer(create()) as worker:
        os.environ["VOICE_STT_URL"] = os.environ["VOICE_KOKORO_URL"] = str(
            worker.make_url("/")
        ).rstrip("/")
        async with TestClient(TestServer(app_for(keys, ":memory:"))) as client:
            for row, base in inputs:
                lang = row["lang"]
                sound = (base / (row["voice"] + ".wav")).read_bytes()
                if hashlib.sha256(sound).hexdigest() != row["sha256"]:
                    raise ValueError("Source modifiée")
                pcm = await asyncio.to_thread(microphone, sound)
                heard = await draft(client, keys[lang], lang, row["voice"], pcm)
                text = world.LANGS[lang][2]
                results.append(
                    {
                        "lang": lang,
                        "voice": row["voice"],
                        "sha256": row["sha256"],
                        "reference": text,
                        "heard": heard,
                        "exact": normalized(text) == normalized(heard or ""),
                    }
                )
                print(lang, heard, flush=True)
    stats = {
        "protocol": "loopback studio WebSocket dictation, injected synthetic 16 kHz, forced language, Whisper small Q5_1 CPU",
        "drafts": sum(bool(v["heard"]) for v in results),
        "exact": sum(v["exact"] for v in results),
        "items": results,
    }
    with out.open("x", encoding="utf-8") as file:
        file.write(json.dumps(stats, ensure_ascii=False, indent=2) + "\n")
    if stats["drafts"] != len(inputs):
        raise SystemExit(2)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("mandarin", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("VOICE_", "WHISPER_", "MODEL"))
    }
    with patch.dict(os.environ, env, clear=True):
        os.environ.update(
            VOICE_WORLD="all",
            VOICE_SUPERTONIC="1",
            VOICE_KOKORO_LANGS="fr,en,zh",
            WHISPER_FILE="ggml-small-q5_1.bin",
            WHISPER_THREADS="4",
            WHISPER_AUDIO_CTX="512",
            MODEL_WARMUP="0",
            VOICE_PARTIALS="0",
            VOICE_EARLY_STT="0",
        )
        asyncio.run(run(args.folder, args.mandarin, args.out))
