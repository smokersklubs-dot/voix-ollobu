"""Rejouer les six profils V20 hors du dépôt, sur un seul poste de test."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from scripts.score_v20 import review_form

ROOT = Path(__file__).resolve().parents[1]
FLAGS = ("VOICE_V19_ASR", "VOICE_V19_TURN", "VOICE_V19_DIALOGUE", "VOICE_V20_DIRECT")
PROFILES = {
    "temoin": (),
    "direct": (FLAGS[3],),
    "ecoute": (FLAGS[0],),
    "pause": (FLAGS[1],),
    "dialogue": (FLAGS[2],),
    "ensemble": FLAGS[:3],
}


def environment(device, profile):
    if device not in ("cpu", "auto-llm", "cuda-llm"):
        raise ValueError("Mode de calcul inconnu")
    clean = {k: v for k, v in os.environ.items()
             if not k.startswith(("VOICE_", "WHISPER_", "MODEL", "DIALOGUE_"))}
    return dict(
        clean, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="3", MKL_NUM_THREADS="1",
        WHISPER_THREADS="6", VOICE_LLM_THREADS="6", MODEL_THREADS="3",
        VOICE_QWEN_PROFILE="qwen3:1.7b", VOICE_DEVICE=device, VOICE_PARTIALS="1",
        VOICE_WARM_PREFIXES="stock", VOICE_QWEN_MMAP="1", VOICE_QWEN_COMPACT="0",
        VOICE_LOCAL_TOOLS="1", VOICE_LOW_LATENCY="1", VOICE_QUICK_FACTS="0",
        VOICE_V11_ENDPOINT="0", VOICE_V17_DRAFT="1", VOICE_V17_PICO="1",
        **{k: "1" if k in PROFILES[profile] else "0" for k in FLAGS},
    )


def run(root, device):
    root = root.resolve()
    if root.is_relative_to(ROOT):
        raise ValueError("Utiliser un dossier neuf hors du dépôt")
    root.mkdir(mode=0o700, exist_ok=False)
    stimuli, output = root / "stimuli", root / "mesures"
    output.mkdir()
    cmd = [sys.executable, "-m", "tests.browser_free", str(stimuli)]
    subprocess.run([*cmd, "--generate"], env=environment("cpu", "temoin"), cwd=ROOT, check=True)
    incomplete = []
    for name in PROFILES:
        print("Essai", name, flush=True)
        report = output / (name + ".json")
        env = dict(environment(device, name), DIALOGUE_REPORT=str(report))
        outcome = subprocess.run(cmd, env=env, cwd=ROOT, check=False)
        if outcome.returncode:
            if not report.is_file():
                raise RuntimeError(f"Série interrompue sans rapport, {name}")
            incomplete.append(name)
        if not report.is_file():
            raise RuntimeError(f"Série sans mesures, {name}")
    form = review_form(output)
    with (output / "avis.json").open("x", encoding="utf-8") as f:
        json.dump(form, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print("Vérifier les avis avant calcul du score dans", output)
    if incomplete:
        print("Échec conservé dans les séries", ", ".join(incomplete), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--device", choices=("auto-llm", "cpu", "cuda-llm"), default="auto-llm")
    args = cli.parse_args()
    raise SystemExit(run(args.directory, args.device))
