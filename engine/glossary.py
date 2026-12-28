"""Finite, public trade vocabulary. The authenticated session decides activation."""

import re
from types import MappingProxyType

PACKAGING = "packaging"
HEADER = "X-Ollobu-Glossary"

# Same order in each language. Never include customer details, prices, user
# corrections or text from a prior request in the recognition prompt.
TERMS = MappingProxyType(
    {
        "fr": ("dorure", "pelliculage", "grammage", "contrecollage"),
        "en": ("foil stamping", "film lamination", "paper weight", "board mounting"),
        "zh": ("烫金", "覆膜", "克重", "裱纸"),
    }
)
# English needs an initial token boundary (e.g. "check foil"). Keep
# French punctuation unchanged and Mandarin list separators native.
_PROMPTS = {
    "fr": ", ".join(TERMS["fr"]) + ".",
    "en": " " + ", ".join(TERMS["en"]) + ".",
    "zh": "、".join(TERMS["zh"]) + "。",
}


def prompt(glossary, lang):
    """Only explicit supported languages can use hints, never auto-detection."""
    if glossary is None:
        return ""
    if glossary != PACKAGING or lang not in TERMS:
        raise ValueError("Unsupported glossary or language")
    return _PROMPTS[lang]


# Exact trade notation only. Never change the transcript, LLM input, numbers
# or an order. This mapping is for the synthesized copy of a reply only.
_READ = {
    "fr": {
        "BAT": "bon à tirer",
        "CMJN": "C M J N",
        "g/m²": "grammes par mètre carré",
    },
    "en": {
        "CMYK": "C M Y K",
        "GSM": "grams per square metre",
        "g/m²": "grams per square metre",
    },
    "zh": {
        "CMYK": "青色、品红色、黄色和黑色",
        "GSM": "克每平方米",
        "g/m²": "克每平方米",
    },
}


def _notation(lang):
    # Mandarin words usually touch their ASCII acronyms without spaces.
    chars = r"A-Za-z0-9_" if lang == "zh" else r"\w"
    alternatives = "|".join(re.escape(t) for t in _READ[lang])
    return re.compile(rf"(?<![{chars}/@-])(?:{alternatives})(?![{chars}/@-])")


_NOTATION = {lang: _notation(lang) for lang in TERMS}


def pronounce(text, lang, glossary=None):
    if not prompt(glossary, lang):
        return text
    return _NOTATION[lang].sub(lambda m: _READ[lang][m[0]], text)
