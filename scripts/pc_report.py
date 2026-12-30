"""Diagnostic local Ollama. Aucun microphone, compte, téléchargement ou serveur distant."""

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

import aiohttp

from engine.pc import DEADLINE
from engine.pc_compare import PROBES, compare
from engine.pc_ollama import SUPPORTED, manifest_digest

SCHEMA = "ollobu.pc.text.v1"
LIMIT = int(DEADLINE * 1_000_000)
MAX_BYTES = 32768
SCORES = {"exact": "exact", "équivalent": "equivalent", "non reconnu": "unrecognized"}
UNAVAILABLE = ("absent", "incompatible", "unavailable", "unconfirmed")


def _trial(index, probe, result):
    row = {"trial": index, "lang": probe.lang}
    if result is None:
        return dict(row, score="failed")
    score, first, total = result
    return dict(
        row, score=SCORES[score],
        firstTextUs=int(first * 1_000_000), completeUs=int(total * 1_000_000),
    )


def _summary(rows):
    complete = [row for row in rows if row["score"] != "failed"]
    accepted = [row for row in complete if row["score"] in ("exact", "equivalent")]

    def median(key):
        return statistics.median(row[key] for row in complete) if complete else None

    return {
        "attempts": len(rows),
        "confirmed": len(complete),
        "recognized": len(accepted),
        "recognizedBeforeDeadline": sum(row["completeUs"] < LIMIT for row in accepted),
        "medianFirstTextUs": median("firstTextUs"),
        "medianCompleteUs": median("completeUs"),
        "p95CompleteUs": max((row["completeUs"] for row in complete), default=None),
    }


def _entry(model, state, allocation, samples):
    if state in UNAVAILABLE:
        return {"model": model, "status": state}
    rows = [
        _trial(i, probe, sample)
        for i, (probe, sample) in enumerate(zip(PROBES, samples, strict=True), 1)
    ]
    size, vram = allocation
    return {
        "model": model, "status": "measured",
        "manifestSha256": manifest_digest(model),
        "ollamaPs": {"size": size, "size_vram": vram},
        "trials": rows, "summary": _summary(rows),
    }


def _document(models):
    return {
        "schema": SCHEMA, "source": "ollama-loopback", "measurement": "text-only",
        "audioMeasured": False, "deadlineUs": LIMIT, "models": models,
    }


def _canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def verify(doc):
    """Check exact allowlists and recompute aggregates. This is not attestation."""
    if not isinstance(doc, dict) or not isinstance(doc.get("models"), list):
        raise ValueError("Format invalide")
    models = doc["models"]
    if _canonical(_document(models)) != _canonical(doc):
        raise ValueError("En-tête incompatible")
    full = False
    for model, result in zip(SUPPORTED, models, strict=True):
        if not isinstance(result, dict):
            raise ValueError("Résultat invalide")
        status = result.get("status")
        if status in UNAVAILABLE and result == {"model": model, "status": status}:
            continue
        allocation = result.get("ollamaPs")
        rows = result.get("trials")
        if not isinstance(allocation, dict) or not isinstance(rows, list):
            raise ValueError("Mesures manquantes")
        size = allocation.get("size")
        if type(size) is not int or not 0 < size < 2**63:
            raise ValueError("Allocation invalide")
        checked = []
        for i, (probe, row) in enumerate(zip(PROBES, rows, strict=True), 1):
            if not isinstance(row, dict):
                raise ValueError("Essai invalide")
            base = {"trial": i, "lang": probe.lang, "score": row.get("score")}
            if base["score"] != "failed":
                first, total = row.get("firstTextUs"), row.get("completeUs")
                if (base["score"] not in SCORES.values()
                        or type(first) is not int or type(total) is not int
                        or not 0 <= first <= total < 2**63):
                    raise ValueError("Mesures incohérentes")
                base.update(firstTextUs=first, completeUs=total)
            checked.append(base)
        stats = _summary(checked)
        expected = {
            "model": model, "status": "measured",
            "manifestSha256": manifest_digest(model),
            "ollamaPs": {"size": size, "size_vram": size},
            "trials": checked, "summary": stats,
        }
        if _canonical(expected) != _canonical(result):
            raise ValueError("Bilan incohérent")
        full |= stats["confirmed"] == len(PROBES)
    return full


def _unique(items):
    values = dict(items)
    if len(values) != len(items):
        raise ValueError("Clé en double")
    return values


def read(stream):
    raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Taille du bilan")
    return json.loads(raw.decode("ascii"), object_pairs_hook=_unique)


async def measure():
    models = []

    def collect(model, state, allocation, samples):
        models.append(_entry(model, state, allocation, samples))

    async with aiohttp.ClientSession(
        cookie_jar=aiohttp.DummyCookieJar(), trust_env=False
    ) as local:
        await compare(local, collect=collect)
    return _document(models)


def save(doc):
    verify(doc)
    data = json.dumps(doc, allow_nan=False, indent=2).encode("ascii") + b"\n"
    if len(data) > MAX_BYTES:
        raise ValueError("Taille du bilan")
    if sys.platform == "win32":
        from scripts.pc_agent import user_directory

        root = user_directory()
    else:
        root = Path("data")
    root.mkdir(exist_ok=True, parents=True)
    suffix = time.strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(4).hex()
    dest = root / ("gpu-" + suffix + ".json")
    with dest.open("xb") as stream:
        stream.write(data)
    return dest.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Relire le JSON sur l'entrée standard")
    args = parser.parse_args()
    if args.verify:
        full = verify(read(sys.stdin.buffer))
        print("Structure et totaux cohérents. Origine du matériel non certifiée.")
    else:
        doc = asyncio.run(measure())
        full = verify(doc)
        name = save(doc)
        folder = r"%LOCALAPPDATA%\Ollobu\VoiceAgent" if sys.platform == "win32" else "data"
        print(f"Rapport de calcul du texte enregistré dans {folder}{os.sep}{name}")
    if not full:
        print("Aucune série complète avec résidence GPU confirmée par Ollama.")
        return 2
    print("Série complète. La qualité et le délai de la voix restent à vérifier.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, TypeError, RecursionError, RuntimeError, aiohttp.ClientError):
        print("Diagnostic impossible ou bilan invalide.", file=sys.stderr)
        sys.exit(1)
