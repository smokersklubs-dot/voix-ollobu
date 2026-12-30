"""Private, offline re-synthesis of answers from the published V20 or V21 lab only."""

import base64
import os
from pathlib import Path

from engine.audio import wav
from scripts.score_v20 import campaign, examples, score_v19


LAB = Path(__file__).resolve().parents[1] / "docs" / "v20"
RATE = 24000


def render(pairs, speak):
    """Reuse the original voice. Never turn partial output into a complete answer."""
    audio = {}
    for pair in pairs:
        voice = pair["voice"]
        if voice not in ("ff_amelie", "fm_theo"):
            raise ValueError("Voix non prévue dans le banc")
        for example in pair["variants"]:
            example["audio"] = None
            if example["verdict"] in ("failed", "incomplete"):
                continue
            answer = example["answer"]
            if not isinstance(answer, str) or not answer.strip() or len(answer) > 900:
                raise ValueError("Réponse hors limites")
            key = voice, answer
            if key not in audio:
                pcm = speak(voice, answer)
                if not pcm or len(pcm) % 2 or len(pcm) > 2 * RATE * 60:
                    raise ValueError("Rendu audio inattendu")
                audio[key] = base64.b64encode(wav(pcm, RATE)).decode("ascii")
            example["audio"] = audio[key]
    return pairs


def replays(*, v21=False):
    # The caller cannot supply a text, report path or microphone recording.
    if v21:
        from scripts import score_v21

        report = score_v21.campaign()
        if report != score_v19.read(score_v21.DEFAULT / "bilan.json"):
            raise ValueError("Le bilan V21 ne correspond plus aux essais")
        if report["profiles"]["candidat"]["flags"] != {"VOICE_V21_CALL": "1"}:
            raise ValueError("Le profil de conversation V21 a changé")
        pairs = score_v21.examples()
    else:
        report = campaign(LAB)
        if report != score_v19.read(LAB / "bilan.json"):
            raise ValueError("Le bilan de l’Atelier ne correspond plus aux essais")
        flags = report["profiles"]["direct"]["flags"]
        if {k for k, v in flags.items() if v == "1"} != {"VOICE_V20_DIRECT"}:
            raise ValueError("Le profil de réponse directe a changé")
        pairs = examples(LAB)
    from engine.inference import Models
    from engine.levels import balance, voice_gain

    if os.getenv("VOICE_KITTEN_FR") != "pico":
        raise ValueError("Activer VOICE_KITTEN_FR=pico pour les réponses de l’Atelier")
    models = Models()
    try:
        def synthesize(voice, text):
            samples = models.speak(text, voice, 1.0)
            return balance(samples, voice_gain(voice))

        # Keep the model worker's socket isolation off the caller's thread.
        def speak(voice, text):
            return models.pools["tts"].submit(synthesize, voice, text).result(timeout=30)

        return render(pairs, speak)
    finally:
        for pool in models.pools.values():
            pool.shutdown(wait=True, cancel_futures=True)
