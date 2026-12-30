"""Rejouer les avis V18 sur des paires V19, sans inférence ni données utilisateur."""

import argparse
import json
from pathlib import Path
from statistics import median

from scripts.score_v18 import _check, _summary, compare

FLAGS = ("VOICE_V19_TURN", "VOICE_V19_ASR", "VOICE_V19_DIALOGUE")
SETS = ("", "-bis", "-extra")
SIDES = ("reference", "candidate")


def read(path):
    def unique(pairs):
        result = dict(pairs)
        if len(pairs) != len(result):
            raise ValueError("Clé JSON répétée")
        return result

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def normalize(doc, trial):
    # Check treatment assignment before comparing every other parameter in V18.
    flags = doc["optimizations"].copy()
    for flag in FLAGS:
        if flags.pop(flag, None) != ("1" if trial else "0"):
            raise ValueError("Groupe V19 incohérent")
    if flags.get("VOICE_V17_DRAFT") != "1" or flags.get("VOICE_V17_PICO") != "1":
        raise ValueError("Prérequis de la comparaison absents")
    backend = doc["backend"]
    if backend["profile"] != "qwen3:1.7b":
        raise ValueError("Le profil de dialogue V19 exige Qwen3 1,7B")
    for row in doc["runs"]:
        if row.get("failed"):
            continue
        if row["source"] == "llm":
            for key in ("profile", "backend", "fallback"):
                if row["llm" + key.title()] != backend[key]:
                    raise ValueError("Calcul du tour non confirmé")
        if type(row["pauseMs"]) is not int or row["pauseMs"] < 0:
            raise ValueError("Pause manquante ou invalide")
    return dict(doc, optimizations=flags)


def pairs(root):
    settings = None
    samples = None
    for suffix in SETS:
        ref, run = (
            normalize(read(root / (name + suffix + ".json")), i)
            for i, name in enumerate(("temoin", "essai"))
        )
        transfer = suffix == "-extra"
        _check(ref, run, transfer)
        for doc in (ref, run):
            config = {k: v for k, v in doc.items() if k != "runs"}
            if settings is not None and config != settings:
                raise ValueError("Réglages ou matériel modifiés entre deux essais")
            settings = config
        if not transfer:
            current = [(r["sha256"], r["voice"]) for r in ref["runs"]]
            if samples is not None and samples != current:
                raise ValueError("Entrées différentes à la répétition")
            samples = current
        yield suffix or "-principal", ref, run, transfer


def review_form(root):
    return {
        label: compare(ref, run, transfer=extra, template=True)
        for label, ref, run, extra in pairs(root)
    }


def summarize(items, device):
    free = [(r, g) for r, g in items if r.get("source") == "llm"]
    timings = [r for r, g in free if g != "failed"]

    def stage(end, start=None):
        if not timings:
            return None
        return median(r[end] - (r[start] if start else 0) for r in timings)

    return {
        "modelId": device["profile"], "backend": device["backend"], "fallback": device["fallback"],
        "all": _summary(items), "llm": _summary(free),
        "stages": {
            "sttMs": stage("sttMs"),
            "replyMs": stage("replyMs", "sttMs"),
            "audioMs": stage("onsetMs", "replyMs"),
        },
    }


def campaign(root):
    notes = read(root / "avis.json")
    if set(notes) != {"-principal", "-bis", "-extra"}:
        raise ValueError("Les trois séries doivent avoir une revue")
    results = {side: [] for side in SIDES}
    prior = {}
    keep_routes = True
    for label, ref, run, extra in pairs(root):
        reviews = notes[label]
        result = compare(ref, run, transfer=extra, reviews=reviews)
        for key, entry in reviews.items():
            verdict = entry["verdict"]
            if verdict == "pending" or prior.setdefault(key, verdict) != verdict:
                raise ValueError("Avis absents ou contradictoires")
        for side, doc in zip(SIDES, (ref, run), strict=True):
            results[side].extend(zip(doc["runs"], result[side]["verdicts"], strict=True))
        for before, after in zip(ref["runs"], run["runs"], strict=True):
            if before.get("source") == "llm" and after.get("source") != "llm":
                keep_routes = False
    report = {side: summarize(items, ref["backend"]) for side, items in results.items()}
    candidate = report["candidate"]
    passed = (
        keep_routes
        and not report["reference"]["all"]["failed"]
        and not candidate["all"]["failed"]
        and candidate["all"]["targetMet"]
        and candidate["llm"]["targetMet"]
    )
    return dict(report, physical=False, semanticsVerified=False, require95Met=passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path("docs/v19"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review-template", action="store_true")
    mode.add_argument("--require-95", action="store_true")
    args = parser.parse_args()
    try:
        report = review_form(args.root) if args.review_template else campaign(args.root)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(json.dumps({"error": "Données incompatibles", "require95Met": False}))
        raise SystemExit(1) from exc
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.require_95 and not report["require95Met"]:
        raise SystemExit(2)
