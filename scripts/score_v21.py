"""Comparer le témoin et le candidat V21 sur 16 questions et 9 transferts.

Chaque variante a un fichier principal, un suffixe -extra et éventuellement
-bis pour la répétition du premier passage. Générer --review-template vers
avis.json, puis vérifier les verdicts correct, late ou wrong selon la V18.
Le seuil compte les échecs. Un échec avant identification du fournisseur est
aussi imputé au modèle par prudence. Le rendu Web Audio et la revue du texte
ne mesurent ni un haut-parleur réel ni le premier mot utile entendu.
"""

import argparse
import json
import re
from pathlib import Path
from statistics import median

from scripts import score_v18, score_v19, score_v20
from scripts.score_v19 import read

DOCS = Path(__file__).resolve().parents[1] / "docs"
DEFAULT = DOCS / "v21/mesures"
SIDES = ("temoin", "candidat")
SERIES = {"first": "", "transfer": "-extra", "repeat": "-bis"}


def _split(doc):
    # Reprendre les contrôles du banc V20, sans retirer les options historiques
    # de la configuration à comparer. Seuls les drapeaux V21 peuvent changer.
    score_v20._split(doc)
    if "speechRecognition" in doc or "VOICE_WHISPER_DEVICE" in doc["optimizations"]:
        speech = doc.get("speechRecognition")
        if (doc["optimizations"].get("VOICE_WHISPER_DEVICE") != "cuda"
                or doc["backend"].get("requested") != "cuda"
                or doc["backend"].get("backend") != "cuda"
                or not isinstance(speech, dict) or set(speech) != {"base", "small"}
                or any(not isinstance(v, dict) or set(v) != {"requested", "backend", "device"}
                       or v["requested"] != "cuda" or v["backend"] != "cuda"
                       or not isinstance(v["device"], str) or not re.fullmatch(r"CUDA[0-9]{1,3}", v["device"])
                       for v in speech.values())):
            raise ValueError("Provenance CUDA Whisper/Qwen non confirmée")
    if "VOICE_QWEN_CUDA_FAST" in doc["optimizations"] and (
            doc["optimizations"]["VOICE_QWEN_CUDA_FAST"] != "1"
            or doc["optimizations"].get("VOICE_WHISPER_DEVICE") != "cuda"):
        raise ValueError("Profil Flash Attention hors du banc CUDA strict")
    if "VOICE_V25_AUDIO_AHEAD" in doc["optimizations"] and (
            doc["optimizations"]["VOICE_V25_AUDIO_AHEAD"] != "1"
            or doc["optimizations"].get("VOICE_WHISPER_DEVICE") != "cuda"):
        raise ValueError("Audio anticipé hors du banc CUDA strict")
    if any("audioAheadUsed" in row and (
            type(row["audioAheadUsed"]) is not int or row["audioAheadUsed"] != 1
            or doc["optimizations"].get("VOICE_V25_AUDIO_AHEAD") != "1"
    ) for row in doc["runs"]):
        raise ValueError("Provenance audio anticipé incohérente")
    fixed = doc["optimizations"].copy()
    flags = {k: fixed.pop(k) for k in sorted(fixed) if k.startswith("VOICE_V21_")}
    if (
        flags.keys() != {"VOICE_V21_CALL"}
        or not set(flags.values()) <= {"0", "1"}
    ):
        raise ValueError("Options V21 absentes ou invalides")
    return flags, dict(doc, optimizations=fixed)


def _collect(root):
    profiles, suffixes = score_v20._files(root)
    if tuple(profiles) != SIDES or "-extra" not in suffixes:
        raise ValueError("Deux profils appariés avec les neuf questions de transfert sont requis")
    settings, samples = None, None
    flags, form, pairs = {}, {}, {}
    for series, suffix in SERIES.items():
        if suffix not in suffixes:
            continue
        docs = []
        for side in SIDES:
            treatment, doc = _split(read(root / (side + suffix + ".json")))
            if (
                flags.setdefault(side, treatment) != treatment
                or flags[SIDES[0]].keys() != treatment.keys()
                or ("1" in treatment.values()) != (side == "candidat")
            ):
                raise ValueError("Affectation des options V21 incohérente")
            config = {k: v for k, v in doc.items() if k != "runs"}
            if settings is not None and config != settings:
                raise ValueError("Matériel ou réglages différents")
            settings = config
            docs.append(doc)
        runs = score_v18._check(*docs, transfer=series == "transfer")
        if series != "transfer":
            current = [(r["sha256"], r["voice"]) for r in runs[0]]
            if samples is not None and samples != current:
                raise ValueError("Enregistrements modifiés à la répétition")
            samples = current
        pairs[series] = {
            side: list(score_v18._pairs(rows, side + suffix, form))
            for side, rows in zip(SIDES, runs, strict=True)
        }
    return form, pairs, flags, settings["backend"]


def review_form(root=DEFAULT):
    form = _collect(root)[0]
    # Les empreintes V18 incluent le WAV, le contexte du même appel, le texte
    # entendu et le début ET la fin de la réponse. Les avis divergent parfois
    # entre versions. En cas de conflit, imposer une nouvelle lecture.
    v19, v20 = DOCS / "v19", DOCS / "v20"
    score_v19.campaign(v19)
    score_v20.campaign(v20)
    prior = [*read(v19 / "avis.json").values(), read(v20 / "avis.json")]
    for key, entry in form.items():
        grades = {notes[key]["verdict"] for notes in prior if key in notes}
        if len(grades) == 1:
            entry["verdict"] = grades.pop()
    return form


