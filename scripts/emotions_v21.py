"""Generate private listening pairs and measure the real, aligned local TTS path."""

import asyncio
import base64
from functools import lru_cache
import hashlib
import json
import os
from unittest.mock import patch

from engine.audio import pcm_info, wav

VOICES = ("ff_amelie", "fm_theo")
LINES = {
    "warm": "Je comprends, prends ton temps.",
    "calm": "Tout va bien, on reprend doucement.",
    "lively": "Bonne nouvelle, tu as réussi !",
}
SAFETY = "Le paiement de 35 € a échoué !"
RATE = 24000


def metrics(raw, markers):
    import numpy as np
    from engine.prosody import voiced_track

    if not raw or len(raw) % 2 or len(raw) > RATE * 2 * 15:
        raise ValueError("Durée ou format audio invalide")
    samples = np.frombuffer(raw, dtype="<i2").astype(float)
    peak = np.max(np.abs(samples))
    if peak >= 32767 or not peak or not markers:
        raise ValueError("Écrêtage, silence ou alignement manquant")
    _, freq, quality = voiced_track(raw)
    pitched = freq[quality >= 0.68]
    if len(pitched) < 8:
        raise ValueError("Mesure de hauteur insuffisante")
    return dict(
        samples=len(samples),
        durationMs=round(1000 * len(samples) / RATE, 1),
        peakDbfs=round(float(20 * np.log10(peak / 32768)), 2),
        rmsDbfs=round(float(20 * np.log10(np.sqrt(np.mean(samples ** 2)) / 32768)), 2),
        pitchHzP10P50P90=np.round(np.percentile(pitched, [10, 50, 90]), 1).tolist(),
        predictedMarkers=markers,
        pcmSha256=hashlib.sha256(raw).hexdigest(),
    )


async def render(text, voice, style, *, enabled):
    from engine.tts import synthesize

    raw = bytearray()
    segments = []
    with patch.dict(os.environ, VOICE_V21_EMOTION="1" if enabled else "0"):
        async for part in synthesize(text, voice, speed=1.0, style=style):
            raw.extend(pcm_info(part, RATE)[0])
            if hasattr(part, "phonemes"):
                segments.append((len(raw) // 2, part.phonemes))
    markers = sum(tag.get("predicted") is True for _, tags in segments for tag in tags)
    report = metrics(raw, markers)
    report.update(
        speechSamples=segments[-1][0],
        alignmentSha256=hashlib.sha256(json.dumps(segments, sort_keys=True).encode()).hexdigest(),
    )
    return bytes(raw), report


async def lab():
    """Standalone CLI only. The worker and client use the same local flag serially."""
    from aiohttp.test_utils import TestServer
    from engine.inference import Models, create

    pairs, results = [], []
    with patch.dict(os.environ, VOICE_KITTEN_FR="pico", VOICE_BREATH="0", MODEL_WARMUP="0",
                    VOICE_KOKORO="1", VOICE_LOCAL="1", VOICE_KOKORO_LANGS="fr",
                    VOICE_QWEN="0", VOICE_DIRECT_DIR=""):
        # Two independent ONNX draws can differ. Keep the actual inference
        # for each fixed lab sentence and tempo in this CLI's private worker.
        # This cache never exists in the service or the timed conversation.
        models = Models()
        models.speak = lru_cache(maxsize=24)(models.speak)
        async with TestServer(create(models=models), host="127.0.0.1") as server:
            os.environ["VOICE_KOKORO_URL"] = str(server.make_url("/")).rstrip("/")
            for voice in VOICES:
                for style, text in LINES.items():
                    neutral, a = await render(text, voice, "neutral", enabled=True)
                    previous, b = await render(text, voice, style, enabled=False)
                    expressive, c = await render(text, voice, style, enabled=True)
                    if any(b[k] != c[k] for k in ("speechSamples", "alignmentSha256")):
                        raise ValueError("Durée ou nombre de repères modifiés à débit égal")
                    if expressive in (previous, neutral):
                        raise ValueError("Effet absent du comparatif")
                    results.append(dict(voice=voice, style=style, text=text,
                                        neutral=a, previous=b, expressive=c))
                    pairs.append(dict(
                        voice=voice, style=style, text=text,
                        neutral=base64.b64encode(wav(neutral, RATE)).decode("ascii"),
                        expressive=base64.b64encode(wav(expressive, RATE)).decode("ascii"),
                    ))
                reference = await render(SAFETY, voice, "neutral", enabled=True)
                protected = await render(SAFETY, voice, "lively", enabled=True)
                if reference != protected:
                    raise ValueError("Le montant n’a pas été lu sur un ton neutre")
                results.append(dict(voice=voice, text=SAFETY, neutral=reference[1],
                                    livelyMatchesNeutral=True))
    return pairs, dict(sampleRate=RATE, physical=False, humanReview=False,
                       sharedRawTakePerTempo=True, results=results)


def comparisons():
    from scripts.emotion_context_v21 import lab as contextual_lab

    pairs = asyncio.run(lab())[0]
    asyncio.run(contextual_lab(pairs=pairs))
    return pairs


if __name__ == "__main__":
    print(json.dumps(asyncio.run(lab())[1], ensure_ascii=False, indent=2))
