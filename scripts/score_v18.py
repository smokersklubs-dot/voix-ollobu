"""Comparer le rendu et le contenu du premier segment de deux relectures.

--review-template imprime les paires à examiner dans les relevés sources.
Modifier uniquement verdict, puis passer le fichier à --reviews. « correct »
demande une transcription fidèle au sens, une réponse juste dans le contexte
et une première proposition déjà informative. « late » indique une réponse
juste avec une entrée en matière insuffisante. « wrong » couvre une mauvaise
réponse ou une erreur de compréhension. « pending » reste hors des succès.
Le jugement porte sur le texte. Il ne prouve ni l'intelligibilité du son
ni l'instant exact où le premier mot porteur de sens est entendu.
"""

import argparse
import hashlib
import json
import math
import unicodedata
from pathlib import Path

from engine.qwen_profiles import PROFILES
from scripts.score_v17 import BUDGET, TRANSFER, TRIALS, _stats, _validate, nonempty

# Grille indépendante du moteur. Seules les réponses complètes reconnues
# à l'identique sur une transcription attendue sont validées automatiquement.
# Les questions ouvertes demandent une revue, même si le modèle répond vite.
FRANCE = "Quelle est la capitale de la France ?"
LANGUAGE = "Quelle langue parle-t-on dans ce pays ?"
BELGIUM = "Quelles langues parle-t-on dans ce pays ?"
CORE = (
    FRANCE,
    "Combien font six fois huit ?",
    "Quelle est la capitale du Japon ?",
    "Qui a écrit les Misérables ?",
    "Donne-moi une idée de petit déjeuner.",
    "Propose un nom pour une marque de café.",
    "Comment appelle-t-on un bébé chat ?",
    "Pourquoi les feuilles sont vertes ?",
    "Explique-moi la photosynthèse.",
    "Traduis bonjour en anglais.",
    "Cite une couleur chaude.",
    "Je voudrais une idée de cadeau pour ma sœur.",
    FRANCE,
    "Et celle de l'Italie ?",
    LANGUAGE,
    "Propose un plat typique.",
)
EXTRA = (
    "Que veut dire le mot fragile ?",
    "Donne une idée de slogan pour une boîte de thé.",
    "Traduis merci en anglais.",
    "Quel est le contraire de froid ?",
    "À quoi sert un code barre ?",
    "Combien font douze plus cinq ?",
    "Quelle est la capitale du Portugal ?",
    "Et celle de la Belgique ?",
    BELGIUM,
)
ACCEPT = {
    FRANCE: ("Paris", "La capitale de la France est Paris"),
    CORE[1]: ("48", "quarante-huit", "6 fois 8 est égal à 48"),
    CORE[2]: ("Tokyo", "La capitale du Japon est Tokyo"),
    CORE[3]: ("Victor Hugo", "Victor Hugo a écrit Les Misérables"),
    CORE[6]: ("Un chaton", "chaton"),
    CORE[9]: ("Hello", "Good morning"),
    CORE[10]: ("rouge", "orange", "jaune", "le rouge"),
    CORE[13]: ("Rome", "La capitale de l'Italie est Rome"),
    LANGUAGE: ("L'italien", "L'italien est une langue officielle de l'Italie"),
    EXTRA[2]: ("Thank you", "Thanks"),
    EXTRA[3]: ("chaud", "Le contraire de froid est chaud"),
    EXTRA[5]: ("17", "dix-sept"),
    EXTRA[6]: ("Lisbonne", "La capitale du Portugal est Lisbonne"),
    EXTRA[7]: ("Bruxelles", "La capitale de la Belgique est Bruxelles"),
    BELGIUM: (
        "Le néerlandais, le français et l'allemand sont des langues officielles de la Belgique",
    ),
}
HEARD = {
    CORE[1]: ("Combien font 6 fois 8", "Combien font 6 × 8"),
    CORE[9]: ("Traduit bonjour en anglais",),
    EXTRA[2]: ("Traduit merci en anglais",),
    EXTRA[5]: ("Combien font 12 + 5", "Combien font 12 plus 5"),
    BELGIUM: (LANGUAGE,),
}
# Erreurs récurrentes en début de réponse. Une référence à Jean Valjean
# ou à un autre auteur dans une explication plus riche impose une revue.
ERRORS = {
    CORE[3]: ("les miserables sont écrits par émile zola", "émile zola a écrit"),
    CORE[8]: ("la photosynthèse est la transformation de l'azote",),
    CORE[15]: ("un platypique",),
    EXTRA[0]: ("le monfragile est un terme",),
    EXTRA[3]: ("le contraire de froid est l'humidité",),
}
TOOLS = {"arithmetic": (CORE[1], EXTRA[5]), "cldr": (LANGUAGE, BELGIUM)}
GRADES = ("correct", "late", "wrong", "pending")
# block_count du GGUF identifié par empreinte, plus la couche de sortie.
LAYERS = {"qwen3:0.6b": 29, "qwen3:1.7b": 29, "qwen3:4b-instruct": 37,
          "minicpm5:2b-q4": 43, "minicpm5:2b-q8": 43, "lfm2.5:2.6b-q4": 31, "lfm2.5:350m-q4": 17}
