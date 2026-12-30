"""Comparer plusieurs réglages du même moteur sur une campagne appariée.

Un dossier contient temoin.json et un fichier par variante, éventuellement
complétés pour tous les profils par -extra.json et/ou -bis.json. Rediriger
--review-template vers avis.json, vérifier les avis et remplacer chaque
« pending » par « correct », « late » ou « wrong » selon le barème V18.
Le seuil global exige au moins une variante qualifiée, hors témoin.
"""

import argparse
import json
import re
from pathlib import Path
from statistics import mean

from scripts import score_v19
from scripts.score_v18 import CORE, GRADES, _check, _pairs

V19 = Path(__file__).resolve().parents[1] / "docs" / "v19"
REFERENCE = "temoin"


def _files(root):
    names = {p.stem for p in root.glob("*.json")} - {"avis", "bilan"}
    profiles = sorted(n for n in names if not n.endswith(("-bis", "-extra")))
    suffixes = [s for s in score_v19.SETS if REFERENCE + s in names]
    if (
        REFERENCE not in profiles
        or len(profiles) < 2
        or any(not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", n) for n in profiles)
        or names != {n + s for s in suffixes for n in profiles}
    ):
        raise ValueError("Il faut un témoin et des séries complètes pour chaque profil")
    return [REFERENCE] + [n for n in profiles if n != REFERENCE], suffixes


def _split(doc):
    # Seules les options annoncées comme traitement peuvent varier.
    fixed = doc["optimizations"].copy()
    flags = {
        key: fixed.pop(key)
        for key in sorted(fixed)
        if key in score_v19.FLAGS or key == "VOICE_V20_DIRECT"
    }
    threads = doc["threads"]
    if (
        any(k.startswith("VOICE_V20_") for k in fixed)
        or not set(score_v19.FLAGS).issubset(flags)
        or not set(flags.values()) <= {"0", "1"}
        or fixed.get("VOICE_V17_DRAFT") != "1"
        or fixed.get("VOICE_V17_PICO") != "1"
        or fixed.get("VOICE_WARM_PREFIXES") not in {"0", "1", "stock"}
        or any(fixed.get(k) not in {"0", "1"} for k in (
            "VOICE_QWEN_MMAP", "VOICE_QWEN_COMPACT", "VOICE_V11_ENDPOINT", "VOICE_PARTIALS"
        ))
        or threads.keys() != {"WHISPER_THREADS", "VOICE_LLM_THREADS", "MODEL_THREADS"}
        or any(not re.fullmatch(r"[1-9][0-9]*", v) for v in threads.values())
        or doc["input"] != "synthetic ff_siwis"
    ):
        raise ValueError("Options absentes, invalides ou prérequis manquants")
    backend = doc["backend"]
    if backend["profile"] != "qwen3:1.7b":
        raise ValueError("Le banc exige Qwen3 1,7B")
    for row in doc["runs"]:
        if row["voice"] != ("ff_amelie" if row["call"] % 2 else "fm_theo"):
            raise ValueError("Voix différente du protocole Chromium")
        if row.get("failed"):
            continue
        if row["source"] == "llm" and any(
            row["llm" + k.title()] != backend[k] for k in ("profile", "backend", "fallback")
        ):
            raise ValueError("Calcul du tour non confirmé")
        if type(row["pauseMs"]) is not int or row["pauseMs"] < 0:
            raise ValueError("Pause manquante ou invalide")
    return flags, dict(doc, optimizations=fixed)


def _collect(root):
    profiles, suffixes = _files(root)
    flags = {}
    settings = None
    samples = None
    form = {}
    rows = {name: [] for name in profiles}
    for suffix in suffixes:
        for name in profiles:
            label = name + suffix
            treatment, doc = _split(score_v19.read(root / (label + ".json")))
            if name == REFERENCE:
                ref = doc
                if "1" in treatment.values():
                    raise ValueError("Option expérimentale active sur le témoin")
            if (
                flags.setdefault(name, treatment) != treatment
                or treatment.keys() != flags[REFERENCE].keys()
            ):
                raise ValueError("Affectation des options incohérente")
            config = {k: v for k, v in doc.items() if k != "runs"}
            if settings is not None and settings != config:
                raise ValueError("Réglages fixes ou matériel différents")
            settings = config
            _, runs = _check(ref, doc, transfer=suffix == "-extra")
            if name == REFERENCE and suffix != "-extra":
                current = [(r["sha256"], r["voice"]) for r in runs]
                if samples is not None and samples != current:
                    raise ValueError("Corpus différent à la répétition")
                samples = current
            rows[name].extend(_pairs(runs, label, form))
    if len({tuple(f.items()) for f in flags.values()}) != len(profiles):
        raise ValueError("Plusieurs noms pour les mêmes options")
    return form, rows, flags, settings["backend"]


def review_form(root):
    form = _collect(root)[0]
    # Les avis V19 doivent eux-mêmes concorder avec les journaux V19.
    # L'empreinte V18 inclut le WAV, le dialogue précédent, la première
    # proposition et la réponse complète. Aucun rapprochement approximatif.
    score_v19.campaign(V19)
    for section in score_v19.read(V19 / "avis.json").values():
        for key, entry in section.items():
            if key in form:
                form[key]["verdict"] = entry["verdict"]
    return form


def _means(items):
    timed = [row for row, grade in items if row.get("source") == "llm" and grade != "failed"]

    def stage(end, start=None):
        if not timed:
            return None
        return round(mean(r[end] - (r[start] if start else 0) for r in timed), 1)

    return dict(sttMs=stage("sttMs"), replyMs=stage("replyMs", "sttMs"),
                audioMs=stage("onsetMs", "replyMs"))


def _reviewed(root):
    form, rows, flags, backend = _collect(root)
    reviews = score_v19.read(root / "avis.json")
    if not isinstance(reviews, dict) or reviews.keys() != form.keys():
        raise ValueError("Avis absents, étrangers ou périmés")
    for key, entry in reviews.items():
        if (
            not isinstance(entry, dict)
            or entry.keys() != form[key].keys()
            or entry["turns"] != form[key]["turns"]
            or entry["verdict"] not in GRADES
            or entry["verdict"] == "pending"
        ):
            raise ValueError("Avis absent, tour modifié ou verdict invalide")
    graded = {
        name: [(row, reviews[key]["verdict"] if key else grade)
               for row, grade, key in series]
        for name, series in rows.items()
    }
    return graded, flags, backend


def examples(root: Path, profiles=(REFERENCE, "direct")):
    """Extraire les 16 tours principaux après vérification de toute la campagne."""
    rows, _, _ = _reviewed(root)
    if (
        not isinstance(profiles, (list, tuple))
        or not profiles
        or any(not isinstance(name, str) or name not in rows for name in profiles)
        or len(set(profiles)) != len(profiles)
    ):
        raise ValueError("Sélection de profils absente, inconnue ou dupliquée")
    fields = ("recognized", "answer", "firstClause", "sttMs", "replyMs", "onsetMs")
    result = []
    for i, (reference, _) in enumerate(rows[REFERENCE][:len(CORE)]):
        variants = []
        for name in profiles:
            row, grade = rows[name][i]
            # Un échec peut encore porter une sortie partielle non confirmée.
            values = {k: None if grade == "failed" else row[k] for k in fields}
            variants.append(dict(profile=name, verdict=grade, **values))
        result.append(dict(question=reference["question"], voice=reference["voice"],
                           variants=variants))
    return result


def campaign(root):
    rows, flags, backend = _reviewed(root)
    reports = {}
    qualified = []
    for name, items in rows.items():
        result = score_v19.summarize(items, backend)
        result["meanStages"] = _means(items)
        preserved = all(
            old.get("source") != "llm" or new.get("source") == "llm"
            for (old, _), (new, _) in zip(rows[REFERENCE], items, strict=True)
        )
        reports[name] = result
        passed = (
            preserved
            and not reports[REFERENCE]["all"]["failed"]
            and not result["all"]["failed"]
            and result["all"]["targetMet"]
            and result["llm"]["targetMet"]
        )
        result.update(flags=flags[name], routesPreserved=preserved, require95Met=passed)
        if name != REFERENCE and passed:
            qualified.append(name)
    return dict(
        profiles=reports, qualified=qualified, require95Met=bool(qualified),
        physical=False, semanticsVerified=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path("docs/v20"))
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
