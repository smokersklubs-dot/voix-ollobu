"""One-shot adapter for the original French Python API, never a second call loop."""

import asyncio
import os
import wave
from pathlib import Path

import aiohttp

from . import world
from .audio import pcm_info, wav
from .providers import Providers
from .tts import synthesize, voices

PROVIDER_ERRORS = (
    OSError,
    RuntimeError,
    ValueError,
    TypeError,
    KeyError,
    EOFError,
    wave.Error,
    aiohttp.ClientError,
)


def _require_sync():
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    raise RuntimeError("Run the legacy synchronous helpers in a separate thread")


def transcribe_file(filename, language="auto", *, glossary=None):
    """The V4 transport expects multipart PCM16 WAV 16 kHz, not a raw POST."""
    _require_sync()
    with Path(filename).open("rb") as source:
        payload = source.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError("File too large")
    pcm, _ = pcm_info(payload, 16000)
    if len(pcm) > 60 * 32000:
        raise ValueError("Over 60 seconds")
    if not isinstance(language, str) or (
        language != "auto" and not world.supports(language)
    ):
        raise ValueError("Invalid language")
    return asyncio.run(Providers().transcribe(pcm, language, glossary=glossary))[0]


def render_file(text, profile):
    from moteur_vocal import charger_profils

    _require_sync()
    pref = charger_profils()[profile]
    lang = pref["langue"].split("-")[0].lower()
    if not world.supports(lang):
        raise ValueError("Unsupported language")
    default = {"fr": "ff_siwis", "zh": "zf_xiaobei", "en": "af_heart"}.get(lang)
    if default is None:
        default = next(
            (
                v["id"]
                for v in voices()
                if v["lang"] == lang and v["available"] and v["provider"] != "espeak"
            ),
            "",
        )
    voice = os.getenv("VOICE_V4_" + lang.upper(), default)
    if not any(
        entry["id"] == voice and entry["available"] and entry["lang"] == lang
        for entry in voices()
    ):
        raise ValueError("No compatible voice")

    async def render():
        async with asyncio.timeout(45):
            frames = bytearray()
            rate = None
            async for block in synthesize(text, voice, pref.get("vitesse", 1.0)):
                pcm, rate = pcm_info(block, rate)
                frames.extend(pcm)
            if not frames:
                raise RuntimeError("Empty audio")
            return wav(frames, rate)

    return asyncio.run(render())