FALLBACKS = ("cuda_unavailable", "cuda_load", "cuda_unverified")


def _text(value):
    text = unicodedata.normalize("NFKC", value).casefold().replace("’", "'")
    return " ".join(text.split()).rstrip(".!").rstrip()


def _grade(row):
    if row.get("failed"):
        return "failed"
    if row["source"] == "clarification" or _text(row["firstClause"]).rstrip(" ?") in (
        "peux-tu préciser ta demande",
        "peux-tu répéter un peu plus lentement",
    ):
        return "clarification"
    if not row["complete"]:
        return "incomplete"
    q = row["question"]
    heard = _text(row["recognized"]).rstrip(" ?")
    answer = _text(row["answer"])
    if (
        answer == heard
        or answer.rstrip(" ?") == _text(q).rstrip(" ?")
        or answer.replace("*", "").startswith(ERRORS.get(q, ()))
    ):
        return "wrong"
    # Vérifier le sens de la première proposition, pas la seule réponse finale.
    if (
        heard in {_text(x).rstrip(" ?") for x in (q, *HEARD.get(q, ()))}
        and row["firstClause"] == row["answer"]
        and answer in {_text(x) for x in ACCEPT.get(q, ())}
    ):
        return "correct"
    return "pending"


def _check_backend(doc):
    info = doc.get("backend")
    if not isinstance(info, dict) or set(info) != {
        "profile", "sha256", "requested", "backend", "fallback",
        "totalLayers", "offloadedLayers",
    }:
        raise ValueError("Relevé de calcul manquant ou incomplet")
    key = info["profile"]
    if (
        not isinstance(key, str)
        or key not in LAYERS
        or info["sha256"] != PROFILES[key].digest
        or doc["model"] != PROFILES[key].label
        or type(info["totalLayers"]) is not int
        or info["totalLayers"] != LAYERS[key]
        or type(info["offloadedLayers"]) is not int
    ):
        raise ValueError("Profil de dialogue incohérent")
    requested, reason = info["requested"], info["fallback"]
    if info["backend"] == "cpu" and info["offloadedLayers"] == 0:
        if (requested == "cpu" and reason is None) or (
            requested == "auto" and reason in FALLBACKS
        ):
            return
    if (
        info["backend"] == "cuda"
        and requested in ("auto", "cuda")
        and info["offloadedLayers"] == LAYERS[key]
        and reason is None
    ):
        return
    raise ValueError("Mode de calcul ou repli incohérent")


def _check(reference, candidate, transfer):
    trials, questions = (TRANSFER, EXTRA) if transfer else (TRIALS, CORE)
    a, before = _validate(reference, trials)
    b, after = _validate(candidate, trials)
    for doc in (reference, candidate):
        _check_backend(doc)
    if before != after or any(
        reference[k] != candidate[k]
        for k in ("input", "threads", "browser", "localTools")
    ):
        raise ValueError("Conditions différentes entre les deux séries")
    for i, (q, old, new) in enumerate(zip(questions, a, b, strict=True), 1):
        if (
            old["question"] != q
            or any(old[k] != new[k] for k in ("voice", "question", "sha256"))
        ):
            raise ValueError(f"Corpus ou voix modifiés au tour {i}")
        for row in (old, new):
            if row.get("failed"):
                continue
            first = row.get("firstClause")
            if (
                row.get("renderConfirmed") is not True
                or type(row.get("complete")) is not bool
                or not nonempty(first)
                or not (row["answer"] == first or row["answer"].startswith(first + " "))
                or (row["source"] in TOOLS and q not in TOOLS[row["source"]])
            ):
                raise ValueError(f"Première proposition ou rendu sans preuve au tour {i}")
    return a, b


