"""Compare complete V7/V8 replay inputs and software onsets, without judging meaning."""

import argparse
import json
import re
from pathlib import Path

from scripts.score_free import summarize

SOURCES = ("llm", "arithmetic", "cldr", "clarification")
# Fixed V7 protocol. Even two identically truncated files must fail.
TRIALS = [(i, 1) for i in range(1, 13)] + [(13, i) for i in range(1, 5)]
TIMELINE = ("sttMs", "replyMs", "onsetMs", "lastActiveMs", "drainedMs")


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def check_series(doc, candidate):
    if (
        not isinstance(doc, dict)
        or doc.get("lowLatency") is not True
        or doc.get("quickFacts") is not False
        or doc.get("localTools", False) is not candidate
        or not all(nonempty(doc.get(k)) for k in ("input", "model", "browser"))
        or not isinstance(doc.get("threads"), dict)
        or not doc["threads"]
    ):
        raise ValueError("invalid configuration")
    rows = doc.get("runs")
    if not isinstance(rows, list) or len(rows) != len(TRIALS):
        raise ValueError("expected 12 single turns and 4 follow-up turns")
    for row, key in zip(rows, TRIALS, strict=True):
        if (
            not isinstance(row, dict)
            or type(row.get("call")) is not int
            or type(row.get("turn")) is not int
            or (row["call"], row["turn"]) != key
            or not all(nonempty(row.get(k)) for k in ("voice", "question", "sha256"))
            or not re.fullmatch("[0-9a-f]{64}", row["sha256"])
        ):
            raise ValueError("invalid or out-of-order input")
        if row.get("failed") is True:
            # Partial results can contain a first frame, even when playback failed.
            continue
        if (
            row.get("failed", False) is not False
            or row.get("notAttempted", False) is not False
            or not nonempty(row.get("recognized"))
            or not nonempty(row.get("answer"))
            or (candidate and row.get("source") not in SOURCES)
        ):
            raise ValueError("missing recognition, reply or valid source")
        times = [row.get(k) for k in TIMELINE]
        if any(type(x) is not int or x <= 0 for x in times) or times != sorted(times):
            raise ValueError("missing or inconsistent playback times")
    return rows


def subset(rows):
    if rows:
        return summarize(rows)
    return {
        "attempts": 0,
        "confirmed": 0,
        "below800": 0,
        "p50Ms": None,
        "p90Ms": None,
        "maxMs": None,
    }


def compare(reference, candidate):
    a = check_series(reference, False)
    b = check_series(candidate, True)
    if any(
        reference[k] != candidate[k] for k in ("input", "threads", "model", "browser")
    ):
        raise ValueError("different configuration")
    for old, new in zip(a, b, strict=True):
        if any(old[k] != new[k] for k in ("voice", "question", "sha256")):
            raise ValueError("different input")

    baseline, current = summarize(a), summarize(b)
    confirmed = [row for row in b if not row.get("failed")]
    by_source = {
        source: subset([r for r in confirmed if r["source"] == source])
        for source in SOURCES
    }
    answers = subset([r for r in confirmed if r["source"] != "clarification"])
    completed = baseline["confirmed"] == current["confirmed"] == len(TRIALS)
    return {
        "reference": {"all": baseline},
        "candidate": {"all": current, "bySource": by_source, "answers": answers},
        "completed": completed,
        "require800Met": completed and answers["below800"] == len(TRIALS),
        "physical": False,
        "semanticsVerified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument(
        "--require-800",
        action="store_true",
        help="Require all V8 software onsets below 800 ms, no failures or clarification",
    )
    args = parser.parse_args()
    try:
        result = compare(
            json.loads(args.reference.read_text(encoding="utf-8")),
            json.loads(args.candidate.read_text(encoding="utf-8")),
        )
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc), "require800Met": False}))
        raise SystemExit(1) from exc
    print(json.dumps(result, indent=2))
    if args.require_800 and not result["require800Met"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
