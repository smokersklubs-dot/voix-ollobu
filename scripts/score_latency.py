"""Score matched read-only trials only. A wrong answer never earns a fast turn."""

import argparse
import json
from pathlib import Path
from statistics import median


def score(paths):
    buckets = {False: [], True: []}
    for path in paths:
        doc = json.loads(path.read_text())
        if doc.get("input") != "synthetic" or len(doc.get("sha256", "")) != 64:
            raise ValueError(f"{path} lacks input provenance")
        pairs = {}
        for row in doc["runs"]:
            pair = pairs.setdefault(row["pair"], {})
            flag = row["short"]
            if type(flag) is not bool or flag in pair:
                raise ValueError(f"{path} duplicate trial")
            pair[flag] = row
            if row["voice"] not in ("ff_amelie", "fm_theo") or not (
                0
                < row["sttMs"]
                <= row["replyMs"]
                <= row["onsetMs"]
                <= row["lastActiveMs"]
                <= row["drainedMs"]
            ):
                raise ValueError(f"{path} invalid measurement")
            buckets[flag].append(row)
        if not pairs or any(
            len(p) != 2 or p[True]["voice"] != p[False]["voice"] for p in pairs.values()
        ):
            raise ValueError(f"{path} missing or mismatched A/B")
    report = {}
    for flag, rows in buckets.items():
        valid = [
            r
            for r in rows
            if r["correct"] is True
            and r["answer"] == ("Prête." if r["voice"] == "ff_amelie" else "Expédiée.")
        ]

        def med(field):
            return median(row[field] for row in valid) if valid else None

        report["short" if flag else "reference"] = {
            "n": len(rows),
            "correct": len(valid),
            "correctOnsetBelow800": sum(r["onsetMs"] < 800 for r in valid),
            "lastActiveBelow800": sum(r["lastActiveMs"] < 800 for r in valid),
            "onsetRangeMs": [
                min(r["onsetMs"] for r in valid),
                max(r["onsetMs"] for r in valid),
            ]
            if valid
            else None,
            "medians": {
                field: med(field)
                for field in (
                    "sttMs",
                    "replyMs",
                    "signalMs",
                    "onsetMs",
                    "lastActiveMs",
                    "drainedMs",
                )
            },
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--require-all", action="store_true")
    args = parser.parse_args()
    result = score(args.reports)
    print(json.dumps(result, indent=2))
    if (
        args.require_all
        and result["short"]["correctOnsetBelow800"] != result["short"]["n"]
    ):
        raise SystemExit(2)
