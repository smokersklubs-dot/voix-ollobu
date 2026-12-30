"""Measure contextual French delivery through a local Kitten HTTP worker."""

import asyncio
import base64
from functools import lru_cache
import json
import os
from unittest.mock import patch

from aiohttp.test_utils import TestServer

from engine.audio import wav
from engine.inference import Models, create
from engine.prosody import call_style
from scripts.emotions_v21 import VOICES, render

REPLY = "On reprend ensemble, étape par étape."
CASES = (
    ("On continue ?", "lively"),
    ("Je suis très inquiète, on continue ?", "calm"),
    ("Je n’y arrive pas, on continue ?", "warm"),
    ("Mon paiement a échoué, on continue ?", "neutral"),
)


async def lab(*, pairs=None):
    with patch.dict(
        os.environ, VOICE_KITTEN_FR="pico", VOICE_BREATH="0", MODEL_WARMUP="0",
        VOICE_KOKORO="1", VOICE_LOCAL="1", VOICE_KOKORO_LANGS="fr",
        VOICE_QWEN="0", VOICE_DIRECT_DIR="", VOICE_V21_EMOTION="1",
    ):
        # Reuse a draw only inside this experiment so the neutral fallback can
        # be compared sample for sample, despite stochastic ONNX durations.
        models = Models()
        models.speak = lru_cache(maxsize=12)(models.speak)
        rows = []
        async with TestServer(create(models=models), host="127.0.0.1") as server:
            os.environ["VOICE_KOKORO_URL"] = str(server.make_url("/")).rstrip("/")
            for voice in VOICES:
                neutral, _ = await render(REPLY, voice, "neutral", enabled=True)
                samples = set()
                for question, expected in CASES:
                    chosen = call_style(question, REPLY, "lively", voice)
                    if chosen != expected:
                        raise ValueError(f"{chosen} au lieu de {expected}")
                    pcm, metrics = await render(REPLY, voice, chosen, enabled=True)
                    if (pcm == neutral) != (expected == "neutral"):
                        raise ValueError("Écart de rendu ou repli neutre incorrect")
                    samples.add(metrics["pcmSha256"])
                    if pairs is not None:
                        # Keep audio in the private, offline player only.
                        pairs.append(dict(
                            voice=voice, style="context-" + chosen, text=REPLY,
                            question=question, selectedStyle=chosen,
                            neutral=base64.b64encode(wav(neutral, 24000)).decode("ascii"),
                            expressive=base64.b64encode(wav(pcm, 24000)).decode("ascii"),
                        ))
                    rows.append(dict(voice=voice, question=question, selectedStyle=chosen,
                                     matchesNeutral=pcm == neutral, **metrics))
                if len(samples) != len(CASES):
                    raise ValueError("Styles non différenciés")
    return dict(sampleRate=24000, reply=REPLY, requestedStyle="lively",
                physical=False, humanReview=False, sharedRawTakePerTempo=True,
                results=rows)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(lab()), ensure_ascii=False, indent=2))
