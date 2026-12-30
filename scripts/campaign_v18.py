"""Recompute the 41-turn comparison from reviewed runs, without averaging percentiles."""

import argparse
import json
from pathlib import Path

from scripts.score_v18 import _summary, compare

MODELS = {"base": "qwen3:0.6b", "medium": "qwen3:1.7b", "large": "qwen3:4b-instruct"}


def campaign(root):
    def read(name):
        return json.loads((root / (name + ".json")).read_text(encoding="utf-8"))

    totals = {model: [] for model in MODELS}
    devices, notes = {}, {}
    setup = None
    original = {}
    for suffix in ("", "-repeat", "-extra"):
        series = {model: read(model + suffix) for model in MODELS}
        for model, report in series.items():
            settings = [report[k] for k in ("input", "browser", "optimizations", "threads", "localTools")]
            if setup is None:
                setup = settings
            if settings != setup or report["backend"]["profile"] != MODELS[model]:
                raise ValueError("Changement de configuration")
            if devices.setdefault(model, report["backend"]) != report["backend"]:
                raise ValueError("Changement de matériel en cours de campagne")
            rows = report["runs"]
            if suffix == "":
                original[model] = rows
            if suffix == "-repeat":
                for old, row in zip(original[model], rows, strict=True):
                    if any(row[k] != old[k] for k in ("question", "sha256", "voice")):
                        raise ValueError("Stimulus différent au second passage")
                    if not row.get("failed") and row["source"] == "llm":
                        for key in ("profile", "backend", "fallback"):
                            if row["llm" + key.title()] != devices[model][key]:
                                raise ValueError("Chemin de calcul non confirmé au rendu")
        for model in ("medium", "large"):
            reviews = read("notes-" + model + suffix)
            for key, entry in reviews.items():
                verdict = entry["verdict"]
                if notes.setdefault(key, verdict) != verdict or verdict == "pending":
                    raise ValueError("Évaluation incomplète ou contradictoire")
            result = compare(series["base"], series[model], transfer=suffix == "-extra", reviews=reviews)
            if result != read("bilan-" + model + suffix):
                raise ValueError("Bilan à recalculer")
            if model == "medium":
                totals["base"].extend(zip(series["base"]["runs"], result["reference"]["verdicts"], strict=True))
            totals[model].extend(zip(series[model]["runs"], result["candidate"]["verdicts"], strict=True))

    output = {"physical": False, "semanticsVerified": False, "models": []}
    for model, items in totals.items():
        data = devices[model]
        full = _summary(items)
        llm = _summary([(r, grade) for r, grade in items if r.get("source") == "llm"])
        # A faster tool must not conceal a regression on free conversation.
        same_route = all(
            old.get("source") != "llm" or new.get("source") == "llm"
            for (old, _), (new, _) in zip(totals["base"], items, strict=True)
        )
        output["models"].append({
            "modelId": data["profile"], "backend": data["backend"], "fallback": data["fallback"],
            "all": full, "llm": llm,
            "require95Met": full["targetMet"] and llm["targetMet"] and same_route
            and full["confirmed"] == len(items),
        })
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path("docs/v18"))
    parser.add_argument("--require-95", choices=MODELS)
    args = parser.parse_args()
    result = campaign(args.root)
    print(json.dumps(result, indent=2))
    if args.require_95:
        index = list(MODELS).index(args.require_95)
        if not result["models"][index]["require95Met"]:
            raise SystemExit(2)
