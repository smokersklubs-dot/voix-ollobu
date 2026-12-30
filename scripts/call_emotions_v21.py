"""Rejouer les quatre contextes français avec le SDK et les vrais modèles locaux."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch

from scripts.bench_v21 import environment
from scripts.emotion_context_v21 import CASES


def main(root, device):
    from tests.browser_free import generate, run

    if root.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Utiliser un dossier neuf hors du dépôt")
    root.mkdir(mode=0o700, exist_ok=False)
    report = root / "appels-emotions.json"
    corpus = tuple(text for text, _ in CASES)
    with patch.dict(os.environ, environment("cpu", "temoin"), clear=True):
        asyncio.run(generate(root, corpus, ()))
    with patch.dict(os.environ, environment(device, "candidat"), clear=True):
        os.environ["DIALOGUE_REPORT"] = str(report)
        asyncio.run(run(root, corpus, (), expressive=True))
    data = json.loads(report.read_text(encoding="utf-8"))
    mismatches = []
    for row, (_, expected) in zip(data["runs"], CASES, strict=True):
        styles = row.get("styles", [])
        if not (row.get("renderConfirmed") and row.get("complete") and styles
                and all(style == expected for style in styles)):
            mismatches.append(row["call"])
    print("Appels à examiner", mismatches)
    return 2 if mismatches else 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--device", choices=("auto-llm", "cpu", "cuda-llm"), default="auto-llm")
    args = cli.parse_args()
    raise SystemExit(main(args.directory, args.device))
