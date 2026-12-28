"""Recompute the latency budget on the complete, paired Chromium series."""

import argparse
import json
from pathlib import Path
from statistics import median

from scripts.score_free import summarize
from scripts.score_v8 import SOURCES, TRIALS, check_series, subset


def stages(rows):
    complete = [r for r in rows if not r.get("failed")]
    generated = [r for r in complete if r["source"] == "llm"]
    early = [r for r in complete if r["onsetMs"] < 800]

    def split(pop):
        if not pop:
            return None
        # These differences use just the browser clock. Native timings, queue
        # times and draft overlap live on another clock and must not be added.
        return {
            "lastInputToFinalMs": median(r["sttMs"] for r in pop),
            "finalToFirstClauseMs": median(r["replyMs"] - r["sttMs"] for r in pop),
            "firstClauseToOutputMs": median(r["onsetMs"] - r["replyMs"] for r in pop),
        }

    return {
        "all": summarize(rows),
        "sources": {
            name: subset([r for r in complete if r["source"] == name])
            for name in SOURCES
        },
        "allMedianIntervals": split(complete),
        "llmMedianIntervals": split(generated),
        "under800ExcludingClarifications": sum(
            r["source"] != "clarification" for r in early
        ),
        "missedBeforeFinal": sum(r["sttMs"] >= 800 for r in complete),
        "missedWhileGenerating": sum(
            r["sttMs"] < 800 <= r["replyMs"] for r in complete
        ),
        "missedWhileRendering": sum(
            r["replyMs"] < 800 <= r["onsetMs"] for r in complete
        ),
    }


def compare(reference, candidate):
    old = check_series(reference, True)
    new = check_series(candidate, True)
    if any(
        reference[k] != candidate[k] for k in ("input", "threads", "model", "browser")
    ):
        raise ValueError("incompatible setup")
    changes = []
    for i, (before, after) in enumerate(zip(old, new, strict=True), 1):
        if any(before[k] != after[k] for k in ("sha256", "voice", "question")):
            raise ValueError("different stimulus or voice")
        if (
            not before.get("failed")
            and not after.get("failed")
            and any(before[k] != after[k] for k in ("recognized", "source", "answer"))
        ):
            changes.append(i)
    prior, current = stages(old), stages(new)
    return {
        "reference": prior,
        "candidate": current,
        "changedTextOrSourceOnCompletePairs": changes,
        "require800Met": prior["all"]["confirmed"] == len(TRIALS)
        and current["under800ExcludingClarifications"] == len(TRIALS),
        "physical": False,
        "semanticsVerified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--require-800", action="store_true")
    args = parser.parse_args()
    try:
        table = compare(
            json.loads(args.reference.read_text(encoding="utf-8")),
            json.loads(args.candidate.read_text(encoding="utf-8")),
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(table, ensure_ascii=False, indent=2))
    if args.require_800 and not table["require800Met"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
