"""Compare seven existing style blends on fixed French prompts, without private audio."""

import os, asyncio, argparse
from pathlib import Path
import numpy as np
from engine.inference import Models
from engine.audio import wav
from scripts.qualify import units, distance
from scipy.signal import resample_poly
from engine.prosody import french


async def main(dst):
    dst.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.environ.update(WHISPER_AUDIO_CTX="512", WHISPER_FILE="ggml-base.bin")
    m = Models()
    await m.run("tts", m.speak, "Bonjour.", "ff_siwis", 1)

    def synth(text, x):
        v = m.synth.voices
        mix = v["am_michael"] * x + v["ff_siwis"] * (1 - x)
        out, hz = m.synth.create(french(text), voice=mix, speed=1.0, lang="fr-fr")
        out *= min(1.0, 0.96 / max(0.01, float(np.abs(out).max())))
        return (out * 32767).astype("<i2").tobytes(), bytes(6400) + (
            resample_poly(out, 2, 3).clip(-1, 1) * 32767
        ).astype("<i2").tobytes() + bytes(16000)

    for i, phrase in enumerate(
        [
            "J'ai bien compris. On reprend là où tu t'es arrêté ?",
            "Quelle est la capitale de la France ?",
            "Pour les boîtes, tu préfères quelle couleur ?",
        ]
    ):
        for mix in [1.0, 0.75, 0.6, 0.4, 0.28, 0.15, 0]:
            pcm, other = await m.run("tts", synth, phrase, mix)
            (dst / f"{i}-{int(mix * 100)}.wav").write_bytes(wav(pcm, 24000))
            said = await m.run("stt", m.decode, other, "fr")
            ref = units(phrase, "fr")
            print(i, mix, said, distance(ref, units(said, "fr")), len(ref), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    asyncio.run(main(parser.parse_args().out))