def _pairs(rows, side, template):
    # Lier l'avis aux contenus, y compris le contexte entendu d'une relance.
    # Le même texte dans le même contexte reçoit le même avis pour les deux modèles.
    history = []
    for i, row in enumerate(rows, 1):
        if row["turn"] == 1:
            history = []
        fields = (
            "sha256", "question", "recognized", "firstClause", "answer",
            "failed", "renderConfirmed", "complete",
        )
        history.append([row.get(k) for k in fields])
        grade = _grade(row)
        key = None
        if grade == "pending":
            identity = json.dumps(history, separators=(",", ":"), ensure_ascii=True)
            key = hashlib.sha256(identity.encode("ascii")).hexdigest()
            item = template.setdefault(key, {"turns": [], "verdict": "pending"})
            item["turns"].append(f"{side}:{i}")
        yield row, grade, key


def _summary(items):
    n = len(items)
    times = sorted(r["onsetMs"] for r, grade in items if grade != "failed")
    fast = sum(
        grade in GRADES and r["onsetMs"] < BUDGET for r, grade in items
    )
    timely = sum(
        grade == "correct" and r["onsetMs"] < BUDGET for r, grade in items
    )
    return {
        "attempts": n,
        "confirmed": len(times),
        "failed": n - len(times),
        "clarifications": sum(g == "clarification" for _, g in items),
        "incomplete": sum(g == "incomplete" for _, g in items),
        "below800": fast,
        "correct": sum(g in ("correct", "late") for _, g in items),
        "useful": sum(g == "correct" for _, g in items),
        "wrong": sum(g == "wrong" for _, g in items),
        "pendingReview": sum(g == "pending" for _, g in items),
        "usefulBelow800": timely,
        **_stats(times),
        "p95Ms": times[math.ceil(0.95 * len(times)) - 1] if times else None,
        "targetMet": n > 0 and 100 * timely >= 95 * n,
    }


def _report(pairs, reviews, backend):
    items = [
        (row, reviews[key]["verdict"] if key else grade)
        for row, grade, key in pairs
    ]
    return {
        "modelId": backend["profile"],
        "backend": backend["backend"],
        "fallback": backend["fallback"],
        "all": _summary(items),
        "llm": _summary([(r, g) for r, g in items if r.get("source") == "llm"]),
        "verdicts": [g for _, g in items],
    }


def compare(reference, candidate, *, transfer=False, reviews=None, template=False):
    a, b = _check(reference, candidate, transfer)
    form = {}
    base = list(_pairs(a, "reference", form))
    new = list(_pairs(b, "candidate", form))
    if template:
        return form
    if reviews is None:
        reviews = form
    if not isinstance(reviews, dict) or reviews.keys() != form.keys():
        raise ValueError("Avis absents, étrangers ou périmés")
    for key, entry in reviews.items():
        if (
            not isinstance(entry, dict)
            or entry.keys() != form[key].keys()
            or entry["turns"] != form[key]["turns"]
            or entry["verdict"] not in GRADES
        ):
            raise ValueError("Avis invalide ou tour modifié")
    prior = _report(base, reviews, reference["backend"])
    result = _report(new, reviews, candidate["backend"])
    return {
        "reference": prior,
        "candidate": result,
        "require95Met": prior["all"]["confirmed"] == len(a)
        and result["all"]["targetMet"]
        and result["llm"]["targetMet"]
        and all(
            old.get("source") != "llm" or current.get("source") == "llm"
            for old, current in zip(a, b, strict=True)
        ),
        "physical": False,
        "semanticsVerified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--transfer", action="store_true", help="Série de 9 tours")
    review = parser.add_mutually_exclusive_group()
    review.add_argument("--reviews", type=Path, help="Fichier de verdicts textuels")
    review.add_argument("--review-template", action="store_true", help="Avis à compléter")
    parser.add_argument("--require-95", action="store_true", help="95 %% utiles sous 800 ms")
    args = parser.parse_args()
    if args.review_template and args.require_95:
        parser.error("Le modèle d'avis ne mesure pas le résultat")

    def load(path):
        return json.loads(path.read_text(encoding="utf-8"))

    try:
        result = compare(
            load(args.reference), load(args.candidate),
            transfer=args.transfer,
            reviews=load(args.reviews) if args.reviews else None,
            template=args.review_template,
        )
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc), "require95Met": False}))
        raise SystemExit(1) from exc
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.require_95 and not result["require95Met"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