def _reviewed(root):
    form, pairs, flags, backend = _collect(root)
    reviews = read(root / "avis.json")
    if not isinstance(reviews, dict) or reviews.keys() != form.keys():
        raise ValueError("Avis absents, étrangers ou périmés")
    for key, item in reviews.items():
        if (
            not isinstance(item, dict) or item.keys() != form[key].keys()
            or item["turns"] != form[key]["turns"]
            or item["verdict"] not in score_v18.GRADES or item["verdict"] == "pending"
        ):
            raise ValueError("Tour modifié ou avis non finalisé")
    graded = {}
    for name, group in pairs.items():
        graded[name] = {
            side: [(r, reviews[key]["verdict"] if key else grade) for r, grade, key in rows]
            for side, rows in group.items()
        }
    return graded, flags, backend


def _combine(series):
    return {side: [row for group in series.values() for row in group[side]] for side in SIDES}


def _profiles(rows, flags, backend):
    output = {}
    for side, items in rows.items():
        # Le fournisseur peut rester inconnu si la requête échoue avant le
        # premier segment. Ne jamais augmenter le taux LLM en l'excluant.
        scored = [
            (dict(r, source="llm") if g == "failed" and r.get("source") is None else r, g)
            for r, g in items
        ]
        output[side] = dict(
            score_v19.summarize(scored, backend),
            meanStages=score_v20._means(scored), flags=flags[side],
        )
    return output


def _comparison(rows):
    # Une variation de délai ne qualifie une amélioration que si la réponse
    # était utile des deux côtés. Les autres tours restent dans les taux.
    matched = list(zip(rows["temoin"], rows["candidat"], strict=True))
    deltas = [
        b["onsetMs"] - a["onsetMs"]
        for (a, ga), (b, gb) in matched if ga == gb == "correct"
    ]
    return dict(
        pairedUseful=len(deltas),
        medianDeltaMs=median(deltas) if deltas else None,
        faster=sum(d < 0 for d in deltas),
        slower=sum(d > 0 for d in deltas),
        gainedUseful=sum(a != "correct" and b == "correct" for (_, a), (_, b) in matched),
        lostUseful=sum(a == "correct" and b != "correct" for (_, a), (_, b) in matched),
    )


def budget(root=DEFAULT):
    """Compte chaque essai au premier seuil manqué, y compris les échecs."""
    series, _, _ = _reviewed(root)
    result = {}
    for side, rows in _combine(series).items():
        totals = dict(failed=0, stt=0, reply=0, audio=0, notUseful=0, usefulBelow800=0)
        for row, grade in rows:
            if grade == "failed":
                totals["failed"] += 1
                continue
            for event, stage in (("sttMs", "stt"), ("replyMs", "reply"), ("onsetMs", "audio")):
                if row[event] >= score_v18.BUDGET:
                    totals[stage] += 1
                    break
            else:
                totals["usefulBelow800" if grade == "correct" else "notUseful"] += 1
        result[side] = totals
    return result


def campaign(root=DEFAULT):
    series, flags, backend = _reviewed(root)
    rows = _combine(series)
    profiles = _profiles(rows, flags, backend)
    candidate = profiles["candidat"]
    preserved = all(
        a.get("source") != "llm" or b.get("source") == "llm"
        for (a, _), (b, _) in zip(rows["temoin"], rows["candidat"], strict=True)
    )
    complete = not any(p["all"]["failed"] for p in profiles.values())
    passed = complete and preserved and candidate["all"]["targetMet"] and candidate["llm"]["targetMet"]
    return dict(
        profiles=profiles,
        series={key: _profiles(group, flags, backend) for key, group in series.items()},
        comparison=_comparison(rows), routesPreserved=preserved,
        allRendered=complete, physical=False, semanticsVerified=False, require95Met=passed,
    )


def examples(root=DEFAULT, series="all"):
    """Une paire par tour. Masquer les réponses sans rendu final confirmé."""
    groups, _, _ = _reviewed(root)
    if series != "all" and series not in groups:
        raise ValueError("Série absente")
    rows = _combine(groups) if series == "all" else groups[series]
    fields = ("recognized", "answer", "firstClause", "sttMs", "replyMs", "onsetMs")
    pairs = []
    for i, (reference, _) in enumerate(rows["temoin"]):
        variants = []
        for name in SIDES:
            row, grade = rows[name][i]
            values = {k: None if grade == "failed" else row[k] for k in fields}
            variants.append(dict(profile=name, verdict=grade, **values))
        pairs.append(dict(question=reference["question"], voice=reference["voice"], variants=variants))
    return pairs


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", nargs="?", type=Path, default=DEFAULT)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--review-template", action="store_true")
    mode.add_argument("--require-95", action="store_true")
    mode.add_argument("--budget", action="store_true", help=budget.__doc__)
    args = cli.parse_args()
    try:
        command = review_form if args.review_template else budget if args.budget else campaign
        report = command(args.root)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(json.dumps({"error": "Données incompatibles", "require95Met": False}))
        raise SystemExit(1) from exc
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.require_95 and not report["require95Met"]:
        raise SystemExit(2)
