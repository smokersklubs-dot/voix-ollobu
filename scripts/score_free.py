"""Compare identical synthetic inputs. An audio onset cannot prove a useful answer."""

import argparse
import json
import math
import statistics
from pathlib import Path


def summarize(rows):
    if not rows:
        raise ValueError("empty series")
    starts = sorted(r["onsetMs"] for r in rows if not r.get("failed"))
    if any(type(x) is not int or x <= 0 for x in starts):
        raise ValueError("invalid onset")
    return {
        "attempts": len(rows),
        "confirmed": len(starts),
        "below800": sum(x < 800 for x in starts),
        "p50Ms": statistics.median(starts) if starts else None,
        "p90Ms": starts[math.ceil(0.9 * len(starts)) - 1] if starts else None,
        "maxMs": max(starts, default=None),
    }


def compare(a, b):
    if (
        a["lowLatency"] is not False
        or b["lowLatency"] is not True
        or any(a[k] != b[k] for k in ("input", "threads", "model", "browser"))
        or a["quickFacts"]
        or b["quickFacts"]
    ):
        raise ValueError("different configuration or shortcuts enabled")

    def identity(r):
        return r["call"], r["turn"], r["voice"], r["question"], r["sha256"]

    x, y = a["runs"], b["runs"]
    if len(x) != len(y) or any(
        identity(u) != identity(v) for u, v in zip(x, y, strict=True)
    ):
        raise ValueError("different inputs")
    pairs = [(r["call"], r["turn"]) for r in x]
    if len(set(pairs)) != len(pairs):
        raise ValueError("duplicate attempt")
    continued = {c for c, t in pairs if t > 1}

    def report(rows):
        return {
            "all": summarize(rows),
            "individual": summarize([r for r in rows if r["call"] not in continued]),
            "continuous": summarize([r for r in rows if r["call"] in continued]),
        }

    return {
        "reference": report(x),
        "candidate": report(y),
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
        help="Require every software onset strictly below 800 ms",
    )
    args = parser.parse_args()
    result = compare(
        json.loads(args.reference.read_text()), json.loads(args.candidate.read_text())
    )
    print(json.dumps(result, indent=2))
    score = result["candidate"]["all"]
    if args.require_800 and score["below800"] != score["attempts"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
