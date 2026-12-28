"""Inventaire hors ligne. Régénérer avec python -m scripts.voice_coverage > docs/consolidation/catalogue.json."""

import argparse
import json
import os
from collections import Counter

from engine import catalogue, kitten, tts
from engine.learning import LANGS
from engine.local import local_url

LIMITS = {
    "fr": [
        "WHISPER_FR_SMALL=1 réserve ggml-small-q5_1.bin à certains résultats finaux.",
        "Nacre mélange des profils français et américain. Le pack Nano est expérimental.",
    ],
    "en": [
        "Les accents américain et britannique comptent pour une langue.",
        "Les raccourcis conversationnels français ne qualifient pas la latence en anglais.",
    ],
    "zh": [
        "Mandarin uniquement. Kokoro utilise misaki[zh] et jieba avec le frontal v1.0.",
        "Le frontal peut rejeter les entrées mixtes. Aucun support cantonais déclaré.",
    ],
}

DEPENDENCIES = {
    "stt": "VOICE_STT_URL privé, whisper.cpp via pywhispercpp, WHISPER_FILE multilingue (ggml-base.bin par défaut). Sans adresse, transcription désactivée.",
    "dialogue": "VOICE_LLM_URL privé pour la conversation libre. Sans adresse, réponses de diagnostic.",
    "neural": "VOICE_KOKORO_URL privé et ONNX Runtime. VOICE_KOKORO_LANGS et VOICE_KOKORO_IDS filtrent les profils du studio.",
    "kokoro": "kokoro-onnx, kokoro-v1.0.int8.onnx et voices-v1.0.bin. VOICE_FR_NACRE=1 et VOICE_KOKORO_MIX=1 activent respectivement Nacre et Amber.",
    "kitten": "VOICE_KITTEN_FR=all ou pico, nano, mini. Fichiers de chaque pack dans engine.kitten.ASSETS, phonemizer-fork et eSpeak NG.",
    "espeak": "eSpeak NG via espeakng-loader ou exécutable espeak-ng. F3 et M3 sont des variantes de synthèse.",
    "flite": "FFmpeg avec filtre flite et voix compilées SLT ou RMS, memfd_create et /proc/self/fd.",
}


def endpoint_configured(key):
    try:
        return bool(local_url(os.getenv(key, "")))
    except ValueError:
        return False


def describe(row):
    provider = row["provider"]
    if provider == "espeak":
        kind = "formantVariant"
    elif provider == "flite":
        kind = "fliteBase"
    else:
        kind = {"native": "neuralNative", "mix": "neuralMix"}[row["kind"]]
    entry = {
        key: row[key]
        for key in ("id", "name", "gender", "provider", "locale", "pack")
        if key in row
    }
    entry["category"] = kind
    entry["declaredLicense"] = row["license"]
    if kind == "neuralMix":
        entry["modelAlias"] = row["modelVoice"]
        entry["relativeWeights"] = dict(catalogue.MIXES[row["id"]])
    return entry


def inventory(configured=False):
    # The studio hides unselected Kitten packs entirely. Include them only in
    # the reference, independently of the workstation used to rebuild it.
    rows = {r["id"]: r for r in tts.voices() if not configured or r["available"]}
    if not configured:
        rows.update(kitten.KITTEN_FR)
    languages = {}
    counts = Counter()
    for lang in LANGS:
        profiles = [describe(rows[k]) for k in sorted(rows) if rows[k]["lang"] == lang]
        by_kind = Counter(p["category"] for p in profiles)
        counts.update(by_kind)
        languages[lang] = {
            "count": len(profiles),
            "categories": dict(by_kind),
            "limits": LIMITS[lang],
            "profiles": profiles,
        }
    result = {
        "scope": "studio /v1/voices",
        "mode": "configured" if configured else "configurable",
        "notice": [
            "Les profils du studio ne dénombrent ni des personnes ni des langues. auto est un mode de détection.",
            "Aucun poids chargé ni serveur contacté. --configured filtre sur available du studio, sans garantie de synthèse ni de transcription.",
            "Les licences sont les mentions du catalogue. Les droits de diffusion, les identités vocales et les dépendances restent à vérifier.",
        ],
        "dependencies": DEPENDENCIES,
        "studioLanguages": list(LANGS),
        "languagesWithProfiles": [k for k, v in languages.items() if v["count"]],
        "totalStudioProfiles": counts.total(),
        "categories": dict(counts),
        "languages": languages,
    }
    if configured:
        result["configuredEndpoints"] = {
            k: endpoint_configured(k)
            for k in ("VOICE_STT_URL", "VOICE_LLM_URL", "VOICE_KOKORO_URL")
        }
    else:
        result["outsideStudio"] = {
            "scope": "Profils Kokoro expérimentaux de l’API privée, exclus des totaux. VOICE_EXTRA_LANGS et présence des vecteurs requis. Aucune langue supplémentaire en appel studio.",
            "optionalProfiles": {
                lang: sorted(
                    k
                    for k, (_, code, _) in catalogue.EXTRA_VOICES.items()
                    if code == lang
                )
                for lang in catalogue.EXTRA_LOCALES
            },
        }
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Couverture vocale hors ligne du studio"
    )
    parser.add_argument(
        "--configured",
        action="store_true",
        help="Uniquement les profils détectés ou déclarés disponibles par ce studio",
    )
    print(
        json.dumps(
            inventory(parser.parse_args().configured), ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
