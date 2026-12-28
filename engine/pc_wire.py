"""Bounded PC audio protocol. No paths, model options, prompts or file containers."""

import base64

LANGUAGES = ("fr", "en")
VOICES = ("ff_siwis", "af_heart")
KINDS = ("stt", "tts")
MAX_INPUT = 32000 * 12
MAX_OUTPUT = 48000 * 15
MAX_AGENT_FRAME = MAX_INPUT * 4 // 3 + 1024
MAX_SERVER_FRAME = MAX_OUTPUT * 4 // 3 + 1024


def allowed(kind, payload):
    if kind == "stt":
        return payload.get("lang") in LANGUAGES
    return (
        kind == "tts"
        and payload.get("voice") in VOICES
        and isinstance(payload.get("text"), str)
        and 0 < len(payload["text"]) <= 240
        and type(payload.get("speed")) in (float, int)
        and 0.5 <= payload["speed"] <= 2
    )


def encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def decode(value, *, speech=False):
    minimum, maximum = (2400, MAX_OUTPUT) if speech else (5760, MAX_INPUT)
    if not isinstance(value, str) or len(value) > maximum * 4 // 3:
        raise ValueError("Taille audio invalide")
    raw = base64.b64decode(value, validate=True)
    if not minimum <= len(raw) <= maximum or len(raw) % 2 or raw.startswith(b"RIFF"):
        raise ValueError("PCM invalide")
    if speech and raw.count(0) == len(raw):
        raise ValueError("Aucun signal de synthèse")
    return raw
