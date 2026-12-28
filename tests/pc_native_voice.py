"""Replay synthetic public speech through the installed PC audio pack, offline.

Run from the voice repository on Linux, or from the installed Runtime on
Windows using its Python interpreter with -I and the full path to this script.
Never accepts a personal WAV, token, chat or microphone input.
"""

import asyncio
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

PROBES = (
    ("fr", "ff_siwis", "Quelle est la capitale de la France ?", {"capitale", "france"}),
    ("en", "af_heart", "Where is the nearest train station?", {"train", "station"}),
)


def publish(**row):
    print(json.dumps(row, ensure_ascii=True), flush=True)


def normalized(text):
    basic = "".join(
        c
        for c in unicodedata.normalize("NFD", text.casefold())
        if not unicodedata.combining(c)
    )
    return re.findall("[a-z]+", basic)


def elapsed(start):
    return round(1000 * (time.perf_counter() - start), 1)


async def main():
    if not (Path.cwd() / "engine" / "pc_audio.py").is_file():
        raise SystemExit("Exécuter depuis la racine du moteur ou le Runtime installé.")
    sys.path.insert(0, str(Path.cwd()))
    from engine.audio import level, pcm_info
    from engine.pc_audio import PCAudio

    pc = PCAudio()
    failed = []
    try:
        begin = time.perf_counter()
        capabilities = await pc.warm()
        publish(
            backend=pc.backend, warmMs=elapsed(begin), physical=False, network=False
        )
        if capabilities != {"stt", "tts"}:
            raise SystemExit(
                "Les deux moteurs audio sont requis pour cette qualification."
            )
        import numpy as np

        for lang, voice, question, required in PROBES:
            begin = time.perf_counter()
            audio = await pc.speak(question, voice, 1.0)
            synth = elapsed(begin)
            raw, rate = pcm_info(audio, 24000)
            rms = round(level(raw), 1)
            if rms < 50 or not 1 <= len(raw) / (2 * rate) <= 8:
                raise RuntimeError("Signal absent ou durée inattendue")
            data = np.frombuffer(raw, dtype="<i2").astype(np.float32)
            pcm = np.interp(
                np.arange(0, len(data) - 1, 1.5), np.arange(len(data)), data
            )
            pcm = pcm.astype("<i2").tobytes()
            begin = time.perf_counter()
            result = await pc.transcribe(pcm, lang)
            asr = elapsed(begin)
            words = normalized(result["text"])
            accepted = (
                required.issubset(words)
                and result.get("lang") == lang
                and result.get("uncertain") is False
            )
            publish(
                lang=lang,
                voice=voice,
                rate=rate,
                rms=rms,
                audioMs=round(1000 * len(raw) / (2 * rate)),
                ttsMs=synth,
                sttMs=asr,
                exact=words == normalized(question),
                requiredWords=required.issubset(words),
                uncertain=result.get("uncertain"),
                recognized=result["text"],
                accepted=accepted,
            )
            if not accepted:
                failed.append(lang)
    finally:
        await pc.close()
    if failed:
        raise SystemExit("Reconnaissance non confirmée pour " + ", ".join(failed))


if __name__ == "__main__":
    asyncio.run(main())
