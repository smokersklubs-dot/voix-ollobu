"""Offline glossary drill on synthetic speech. Not part of model-free CI."""

import asyncio
import hashlib
import json
import os
import re
import subprocess
from unittest.mock import patch

from aiohttp.test_utils import TestServer

from engine.audio import pcm_info
from engine.glossary import PACKAGING, TERMS
from engine.inference import create
from engine.providers import Providers
from engine.tts import _diction, synthesize

# (language, synthetic speaker, two packaging phrases, one unrelated control,
# written form for synthesis). No client material is used or written to disk.
CASES = (
    (
        "fr",
        "ff_amelie",
        (
            "Je veux une dorure et un pelliculage mat.",
            "Vérifiez le grammage et le contrecollage du carton.",
            "Quelle est la capitale de la France ?",
        ),
        "Validez le BAT en CMJN.",
    ),
    (
        "en",
        "af_heart",
        (
            "Please check foil stamping and film lamination.",
            "Check paper weight and board mounting.",
            "What is the capital of France?",
        ),
        "Please check the CMYK file.",
    ),
    (
        "zh",
        "zf_xiaobei",
        (
            "这批包装需要烫金和覆膜。",
            "请确认克重和裱纸的要求。",
            "法国的首都是哪里？",
        ),
        "请检查CMYK印刷。",
    ),
)


async def render(text, voice, glossary=None):
    chunks = []
    async for frame in synthesize(text, voice, glossary=glossary):
        chunks.append(pcm_info(frame, 24000)[0])
    pcm = b"".join(chunks)
    if not pcm.strip(b"\0"):
        raise ValueError("Empty synthesis")
    return pcm


def microphone(pcm):
    return subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "s16le",
            "-ar",
            "24000",
            "-ac",
            "1",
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
        check=True,
        stdout=subprocess.PIPE,
    ).stdout


def match(term, text, lang):
    if lang == "zh":
        return term in text.replace(" ", "")
    return bool(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE))


async def drill():
    report = {
        "source": "synthetic 24 kHz to mono PCM16 16 kHz, no human recordings",
        "protocol": "For each waveform, transcribe in order without, with, without glossary.",
        "recognition": "small Q5_1 for 1.6–8 s FR finals, base otherwise",
        "cpuThreads": int(
            os.getenv("WHISPER_THREADS", os.getenv("MODEL_THREADS", "3"))
        ),
        "english": "Keep 512 frames rather than 256 for 1.6–4 s when hints active.",
        "match": "Whole terms in FR/EN ignoring case, exact characters in ZH ignoring spaces",
        "runs": [],
    }
    async with TestServer(create()) as server:
        endpoint = str(server.make_url("/")).rstrip("/")
        os.environ.update(VOICE_STT_URL=endpoint, VOICE_KOKORO_URL=endpoint)
        providers = Providers()
        for lang, voice, phrases, notation in CASES:
            cases = []
            for index, phrase in enumerate(phrases):
                pcm = microphone(await render(phrase, voice))
                texts, compute = [], []
                for pack in (None, PACKAGING, None):
                    result = await providers.transcribe(pcm, lang, glossary=pack)
                    if result.glossary_applied != bool(pack):
                        raise RuntimeError(
                            "Missing or unexpected glossary acknowledgment"
                        )
                    texts.append(result[0])
                    compute.append(result.timings["sttComputeMs"])
                targets = TERMS[lang][2 * index : 2 * index + 2]
                matches = [
                    sum(match(term, text, lang) for term in targets)
                    for text in texts[:2]
                ]
                cases.append(
                    {
                        "expected": phrase,
                        "inputMs": round(len(pcm) / 32),
                        "computeMsInOrder": compute,
                        "inputSha256": hashlib.sha256(pcm).hexdigest(),
                        "without": texts[0],
                        "with": texts[1],
                        "afterDisabling": texts[2],
                        "sameAfterDisabling": texts[0] == texts[2],
                        "targetTerms": list(targets),
                        "hitsWithout": matches[0],
                        "hitsWith": matches[1],
                    }
                )
            speech = await render(notation, voice, PACKAGING)
            report["runs"].append(
                {
                    "language": lang,
                    "voice": voice,
                    "tests": cases,
                    "notation": notation,
                    "pronounced": _diction(notation, lang, glossary=PACKAGING),
                    "outputMs": round(len(speech) / 48),
                    "outputSha256": hashlib.sha256(speech).hexdigest(),
                }
            )
    return report


if __name__ == "__main__":
    with patch.dict(
        os.environ,
        MODEL_WARMUP="0",
        VOICE_QWEN="0",
        VOICE_KITTEN_FR="pico",
        WHISPER_FILE="ggml-base.bin",
        WHISPER_FR_SMALL="1",
        WHISPER_AUDIO_CTX="512",
        WHISPER_ADAPT="1",
        VOICE_KOKORO_LANGS="fr,en,zh",
    ):
        print(json.dumps(asyncio.run(drill()), ensure_ascii=False, indent=2))
