"""Audit installed model vectors without exporting weights or voices."""

import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import numpy as np

from engine import catalogue, kitten, world


def audit(base):
    world.preflight(base)
    kokoro = base / "voices-v1.0.bin"
    active = catalogue.installed(kokoro)
    results = []
    for row in sorted(active, key=lambda row: row["id"]):
        if row["kind"] != "native":
            continue
        uid = row["id"]
        pack = "kokoro"
        asset = kokoro
        if uid in world.KIT:
            pack = world.MINI
            asset = world.root(base) / pack / ("voices_" + row["lang"] + ".npz")
        if uid in kitten.KITTEN_FR:
            pack = "kitten-tts-2-" + row["pack"]
            asset = base / "kitten-fr" / row["pack"] / "voices_fr.npz"
            kitten.checked_bytes(asset.parent, row["pack"], asset.name)
        (key,) = row["sources"]
        with np.load(asset, allow_pickle=False) as archive:
            x = archive[key]
            if not np.isfinite(x).all() or not np.any(x):
                raise ValueError("Invalid voice vector")
            digest = hashlib.sha256(x.astype("<f4").tobytes()).hexdigest()
        results.append(
            {
                "id": uid,
                "pack": pack,
                "lang": row["lang"],
                "source": key,
                "tensorSha256": digest,
            }
        )
    return {
        "scope": "Native model rows only, SHA-256 of C-order little-endian float32. Not a speaker identification.",
        "native": len(results),
        "languages": dict(sorted(Counter(r["lang"] for r in results).items())),
        "uniqueTensorHashes": len({r["tensorSha256"] for r in results}),
        "sourceLabels": len({r["source"] for r in results}),
        "items": results,
    }


if __name__ == "__main__":
    report = audit(Path(os.getenv("MODEL_DIR", "models")))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if report["uniqueTensorHashes"] <= 100:
        raise SystemExit(2)
