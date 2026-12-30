"""Measure stock French Kitten voices offline, never change the deployed gain table."""

import argparse
import json
import os
import re
import statistics
import subprocess
from pathlib import Path

import numpy as np

from engine.audio import pcm_info, wav
from engine.isolate import offline
from engine.kitten import KITTEN_FR, REV, speak
from engine.levels import TRIM_DB, balance, voice_gain

FIT = {
    "bonjour": "Bonjour, comment vas-tu ce matin ?",
    "demain": "Le colis arrivera demain matin.",
    "choix": "D’accord, je vais vérifier les couleurs.",
}
HOLDOUT = {
    "pause": "On reprend là où tu t’es arrêté ?",
    "atelier": "Les boîtes sont prêtes pour la livraison.",
}


def meter(pcm):
    """Mono s16le at 24 kHz. Use FFmpeg's integrated meter and true-peak estimate."""
    log = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-threads",
            "1",
            "-filter_threads",
            "1",
            "-f",
            "s16le",
            "-ar",
            "24000",
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-af",
            "ebur128=peak=true:framelog=verbose",
            "-f",
            "null",
            "-",
        ],
        input=pcm,
        stderr=subprocess.PIPE,
        timeout=15,
        check=True,
    ).stderr.decode(errors="replace")
    loudness = re.search(r"I:\s+(-?[.0-9]+) LUFS", log)
    peak = re.search(r"Peak:\s+(-?[.0-9]+) dBFS", log)
    if not loudness or not peak or float(loudness[1]) <= -70:
        raise ValueError("Mesure absente ou signal silencieux")
    return float(loudness[1]), float(peak[1])


def fit(measurements):
    """Keep the typical speaker near its original level. Holdout data is excluded."""
    medians = {
        voice: statistics.median(row[key]["rawLUFS"] for key in FIT)
        for voice, row in measurements.items()
    }
    target = statistics.median(medians.values())
    return target, {
        voice: round(max(-6, min(6, target - level)), 1)
        for voice, level in medians.items()
    }


def span(measurements, key, field):
    levels = [row[key][field] for row in measurements.values()]
    return round(max(levels) - min(levels), 1)


def capture(folder, base):
    folder.mkdir(exist_ok=False, parents=True)
    for key, text in (FIT | HOLDOUT).items():
        for voice in KITTEN_FR:
            audio = speak(base, text, voice, 1.0, 1)
            (folder / f"{voice}-{key}-raw.wav").write_bytes(wav(audio, 24000))


def evaluate(folder):
    measurements = {}
    for voice in KITTEN_FR:
        gain = voice_gain(voice)
        if gain is None:
            raise RuntimeError("Réglage de niveau désactivé ou profil non calibré")
        results = {}
        for key in FIT | HOLDOUT:
            raw = (folder / f"{voice}-{key}-raw.wav").read_bytes()
            pcm, rate = pcm_info(raw, 24000)
            output = balance(pcm, gain)
            a, b = np.frombuffer(pcm, "<i2"), np.frombuffer(output, "<i2")
            if (
                len(a) != len(b)
                or np.any(b[a == 0])
                or np.max(np.abs(b.astype(int))) > 29204
            ):
                raise ValueError("Durée, silence ou crête du rendu invalide")
            before, peak_a = meter(pcm)
            after, peak_b = meter(output)
            results[key] = {
                "samples": len(a),
                "rawLUFS": before,
                "outputLUFS": after,
                "rawTruePeakDBTP": peak_a,
                "outputTruePeakDBTP": peak_b,
            }
            with (folder / f"{voice}-{key}-balanced.wav").open("xb") as file:
                file.write(wav(output, rate))
        measurements[voice] = results
    target, proposed = fit(measurements)
    return {
        "corpus": {"calibration": FIT, "validation": HOLDOUT},
        "packRevisions": REV,
        "format": "PCM s16le mono 24000 Hz",
        "meter": "FFmpeg ebur128=peak=true, integrated LUFS and estimated dBTP",
        "meterVersion": subprocess.check_output(
            ["ffmpeg", "-version"], text=True, timeout=10
        )
        .splitlines()[0]
        .split()[2],
        "targetLUFS": target,
        "gainUsedDB": TRIM_DB,
        "gainFittedDB": proposed,
        "validationSpanLU": {
            key: {
                field: span(measurements, key, field)
                for field in ("rawLUFS", "outputLUFS")
            }
            for key in HOLDOUT
        },
        "measurements": measurements,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="Nouveau dossier privé réservé à cet essai"
    )
    args = parser.parse_args()
    if (
        os.getenv("VOICE_KITTEN_FR") != "all"
        or os.getenv("VOICE_KITTEN_LEVELS", "1") != "1"
    ):
        parser.error("Activer VOICE_KITTEN_FR=all et VOICE_KITTEN_LEVELS=1")
    offline()
    capture(args.folder, Path(os.getenv("MODEL_DIR", "models")))
    report = evaluate(args.folder)
    with (args.folder / "niveaux.json").open("x", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(report["validationSpanLU"])
    if report["gainUsedDB"] != report["gainFittedDB"]:
        print(
            "Mesures différentes des gains intégrés. Vérifier les écarts avant toute modification."
        )


if __name__ == "__main__":
    main()
