"""Contrôle complémentaire en français, distinct du comparatif chronométré."""

import argparse
import asyncio
import os
from pathlib import Path
from unittest.mock import patch

from scripts.bench_v21 import environment

# No order database or action tools are connected to the studio.
SINGLE = (
    "À quoi sert un prototype ?",
    "Donne une idée pour emballer une bougie.",
    "Explique la différence entre le carton et le papier.",
    "Comment protéger une bouteille pendant le transport ?",
    "Ma commande est-elle partie ?",
    "Propose une phrase pour remercier un client.",
)
DIALOGUE = (
    "Quelle est la capitale du Mexique ?",
    "Et celle de la Grèce ?",
    "Quelle langue parle-t-on dans ce pays ?",
    "Suggère une recette locale.",
)


def main(root, device):
    # CI verifies the published questions before installing browser tooling.
    from tests.browser_free import generate, run

    if root.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Utiliser un nouveau dossier hors du dépôt")
    root.mkdir(mode=0o700, exist_ok=False)
    with patch.dict(os.environ, environment("cpu", "temoin"), clear=True):
        asyncio.run(generate(root, SINGLE, DIALOGUE))
    with patch.dict(os.environ, environment(device, "candidat"), clear=True):
        os.environ["DIALOGUE_REPORT"] = str(root / "terrain.json")
        asyncio.run(run(root, SINGLE, DIALOGUE))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--device", choices=("auto-llm", "cpu", "cuda-llm"), default="auto-llm")
    args = cli.parse_args()
    main(args.directory, args.device)
