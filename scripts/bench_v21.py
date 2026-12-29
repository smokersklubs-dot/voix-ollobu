"""Lancer le banc V21 en local dans un nouveau dossier hors du dépôt.

Le témoin et le candidat lisent les mêmes 16 + 9 enregistrements synthétiques.
L'ordre de passage est inversé sur le transfert puis sur la répétition
facultative. Vérifier mesures/avis.json avant de lancer scripts.score_v21.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from scripts import bench_v20
from scripts.score_v21 import review_form

ORDER = ("temoin", "temoin-extra", "candidat-extra", "candidat")
REPEAT = ("candidat-bis", "temoin-bis")


def environment(device, profile):
    if profile not in ("temoin", "candidat"):
        raise ValueError("Profil V21 inconnu")
    return dict(bench_v20.environment(device, "temoin"),
                VOICE_V21_CALL="1" if profile == "candidat" else "0")


def run(root, device, *, bis=False):
    root = root.resolve()
    if root.is_relative_to(bench_v20.ROOT):
        raise ValueError("Utiliser un dossier neuf hors du dépôt")
    workers = {name: environment(device, name) for name in ("temoin", "candidat")}
    root.mkdir(mode=0o700, exist_ok=False)
    output = root / "mesures"
    output.mkdir()
    cmd = [sys.executable, "-m", "tests.browser_free", str(root / "stimuli")]

    # browser_free range le second corpus dans stimuli/transfer.
    for extra in ([], ["--transfer"]):
        subprocess.run([*cmd, "--generate", *extra], cwd=bench_v20.ROOT,
                       env=environment("cpu", "temoin"), check=True)

    incomplete = []
    for name in ORDER + (REPEAT if bis else ()):
        print("Essai", name, flush=True)
        report = output / (name + ".json")
        env = dict(workers[name.partition("-")[0]], DIALOGUE_REPORT=str(report))
        args = [*cmd, "--transfer"] if name.endswith("-extra") else cmd
        outcome = subprocess.run(args, cwd=bench_v20.ROOT, env=env, check=False)
        if not report.is_file():
            raise RuntimeError(f"Série interrompue sans rapport, {name}")
        if outcome.returncode:
            incomplete.append(name)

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
    cli.add_argument("--bis", action="store_true", help="Répéter les 16 tours de base par profil")
    args = cli.parse_args()
    raise SystemExit(run(args.directory, args.device, bis=args.bis))
