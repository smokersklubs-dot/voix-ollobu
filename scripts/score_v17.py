"""Comparer deux relectures Chromium du dialogue libre sur les mêmes entrées."""

import argparse
import json
import math
import re
from pathlib import Path
from statistics import median

from scripts.score_v8 import SOURCES, TIMELINE, TRIALS, nonempty

TRANSFER = [(i, 1) for i in range(1, 7)] + [(7, i) for i in range(1, 4)]
BUDGET = 800


def _validate(doc, trials):
    if (
        not isinstance(doc, dict)
        or doc.get("lowLatency") is not True
        or doc.get("quickFacts") is not False
        or type(doc.get("localTools")) is not bool
        or not all(nonempty(doc.get(k)) for k in ("input", "model", "browser"))
        or not isinstance(doc.get("threads"), dict)
        or not doc["threads"]
    ):
        raise ValueError("Configuration du banc absente ou incompatible")
    options = doc.get("optimizations", {})
    if not isinstance(options, dict) or not all(
        nonempty(k) and nonempty(v) for k, v in options.items()
    ):
        raise ValueError("Réglages expérimentaux illisibles")
    rows = doc.get("runs")
    if not isinstance(rows, list) or len(rows) != len(trials):
        raise ValueError(f"Série incorrecte, {len(trials)} tours attendus")
    for row, key in zip(rows, trials, strict=True):
        if (
            not isinstance(row, dict)
            or type(row.get("call")) is not int
            or type(row.get("turn")) is not int
            or (row["call"], row["turn"]) != key
            or not all(nonempty(row.get(k)) for k in ("question", "voice", "sha256"))
            or not re.fullmatch("[0-9a-f]{64}", row["sha256"])
            or type(row.get("failed", False)) is not bool
            or type(row.get("notAttempted", False)) is not bool
        ):
            raise ValueError(f"Entrée invalide ou hors séquence au tour {key}")
        if row.get("failed"):
            # Un échec peut encore contenir une mesure partielle de sortie.
            continue
        times = [row.get(k) for k in TIMELINE]
        # Le scénario historique n'écrit drainedMs qu'après renderConfirmed.
        # Une transcription anticipée peut précéder la dernière activité micro.
        if (
            row.get("notAttempted")
            or row.get("renderConfirmed", True) is not True
            or not nonempty(row.get("recognized"))
            or not nonempty(row.get("answer"))
            or row.get("source") not in SOURCES
            or any(type(t) is not int for t in times)
            or times != sorted(times)
            or row["onsetMs"] <= 0
        ):
            raise ValueError(f"Réponse ou rendu non vérifiable au tour {key}")
    return rows, options


def _stats(values):
    ordered = sorted(values)
    return {
        "p50Ms": median(ordered) if ordered else None,
        "p90Ms": ordered[math.ceil(0.9 * len(ordered)) - 1] if ordered else None,
        "maxMs": ordered[-1] if ordered else None,
    }


def _summary(rows):
    done = [r for r in rows if not r.get("failed")]
    answers = [r for r in done if r["source"] != "clarification"]
    # Une seule horloge, celle du navigateur. Les temps de calcul du serveur
    # (dont les traitements en parallèle) ne s'additionnent pas à ces durées.
    return {
        "attempts": len(rows),
        "confirmed": len(done),
        "failed": len(rows) - len(done),
        "clarifications": len(done) - len(answers),
        "below800": sum(r["onsetMs"] < BUDGET for r in answers),
        **_stats(r["onsetMs"] for r in done),
        "phases": {
            "lastInputToFinal": _stats(r["sttMs"] for r in done),
            "finalToFirstClause": _stats(r["replyMs"] - r["sttMs"] for r in done),
            "firstClauseToOutput": _stats(r["onsetMs"] - r["replyMs"] for r in done),
        },
        "missedBeforeFinal": sum(r["sttMs"] >= BUDGET for r in answers),
        "missedWhileGenerating": sum(
            r["sttMs"] < BUDGET <= r["replyMs"] for r in answers
        ),
        "missedWhileRendering": sum(
            r["replyMs"] < BUDGET <= r["onsetMs"] for r in answers
        ),
    }


