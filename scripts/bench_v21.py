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


def thread_profile(value):
    """Three explicit lane budgets: STT, LLM and TTS (no auto tuning in production)."""
    try:
        counts = tuple(int(part) for part in value.split(","))
    except (AttributeError, ValueError):
        raise argparse.ArgumentTypeError("Utiliser STT,LLM,TTS (exemple : 3,3,2)") from None
    if len(counts) != 3 or any(not 1 <= count <= 64 for count in counts):
        raise argparse.ArgumentTypeError("Trois nombres entiers de 1 à 64 sont requis")
    return counts


def environment(device, profile, *, threads=None, small_first=False, cuda_stt=False, cuda_fast=False, audio_ahead=False):
    if profile not in ("temoin", "candidat"):
        raise ValueError("Profil V21 inconnu")
    env = dict(bench_v20.environment(device, "temoin"),
               VOICE_V21_CALL="1" if profile == "candidat" else "0")
    if threads is not None:
        if not isinstance(threads, tuple) or len(threads) != 3 or any(
            type(n) is not int or not 1 <= n <= 64 for n in threads
        ):
            raise ValueError("Budget de threads invalide")
        stt, llm, tts = map(str, threads)
        env.update(WHISPER_THREADS=stt, VOICE_LLM_THREADS=llm,
                   MODEL_THREADS=tts, OMP_NUM_THREADS=tts)
    if cuda_stt:
        if device != "cuda-llm":
            raise ValueError("CUDA Whisper exige aussi le Qwen CUDA strict pour ce banc")
        env["VOICE_WHISPER_DEVICE"] = "cuda"
    if cuda_fast:
        if not cuda_stt:
            raise ValueError("Le profil rapide exige le double CUDA")
        env["VOICE_QWEN_CUDA_FAST"] = "1"
    if audio_ahead:
        if device != "cuda-llm" or not cuda_stt:
            raise ValueError("Audio anticipé exige le double CUDA strict")
        env["VOICE_V25_AUDIO_AHEAD"] = "1"
    if small_first:
        env['VOICE_V22_ASR_SMALL_FIRST'] = '1'
    return env


def run(root, device, *, bis=False, threads=None, small_first=False, cuda_stt=False, cuda_fast=False, audio_ahead=False):
    root = root.resolve()
    if root.is_relative_to(bench_v20.ROOT):
        raise ValueError("Utiliser un dossier neuf hors du dépôt")
    workers = {name: environment(device, name, threads=threads, small_first=small_first, cuda_stt=cuda_stt, cuda_fast=cuda_fast, audio_ahead=audio_ahead) for name in ("temoin", "candidat")}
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
    cli.add_argument("--threads", type=thread_profile, metavar="STT,LLM,TTS",
                     help="Budget expérimental identique pour les deux profils (défaut 6,6,3)")
    cli.add_argument("--small-first", action="store_true", help="Tester le premier décodage Small pour le français")
    cli.add_argument("--cuda-stt", action="store_true", help="Exiger CUDA natif pour Whisper et Qwen")
    cli.add_argument("--cuda-fast", action="store_true", help="Tester Flash Attention Qwen")
    cli.add_argument("--audio-ahead", action="store_true", help="Tester la synthèse privée anticipée, strict double CUDA")
    args = cli.parse_args()
    raise SystemExit(run(args.directory, args.device, bis=args.bis, threads=args.threads,
                         small_first=args.small_first, cuda_stt=args.cuda_stt, cuda_fast=args.cuda_fast, audio_ahead=args.audio_ahead))
