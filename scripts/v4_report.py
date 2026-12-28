"""Recompute the VOIX-13/14/15 comparison from synthetic browser evidence."""

import argparse
import json
from pathlib import Path
from statistics import median


def summarize(folder):
    def read(name):
        return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))

    series = (
        [read("reference-v3" + suffix) for suffix in ("", "-2", "-3")],
        [read(f"serie-{i}") for i in range(1, 4)],
    )
    inputs = set()
    result = {}
    for version, reports in zip(("v3", "v4"), series, strict=True):
        calls = [
            next(r for r in report["runs"] if r["lang"] == "fr")
            for report in reports
        ]
        for row in calls:
            inputs.add((row["chromium"], row["input"], row["style"]))
        overlaps = [report["overlap"] for report in reports]
        if any(o["lateEvents"] or not o["secondTurnDrained"] for o in overlaps):
            raise ValueError(f"{version} interruption failed")
        result[version] = {
            field: median(r["call_" + field] for r in calls)
            for field in (
                "sttMs", "firstTokenMs", "firstReplyMs", "firstAudioMs",
                "signalMs", "inputToSignalMs",
            )
        }
        result[version]["replyToAudioMs"] = median(
            r["call_firstAudioMs"] - r["call_firstReplyMs"] for r in calls
        )
        result[version]["bargeInMs"] = median(o["bargeInAfterOnsetMs"] for o in overlaps)
    if len(inputs) != 1:
        raise ValueError("Check browser, prompt and style before comparing runs")
    result["gainPct"] = round(
        100 * (1 - result["v4"]["inputToSignalMs"] / result["v3"]["inputToSignalMs"]), 1
    )
    trials = read("duplex-delay")
    pauses = []
    acks = []
    if len(trials) != 3:
        raise ValueError("Expected three pairs")
    for trial in trials:
        off, on = trial["runs"]
        if trial["ackDelayMs"] != 320 or off["localBargeIn"] or not on["localBargeIn"]:
            raise ValueError("Unexpected delay or control group")
        if (
            not on["secondPlayed"] or on["lateBefore"] or on["lateAfter"]
            or on["maxOutputRmsFrom110msToConfirmation"] or on["firstOutputAfterCut"]
        ):
            raise ValueError("Stale text, audio leak or missing second turn")
        pauses.append(on["pauseAfterFirstInputEventMs"])
        acks.append(on["confirmationAfterFirstInputEventMs"])
    result["delayed"] = {"pauseMs": median(pauses), "confirmationMs": median(acks)}
    voices = read("kitten")["voices"]
    result["distinctWav"] = len({v["sha256"] for v in voices})
    if (
        len(voices) != 15 or len({v["voice"] for v in voices}) != 15
        or result["distinctWav"] != 15
    ):
        raise ValueError("Inconsistent voice list")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=Path("docs/v4"))
    print(json.dumps(summarize(parser.parse_args().folder), indent=2))
