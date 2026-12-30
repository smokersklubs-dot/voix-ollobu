"""Kokoro v1.0 profiles, two fixed mixtures and optional KittenTTS French packs."""

import os
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from . import kitten, world

# File names from the installed voices-v1.0.bin. Keep V2 defaults first.
_GROUPS = {
    "ff": ("siwis",),
    "af": (
        "heart",
        "alloy",
        "aoede",
        "bella",
        "jessica",
        "kore",
        "nicole",
        "nova",
        "river",
        "sarah",
        "sky",
    ),
    "am": (
        "michael",
        "adam",
        "echo",
        "eric",
        "fenrir",
        "liam",
        "onyx",
        "puck",
        "santa",
    ),
    "bf": ("alice", "emma", "isabella", "lily"),
    "bm": ("daniel", "fable", "george", "lewis"),
    "zf": ("xiaobei", "xiaoni", "xiaoxiao", "xiaoyi"),
    "zm": ("yunxi", "yunjian", "yunxia", "yunyang"),
}
_ACCENT = {"f": "fr-fr", "a": "en-us", "b": "en-gb", "z": "zh"}
BASE_VOICES = {
    prefix + "_" + name: (
        name.capitalize(),
        _ACCENT[prefix[0]][:2],
        "female" if prefix[1] == "f" else "male",
    )
    for prefix, names in _GROUPS.items()
    for name in names
}
# Inference-only pilot. Keep the studio's call/consent language set unchanged.
EXTRA_LOCALES = {"es": "es", "it": "it", "pt": "pt-br", "hi": "hi"}
_EXTRA_REGIONS = {"es": "es-ES", "it": "it-IT", "pt": "pt-BR", "hi": "hi-IN"}
EXTRA_VOICES = {
    key: (key.split("_")[1].capitalize(), lang, "female" if key[1] == "f" else "male")
    for lang, ids in {
        "es": ("ef_dora", "em_alex", "em_santa"),
        "it": ("if_sara", "im_nicola"),
        "pt": ("pf_dora", "pm_alex", "pm_santa"),
        "hi": ("hf_alpha", "hf_beta", "hm_omega", "hm_psi"),
    }.items()
    for key in ids
}


def extra_languages():
    requested = {s.strip() for s in os.getenv("VOICE_EXTRA_LANGS", "").split(",")}
    return (requested | world.languages()).intersection(EXTRA_LOCALES)


def extra_profiles(present):
    enabled = extra_languages()
    return [
        {
            "id": key,
            "name": name,
            "lang": lang,
            "gender": gender,
            "locale": _EXTRA_REGIONS[lang],
            "kind": "native",
            "modelVoice": key,
            "sources": [key],
            "license": "Apache-2.0",
            "experimental": True,
        }
        for key, (name, lang, gender) in EXTRA_VOICES.items()
        if lang in enabled and key in present
    ]


# Studio IDs remain stable. The original host accepts only the 2-letter Kokoro syntax.
ALIASES = {"fr-nacre": "ff_nacre", "mix-amber": "af_amber"}
AMBER_EXPRESSION = "af_heart(2)+af_bella(1)"
MIXES = {
    "fr-nacre": (("ff_siwis", 72), ("am_michael", 28)),
    "mix-amber": (("af_heart", 2), ("af_bella", 1)),
}
ALL_VOICES = {
    "ff_siwis": BASE_VOICES["ff_siwis"],
    "fr-nacre": ("Nacre · variation française", "fr", "female"),
    "af_heart": BASE_VOICES["af_heart"],
    "am_michael": BASE_VOICES["am_michael"],
    **BASE_VOICES,
    "mix-amber": ("Amber · Heart + Bella", "en", "female"),
}
MODEL_LANG = {v: _ACCENT[ALIASES.get(v, v)[0]] for v in ALL_VOICES}
MODEL_LANG.update({alias: MODEL_LANG[k] for k, alias in ALIASES.items()})
MODEL_LANG[AMBER_EXPRESSION] = "en-us"
MODEL_LANG.update(dict.fromkeys(kitten.KITTEN_FR, "fr-fr"))
MODEL_LANG.update({code: row["lang"] for code, row in world.PROFILES.items()})
MODEL_LANG.update({key: EXTRA_LOCALES[row[1]] for key, row in EXTRA_VOICES.items()})


def profile(voice: str) -> dict:
    name, lang, gender = ALL_VOICES[voice]
    return {
        "id": voice,
        "name": name,
        "lang": lang,
        "gender": gender,
        "locale": {"fr-fr": "fr-FR", "en-us": "en-US", "en-gb": "en-GB", "zh": "zh-CN"}[
            MODEL_LANG[voice]
        ],
        "kind": "mix" if voice in MIXES else "native",
        "modelVoice": ALIASES.get(voice, voice),
        "sources": [v for v, _ in MIXES[voice]] if voice in MIXES else [voice],
        "license": "Apache-2.0",
    }


def installed(filename: Path) -> list[dict]:
    """Inventory the NPZ directory only. Never load a model in the HTTP thread."""
    try:
        with ZipFile(filename) as pack:
            present = {
                n.removesuffix(".npy") for n in pack.namelist() if n.endswith(".npy")
            }
    except (OSError, BadZipFile):
        present = set()
    entries = []
    for voice in ALL_VOICES:
        row = profile(voice)
        if all(v in present for v in row["sources"]):
            entries.append(
                {**row, "id": row["modelVoice"], "name": row["name"].split(" · ")[0]}
            )
    return (
        entries
        + kitten.installed(filename.parent)
        + extra_profiles(present)
        + world.installed(filename.parent)
    )


def style_vector(voice, bank):
    """Native IDs stay lazy. Only allow the two explicitly declared vector blends."""
    canonical = {
        AMBER_EXPRESSION: "mix-amber",
        "ff_nacre": "fr-nacre",
        "af_amber": "mix-amber",
    }.get(voice, voice)
    if canonical in BASE_VOICES or (
        canonical in EXTRA_VOICES and EXTRA_VOICES[canonical][1] in extra_languages()
    ):
        return canonical
    if canonical not in MIXES:
        raise ValueError("Profil inconnu")
    (a, wa), (b, wb) = MIXES[canonical]
    return (bank[a] * wa + bank[b] * wb) / (wa + wb)
