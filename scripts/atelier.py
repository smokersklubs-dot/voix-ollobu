"""Package the internal listening room. No model runtime or network required."""

import argparse
import base64
import hashlib
import json
import math
import os
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# This is an allowlist, not a discovery mechanism for user audio.
VOICES = {
    "ff_amelie": ("Amélie", "fr", "kitten"),
    "fm_theo": ("Théo", "fr", "kitten"),
    "af_heart": ("Heart", "en", "kokoro"),
    "zf_xiaobei": ("Xiaobei", "zh", "kokoro"),
}
FIELDS = {
    "voiceId",
    "name",
    "lang",
    "provider",
    "text",
    "file",
    "durationMs",
    "sampleRate",
    "rmsDbfs",
    "peakDbfs",
    "modelLicense",
    "sha256",
}
RATE = 24000
POLICY = (
    "default-src 'none'; connect-src 'none'; media-src blob: data:; "
    "img-src data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "base-uri 'none'; form-action 'none'"
)


def _check_path(path):
    for part in (path, *path.absolute().parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError(f"Lien interdit pour {path.name}")


def _read(path, limit):
    _check_path(path)
    if not path.is_file():
        raise ValueError(f"Fichier manquant ou irrégulier pour {path.name}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError(f"Taille incorrecte pour {path.name}")
    return data


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Clé JSON dupliquée")
    return result


def _clip(directory, voice, row):
    filename = f"{voice}.wav"
    if (
        not isinstance(row, dict)
        or row.keys() != FIELDS
        or row["voiceId"] != voice
        or row["file"] != filename
        or (row["name"], row["lang"], row["provider"]) != VOICES[voice]
        or row["modelLicense"] != "Apache-2.0"
        or not isinstance(row["text"], str)
        or not row["text"].strip()
        or len(row["text"]) > 240
        or row["sampleRate"] != RATE
        or type(row["durationMs"]) is not int
    ):
        raise ValueError(f"Fiche incorrecte pour {voice}")
    audio = _read(directory / filename, 44 + 20 * RATE)
    size = len(audio) - 44
    # The generator writes only this canonical PCM header. No arbitrary chunks,
    # metadata or opaque trailing bytes can be embedded in the portable file.
    if (
        size < 2 * RATE
        or size % 2
        or round(1000 * (size // 2) / RATE) != row["durationMs"]
        or hashlib.sha256(audio).hexdigest() != row["sha256"]
        or audio[:44]
        != struct.pack(
            "<4sI8sIHHIIHH4sI",
            b"RIFF",
            size + 36,
            b"WAVEfmt ",
            16,
            1,
            1,
            RATE,
            RATE * 2,
            2,
            16,
            b"data",
            size,
        )
    ):
        raise ValueError(f"WAV ou empreinte incorrecte pour {voice}")
    energy = peak = 0
    for (sample,) in struct.iter_unpack("<h", memoryview(audio)[44:]):
        energy += sample * sample
        peak = max(peak, abs(sample))
    rms = math.sqrt(energy / (size // 2)) / 32768
    if (
        not 0.003 < rms < peak / 32768 < 0.999
        or round(20 * math.log10(rms), 2) != row["rmsDbfs"]
        or round(20 * math.log10(peak / 32768), 2) != row["peakDbfs"]
    ):
        raise ValueError(f"Niveau incorrect pour {voice}")
    return {**row, "audio": base64.b64encode(audio).decode("ascii")}


def _dialogue(path):
    """Keep only numeric Qwen aggregates, never transcripts or individual trials."""
    data = json.loads(_read(path, 65536).decode("utf-8"), object_pairs_hook=_unique)
    if (
        not isinstance(data, dict)
        or type(data.get("passes")) is not int
        or data.get("passes") not in (1, 2)
        or data.get("physical") is not False
        or data.get("semanticsVerified") is not False
    ):
        raise ValueError("Bilan logiciel V17 attendu")
    result = {}
    for side in ("reference", "candidate"):
        try:
            row = data[side]["llm"]
            n, done, fast = row["attempts"], row["confirmed"], row["below800"]
            timings = {"p50Ms": row["p50Ms"], "p90Ms": row["p90Ms"]}
            for phase in ("lastInputToFinal", "finalToFirstClause", "firstClauseToOutput"):
                timings[phase] = row["phases"][phase]["p50Ms"]
        except (KeyError, TypeError) as exc:
            raise ValueError("Bilan Qwen V17 incomplet") from exc
        if (
            any(type(v) is not int for v in (n, done, fast))
            or not 0 <= fast <= done <= n <= 16 * data["passes"]
            or any(
                (type(v) not in (int, float) or not -300000 <= v <= 300000)
                if done else v is not None
                for v in timings.values()
            )
            or (done and not 0 < timings["p50Ms"] <= timings["p90Ms"])
        ):
            raise ValueError("Mesures Qwen V17 incohérentes")
        result[side] = {"attempts": n, "confirmed": done, "below800": fast, **timings}
    return result


def _quality_model(data, model_id, size=16):
    """Keep only the display metrics and known device labels."""
    try:
        backend, fallback = data["backend"], data["fallback"]
        row = data["all"]
        counts = {k: row[k] for k in (
            "attempts", "confirmed", "below800", "correct", "usefulBelow800",
            "pendingReview",
        )}
        median, p95 = row["p50Ms"], row["p95Ms"]
        done = counts["confirmed"]
        if (
            data["modelId"] != model_id
            or backend not in ("cpu", "cuda")
            or (fallback is not None and (
                backend != "cpu"
                or fallback not in ("cuda_unavailable", "cuda_load", "cuda_unverified")
            ))
            or any(type(n) is not int or n < 0 for n in counts.values())
            or counts["attempts"] != size
            or not counts["usefulBelow800"] <= counts["below800"] <= done <= size
            or not counts["usefulBelow800"] <= counts["correct"] <= done - counts["pendingReview"]
            or (not done and (median is not None or p95 is not None))
            or (done and (
                type(median) not in (int, float) or type(p95) not in (int, float)
                or not 0 < median <= p95 <= 300000
            ))
        ):
            raise ValueError("Mesures Qwen V18 incohérentes")
    except (KeyError, TypeError) as exc:
        raise ValueError("Bilan Qwen V18 incomplet") from exc
    subset = {}
    if "llm" in data:
        llm = data["llm"]
        n, useful = llm["attempts"], llm["usefulBelow800"]
        if (type(n) is not int or type(useful) is not int
                or not 0 <= useful <= n <= size or useful > counts["usefulBelow800"]):
            raise ValueError("Sous-ensemble Qwen incohérent")
        subset = {"llmCount": n, "llmUseful": useful}
    return {
        **subset, "modelId": model_id, "backend": backend, "fallback": fallback,
        **counts, "p50Ms": median, "p95Ms": p95,
    }


def _quality(medium, large, size=16):
    models = []
    for path, model_id in ((medium, "qwen3:1.7b"), (large, "qwen3:4b-instruct")):
        data = json.loads(_read(path, 65536).decode("utf-8"), object_pairs_hook=_unique)
        if (
            not isinstance(data, dict)
            or data.get("physical") is not False
            or data.get("semanticsVerified") is not False
        ):
            raise ValueError("Bilan logiciel V18 attendu")
        base = _quality_model(data.get("reference"), "qwen3:0.6b", size)
        if not models:
            models.append(base)
        elif models[0] != base:
            raise ValueError("Références V18 différentes")
        models.append(_quality_model(data.get("candidate"), model_id, size))
    return models


def _performance_group(row, limit=41):
    """Only numeric fields for one scope. Preserve failures in the denominator."""
    counts = {name: row[name] for name in (
        "attempts", "confirmed", "failed", "correct", "useful", "wrong", "clarifications",
        "incomplete", "pendingReview", "usefulBelow800", "below800",
    )}
    if any(type(n) is not int or not 0 <= n <= limit for n in counts.values()):
        raise ValueError("Nombre de tours invalide")
    attempts, done = counts["attempts"], counts["confirmed"]
    reviewed = counts["wrong"] + counts["correct"] + counts["pendingReview"]
    fast = counts["usefulBelow800"]
    times = {key: row[key] for key in ("p50Ms", "p95Ms")}
    if (
        done + counts["failed"] != attempts
        or reviewed + counts["clarifications"] + counts["incomplete"] != done
        or not fast <= counts["useful"] <= counts["correct"]
        or not fast <= counts["below800"] <= reviewed
        or counts["useful"] - fast > reviewed - counts["below800"]
        or row["targetMet"] is not (attempts > 0 and 100 * fast >= 95 * attempts)
        or (not done and any(t is not None for t in times.values()))
        or (done and (
            any(type(t) not in (float, int) for t in times.values())
            or not 0 < times["p50Ms"] <= times["p95Ms"] <= 300000
        ))
    ):
        raise ValueError("Résultats de latence incohérents")
    return {**counts, **times}


def _performance(path):
    """Keep the bundled comparison separate from files imported by the user."""
    report = json.loads(_read(path, 65536).decode("utf-8"), object_pairs_hook=_unique)
    result = {}
    try:
        if (
            report["physical"] is not False
            or report["semanticsVerified"] is not False
            or type(report["require95Met"]) is not bool
        ):
            raise ValueError("Comparatif V19 de laboratoire attendu")
        result["require95Met"] = report["require95Met"]
        for side in ("reference", "candidate"):
            row = report[side]
            model_id = row["modelId"]
            if model_id not in ("qwen3:0.6b", "qwen3:1.7b", "qwen3:4b-instruct"):
                raise ValueError("Modèle V19 inconnu")
            # This also validates the device and the CPU fallback code.
            _quality_model(row, model_id, size=41)
            total = _performance_group(row["all"])
            llm = _performance_group(row["llm"])
            stages = {k: row["stages"][k] for k in ("sttMs", "replyMs", "audioMs")}
            if (
                any(llm[k] > total[k] for k in llm if k not in ("p50Ms", "p95Ms"))
                or any(
                    (type(t) not in (float, int) or not minimum <= t <= 300000)
                    if llm["confirmed"] else t is not None
                    for minimum, t in zip((-300000, 0, 0), stages.values(), strict=True)
                )
            ):
                raise ValueError("Étapes Qwen V19 incohérentes")
            result[side] = {
                "modelId": model_id, "backend": row["backend"], "fallback": row["fallback"],
                "all": total, "llm": llm, "stages": stages,
            }
        if report["require95Met"] and not all(
            report["candidate"][group]["targetMet"] for group in ("all", "llm")
        ):
            raise ValueError("Objectif V19 non démontré")
    except (TypeError, KeyError) as exc:
        raise ValueError("Comparatif V19 incomplet") from exc
    return result


def _tuning(path, *, v21=False):
    """Only publish aggregate figures and fixed labels, never an arbitrary profile name."""
    names = {
        "temoin": "Témoin",
        "pause": "Fin de parole",
        "ecoute": "Écoute",
        "dialogue": "Dialogue",
        "ensemble": "V19 · Tous les réglages",
        "direct": "Réponse directe",
        "combine": "Réponse directe + écoute et pause",
    }
    version = "V21" if v21 else "V20"
    if v21:
        names = {"temoin": "Témoin", "candidat": "V21"}
    data = json.loads(_read(path, 131072).decode("utf-8"), object_pairs_hook=_unique)
    try:
        profiles = data["profiles"]
        if (
            data["physical"] is not False or data["semanticsVerified"] is not False
            or not isinstance(profiles, dict) or len(profiles) < 2
        ):
            raise ValueError(f"Comparatif {version} de laboratoire attendu")
        if v21 and profiles.keys() != names.keys():
            raise ValueError("Profils V21 incompatibles")
        base = profiles["temoin"]
        count = base["all"]["attempts"]
        if type(count) is not int or not 1 <= count <= 100000:
            raise ValueError(f"Nombre de tours {version} invalide")
        rows = []
        order = [key for key in names if key in profiles] + sorted(profiles.keys() - names.keys())
        for key in order:
            model = profiles[key]
            _quality_model(model, "qwen3:1.7b", size=count)
            total = _performance_group(model["all"], count)
            llm = _performance_group(model["llm"], count)
            if (
                any(model[k] != base[k] for k in ("backend", "fallback"))
                or any(llm[k] > total[k] for k in llm if k not in ("p50Ms", "p95Ms"))
                or total["pendingReview"]
            ):
                raise ValueError(f"Séries {version} incompatibles")
            rows.append({
                "name": names.get(key, f"Variante {len(rows) + 1}"),
                "all": total, "llm": llm,
            })
        if v21:
            candidate = profiles["candidat"]
            complete = all(not row["all"]["failed"] for row in rows)
            routes = data["routesPreserved"]
            passed = complete and routes and all(candidate[k]["targetMet"] for k in ("all", "llm"))
            if (
                type(routes) is not bool or data["allRendered"] is not complete
                or data["require95Met"] is not passed
            ):
                raise ValueError("Objectif V21 incohérent")
            return {
                "profiles": rows, "emotions": [], "require95Met": passed,
                "modelId": base["modelId"], "backend": base["backend"], "fallback": base["fallback"],
            }
        return {
            "modelId": base["modelId"], "backend": base["backend"],
            "fallback": base["fallback"], "rows": rows,
        }
    except (TypeError, KeyError) as exc:
        raise ValueError(f"Comparatif {version} incomplet") from exc


def bundle(directory: Path, bench: Path, *, with_replays=False, with_emotions=False) -> str:
    """Return bounded JSON safe inside the studio's application/json script."""
    index = json.loads(
        _read(directory / "index.json", 16384).decode("utf-8"),
        object_pairs_hook=_unique,
    )
    if not isinstance(index, dict) or index.keys() != VOICES.keys():
        raise ValueError("Quatre profils précis sont attendus")
    clips = [_clip(directory, name, index[name]) for name in VOICES]
    if len({c["sha256"] for c in clips}) != 4 or clips[0]["text"] != clips[1]["text"]:
        raise ValueError("Comparaison vocale incohérente")
    report = json.loads(_read(bench, 65536).decode("utf-8"), object_pairs_hook=_unique)
    if (
        not isinstance(report, dict)
        or report.get("physical") is not False
        or not isinstance(report.get("turns"), list)
    ):
        raise ValueError("Rapport du banc virtuel attendu")
    dataset = {"clips": clips, "bench": report}
    dialogue = bench.parent.parent / "v17/bilan.json"
    if dialogue.exists():
        dataset["dialogue"] = _dialogue(dialogue)
    v18 = bench.parent.parent / "v18"
    medium, large = v18 / "bilan-medium.json", v18 / "bilan-large.json"
    if medium.exists() and large.exists():
        dataset["quality"] = _quality(medium, large)
        campaign = v18 / "campagne.json"
        if campaign.exists():
            data = json.loads(_read(campaign, 65536).decode("utf-8"), object_pairs_hook=_unique)
            if (not isinstance(data, dict) or data.get("physical") is not False
                    or data.get("semanticsVerified") is not False or not isinstance(data.get("models"), list)):
                raise ValueError("Campagne V18 invalide")
            dataset["series"] = {"all": [
                _quality_model(entry, row["modelId"], 41)
                for entry, row in zip(data["models"], dataset["quality"], strict=True)
            ]}
            for part, size in (("repeat", 16), ("extra", 9)):
                dataset["series"][part] = _quality(
                    v18 / f"bilan-medium-{part}.json", v18 / f"bilan-large-{part}.json", size
                )
    performance = bench.parent.parent / "v19/bilan.json"
    if performance.exists():
        dataset["performance"] = _performance(performance)
    tuning = bench.parent.parent / "v20/bilan.json"
    if tuning.exists():
        dataset["tuning"] = _tuning(tuning)
    comparison = bench.parent.parent / "v21/mesures/bilan.json"
    if comparison.exists():
        dataset["v21"] = _tuning(comparison, v21=True)
    if with_emotions:
        if "v21" not in dataset:
            raise ValueError("Les écoutes émotionnelles nécessitent le bilan V21")
        from scripts.emotions_v21 import comparisons

        dataset["v21"]["emotions"] = comparisons()
    if with_replays:
        if with_replays == "v21":
            if comparison.resolve() != ROOT / "docs/v21/mesures/bilan.json" or "v21" not in dataset:
                raise ValueError("Les écoutes nécessitent le bilan V21 du dépôt")
        elif tuning.resolve() != ROOT / "docs/v20/bilan.json" or "tuning" not in dataset:
            raise ValueError("Les écoutes nécessitent le bilan V20 du dépôt")
        from scripts.atelier_replays import replays

        dataset["replays"] = replays(v21=with_replays == "v21")
    payload = json.dumps(dataset, separators=(",", ":"), allow_nan=False)
    return (
        payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    )


def _once(source, marker, value):
    if source.count(marker) != 1:
        raise ValueError(f"Marqueur absent ou ambigu dans l’atelier, {marker}")
    return source.replace(marker, value)


def portable(directory: Path, root: Path = ROOT, *, with_replays=False, with_emotions=False) -> str:
    def source(name):
        return _read(root / "demo" / name, 512 * 1024).decode("utf-8")

    page = source("atelier.html")
    css = source("atelier.css")
    module = _once(
        source("atelier.mjs"),
        "import { readReport, MAX_REPORT_BYTES } from './atelier-report.mjs';",
        "",
    )
    module = _once(
        module,
        "import { readGpuReport } from './atelier-gpu.mjs';",
        "",
    )
    module = "\n".join((source("atelier-report.mjs"), source("atelier-gpu.mjs"), module))
    if "</script" in module.lower() or "</style" in css.lower():
        raise ValueError("Source incompatible avec le format autonome")
    page = _once(
        page,
        "<head>",
        f'<head>\n<meta http-equiv="Content-Security-Policy" content="{POLICY}">',
    )
    page = _once(page, 'data-edition="studio"', 'data-edition="portable"')
    page = _once(
        page,
        '<link rel="stylesheet" href="/demo/atelier.css">',
        f"<style>{css}</style>",
    )
    page = _once(
        page,
        '<script type="module" src="/demo/atelier.mjs"></script>',
        f'<script type="module">{module}</script>',
    )
    payload = bundle(
        directory, root / "docs/v16/rendu.json",
        with_replays=with_replays, with_emotions=with_emotions,
    )
    return _once(page, "__DATASET__", payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    replay = parser.add_mutually_exclusive_group()
    replay.add_argument(
        "--replays-v21", dest="replays", action="store_const", const="v21", default=False,
        help="Resynthétiser localement les réponses témoin et V21 avec Kitten Pico",
    )
    replay.add_argument(
        "--replays", action="store_true",
        help="Resynthétiser localement les réponses témoin et V20 avec Kitten Pico",
    )
    parser.add_argument(
        "--emotions", action="store_true",
        help="Synthétiser les paires neutres et expressives de la V21",
    )
    args = parser.parse_args()
    _check_path(args.output)
    if args.output.suffix.lower() != ".html" or args.output.resolve().is_relative_to(
        ROOT
    ):
        parser.error("Choisir un nouveau fichier HTML privé hors du dépôt.")
    page = portable(args.directory, with_replays=args.replays, with_emotions=args.emotions)
    with open(
        args.output,
        "x",
        encoding="utf-8",
        opener=lambda p, flags: os.open(p, flags, 0o600),
    ) as file:
        file.write(page)


if __name__ == "__main__":
    main()
