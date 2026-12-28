"""Private worker loopback. Neural voices -> WAV -> Whisper, no LLM, mic or speaker."""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import time
import unicodedata
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import numpy as np
from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer

from engine.audio import pcm_info, wav
from engine.catalogue import EXTRA_VOICES, EXTRA_LOCALES, ALL_VOICES
from engine.inference import create
from engine.kitten import KITTEN_FR

LINES = {
    "es": "Buenos días, el pedido está listo para la entrega.",
    "it": "Buongiorno, il tuo ordine è pronto per la consegna.",
    "pt": "Bom dia, o seu pedido está pronto para entrega.",
    "hi": "नमस्ते, आपका सामान तैयार है।",
    "fr": "Bonjour, votre commande est prête pour la livraison.",
    "en": "Good morning, your order is ready for delivery.",
    "zh": "你好，你的订单已经准备好了。",
}


def normalized(line):
    # Keep letters, accents and combining marks, including Hindi vowel marks.
    return "".join(
        x
        for x in unicodedata.normalize("NFC", line.casefold())
        if unicodedata.category(x)[0] in "LMN"
    )


async def measure(client, row, folder):
    voice = row["id"]
    lang = row["lang"]
    line = LINES[lang]
    started = time.perf_counter()
    res = await client.post(
        "/v1/audio/speech",
        json={"input": line, "voice": voice, "response_format": "wav"},
    )
    res.raise_for_status()
    sound = await res.read()
    elapsed = (time.perf_counter() - started) * 1000
    data, _ = pcm_info(sound, 24000)
    if np.max(np.abs(np.frombuffer(data, "<i2").astype(float))) < 200:
        raise ValueError("silent")
    (folder / (voice + ".wav")).write_bytes(sound)
    pcm = subprocess.run(  # noqa: ASYNC221 - sequential offline benchmark, no concurrent requests
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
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
        input=sound,
        capture_output=True,
        check=True,
    ).stdout
    form = FormData()
    form.add_field("file", wav(pcm), filename="sample.wav", content_type="audio/wav")
    form.add_field("language", lang)
    r = await client.post("/inference", data=form)
    r.raise_for_status()
    transcript = await r.json()
    if transcript.get("language") != lang:
        raise ValueError("language")
    heard = transcript["text"]
    return dict(
        voice=voice,
        lang=lang,
        kind=row["kind"],
        sha256=hashlib.sha256(sound).hexdigest(),
        durationMs=round(len(data) / 48),
        fullWavMs=round(elapsed, 1),
        heard=heard,
        exact=normalized(heard) == normalized(line),
    )


async def run(folder):
    folder.mkdir(parents=True, exist_ok=False)
    results = []
    async with TestClient(TestServer(create())) as client:
        rows = (await (await client.get("/v1/audio/voices")).json())["voices"]
        if len(rows) != len(EXTRA_VOICES) + len(ALL_VOICES) + len(KITTEN_FR):
            raise RuntimeError(
                "Installer les trois packs français et le fichier de voix Kokoro v1.0 complet."
            )
        for row in sorted(rows, key=lambda v: list(LINES).index(v["lang"])):
            try:
                obs = await measure(client, row, folder)
            except Exception as exc:  # noqa: BLE001 - mark a failed voice, exit 2 after checking the others
                obs = dict(voice=row["id"], lang=row["lang"], error=type(exc).__name__)
            print(json.dumps(obs, ensure_ascii=False), flush=True)
            results.append(obs)
    summary = dict(
        protocol="local HTTP WAV → FFmpeg 16 kHz → Whisper small Q5_1 forced language, one synthetic sentence per language",
        hardwareTest=False,
        phrases=LINES,
        count=dict(Counter(v["lang"] for v in results)),
        exact={
            lang: sum(v.get("exact", False) for v in results if v["lang"] == lang)
            for lang in LINES
        },
        results=results,
    )
    (folder / "langues.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if any("error" in row for row in results):
        raise SystemExit(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    with patch.dict(
        os.environ,
        VOICE_EXTRA_LANGS=",".join(EXTRA_LOCALES),
        VOICE_KITTEN_FR="all",
        VOICE_KITTEN_LEVELS="1",
        WHISPER_FILE="ggml-small-q5_1.bin",
        WHISPER_THREADS="4",
        WHISPER_AUDIO_CTX="512",
        WHISPER_FR_SMALL="0",
        MODEL_WARMUP="0",
        VOICE_QWEN="0",
        VOICE_DIRECT="0",
    ):
        asyncio.run(run(args.folder))