def _report(rows):
    return {
        "all": _summary(rows),
        "llm": _summary([r for r in rows if r.get("source") == "llm"]),
    }


def compare(reference, candidate, *, transfer=False, repeat=None):
    """Les écarts appariés sont calculés dans le sens candidat moins témoin."""
    trials = TRANSFER if transfer else TRIALS
    old, before = _validate(reference, trials)
    new, after = _validate(candidate, trials)
    if any(
        reference[k] != candidate[k]
        for k in ("input", "threads", "model", "browser", "localTools")
    ):
        raise ValueError("Conditions différentes entre le témoin et le candidat")
    for key in before.keys() | after.keys():
        if key.startswith("VOICE_V17_"):
            if before.get(key, "0") != "0":
                raise ValueError(f"Option expérimentale active sur le témoin {key}")
        elif before.get(key) != after.get(key):
            raise ValueError(f"Réglage différent hors expérience V17, {key}")

    passes = 1
    if repeat is not None:
        # Pool individual turns instead of taking the median of two medians.
        second_old, second_new = repeat
        for first, second in ((reference, second_old), (candidate, second_new)):
            later, settings = _validate(second, trials)
            if second["runs"] == first["runs"] or any(
                first[k] != second[k]
                for k in ("input", "threads", "model", "browser", "localTools")
            ):
                raise ValueError("Série répétée identique ou conditions modifiées")
            initial = first.get("optimizations", {})
            for option in settings.keys() | initial.keys():
                default = "0" if option.startswith("VOICE_V17_") else None
                if settings.get(option, default) != initial.get(option, default):
                    raise ValueError("Réglages modifiés à la répétition")
            for r, s in zip(first["runs"], later, strict=True):
                if any(r[k] != s[k] for k in ("voice", "question", "sha256")):
                    raise ValueError("Corpus modifié à la répétition")
        old = old + second_old["runs"]
        new = new + second_new["runs"]
        passes = 2

    changes = {k: [] for k in ("recognized", "source", "answer")}
    deltas = []
    for i, (a, b) in enumerate(zip(old, new, strict=True), 1):
        if any(a[k] != b[k] for k in ("voice", "question", "sha256")):
            raise ValueError(f"Voix ou entrée différente au tour {i}")
        if a.get("failed") or b.get("failed"):
            continue
        for field in changes:
            if a[field] != b[field]:
                changes[field].append(i)
        if a["source"] == "llm" and all(a[k] == b[k] for k in changes):
            deltas.append(b["onsetMs"] - a["onsetMs"])

    prior, current = _report(old), _report(new)
    return {
        "passes": passes,
        "reference": prior,
        "candidate": current,
        "changedTextOrSourceOnCompletePairs": sorted(set().union(*changes.values())),
        "changedByField": changes,
        "sameTextLlmOnsetDelta": {"pairs": len(deltas), **_stats(deltas)},
        "require800Met": prior["all"]["confirmed"] == len(old)
        and current["all"]["below800"] == len(old)
        and current["llm"]["confirmed"] > 0
        and all(
            a.get("source") != "llm" or b.get("source") == "llm"
            for a, b in zip(old, new, strict=True)
        ),
        "physical": False,
        "semanticsVerified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument(
        "--repeat", type=Path, nargs=2, metavar=("TEMOIN", "CANDIDAT"),
        help="Deuxième paire indépendante sur les mêmes questions"
    )
    parser.add_argument("--transfer", action="store_true", help="Série de 9 tours")
    parser.add_argument(
        "--require-800",
        action="store_true",
        help="Exiger chaque rendu sous 800 ms sans échec ni clarification",
    )
    args = parser.parse_args()
    try:
        result = compare(
            json.loads(args.reference.read_text(encoding="utf-8")),
            json.loads(args.candidate.read_text(encoding="utf-8")),
            transfer=args.transfer,
            repeat=(
                [json.loads(p.read_text(encoding="utf-8")) for p in args.repeat]
                if args.repeat else None
            ),
        )
    except (OSError, ValueError) as exc:
        error = {"error": str(exc), "require800Met": False}
        print(json.dumps(error, ensure_ascii=False))
        raise SystemExit(1) from exc
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.require_800 and not result["require800Met"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
