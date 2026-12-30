"""Install the optional, hash-locked Windows speech pack after explicit consent."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from engine.pc_audio import PACK, ROOT, library_for
from scripts.models import fetch


def _install_wheels(root, cuda):
    name = "requirements-pc-audio-cuda.txt" if cuda else "requirements-pc-audio.txt"
    mode = "cuda" if cuda else "cpu"
    final = root / ("pc-audio-" + mode)
    if final.exists():
        if library_for(root, mode) is None:
            raise RuntimeError("Répertoire audio existant non reconnu")
        return
    with tempfile.TemporaryDirectory(dir=root) as folder:
        stage = Path(folder) / "pack"
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "--no-input",
                "--disable-pip-version-check",
                "--no-cache-dir",
                "install",
                "--only-binary=:all:",
                "--no-deps",
                "--require-hashes",
                "--target",
                str(stage),
                "-r",
                str(root / name),
            ],
            check=True,
        )
        (stage / ".provider").write_text(mode, encoding="ascii")
        stage.rename(final)


def install(root, cuda=False):
    if (root / ".ollobu-owned").read_text(
        encoding="utf-8"
    ) != "Ollobu.Windows.VoiceAgent.v1":
        raise RuntimeError("Installation de l’agent requise")
    models = root / "models"
    if models.is_symlink() or models.is_junction():
        raise ValueError("Répertoire de modèles non autorisé")
    models.mkdir(exist_ok=True)
    for name in PACK:
        if (models / name).is_symlink():
            raise ValueError("Lien de fichier refusé")
        fetch(models, name, False)
    _install_wheels(root, cuda)
    with tempfile.TemporaryDirectory(dir=root) as folder:
        settings = Path(folder) / ".pc-audio"
        settings.write_text("cuda" if cuda else "cpu", encoding="ascii")
        os.replace(settings, root / ".pc-audio")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cuda", action="store_true", help="Essayer CUDA pour Kokoro")
    args = parser.parse_args()
    if (
        sys.platform != "win32"
        or sys.version_info[:2] != (3, 12)
        or sys.maxsize < 2**32
    ):
        raise SystemExit("Windows x64 et Python 3.12 sont requis")
    try:
        install(ROOT, args.cuda)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError):
        raise SystemExit(
            "Installation audio interrompue. Vérifier la connexion, les fichiers et les dépendances."
        ) from None
    print("Pack audio installé. Les moteurs seront vérifiés au démarrage de l’agent.")


if __name__ == "__main__":
    main()
