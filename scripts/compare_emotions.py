"""Generate private V5/V6 French listening pairs against the local Kitten worker."""

import argparse
import asyncio
import hashlib
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import numpy as np

from engine import tts
from engine.audio import pcm_info
from engine.prosody import ConversationDelivery, contextual_rate
from scripts.voice_catalogue import measure

CASES = (
    ("joie", "lively", "Bravo, tu as réussi du premier coup !"),
    (
        "confort",
        "warm",
        "Prends ton temps, on peut revoir chaque détail du projet ensemble, tranquillement.",
    ),
    ("question", "warm", "Tu veux que je te montre les deux versions ?"),
    ("pause", "calm", "Je comprends… On fait une petite pause."),
)


def inner_quiet(data):
    """Longest sub-threshold region between two audible samples."""
    pcm, hz = pcm_info(data, 24000)
    x = np.frombuffer(pcm, dtype="<i2").astype(np.int32)
    heard = np.flatnonzero(np.abs(x) >= 104)
    return round(int(np.diff(heard).max(initial=1) - 1) * 1000 / hz, 1)


async def compare(out):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = []
    worker = tts._kokoro
    for voice in ("ff_amelie", "fm_theo"):
        for slug, style, text in CASES:
            spoken = tts._diction(text, "fr")
            rate = contextual_rate(spoken, tts.STYLES[style][0], style)
            async with worker(spoken, voice, rate) as (stream, hz):
                raw = bytearray()
                while piece := await stream.read(16384):
                    raw.extend(piece)
                    if len(raw) > tts.MAX_PCM:
                        raise RuntimeError("Échantillon trop long")

            # Neural runs vary even with the same seed. Replay exactly the
            # same PCM into both renderers whenever the utterance is identical.
            def replay(raw=raw):
                s = asyncio.StreamReader()
                s.feed_data(raw)
                s.feed_eof()
                return s

            v5 = [
                part
                async for part in tts._packets(
                    replay(), hz, ConversationDelivery(spoken, style, hz, breathe=True)
                )
            ]

            @asynccontextmanager
            async def paired(
                phrase, selected, speed, *, style=None, expected=(spoken, voice, rate)
            ):
                if (phrase, selected, speed) != expected:
                    raise ValueError("Entrée de comparaison différente")
                yield replay(), hz

            @asynccontextmanager
            async def legacy(phrase, selected, speed, *, style=None):
                # Suppress the optional Kitten alignment and pitch-v1 protocol
                # so the V6 streaming contour remains reproducible.
                async with worker(phrase, selected, speed) as response:
                    yield response

            same = slug != "pause"
            with (
                patch.object(tts, "_kokoro", paired if same else legacy),
                patch.dict(os.environ, {"VOICE_BREATH": "1"}),
            ):
                v6 = [part async for part in tts.synthesize(text, voice, style=style)]
            for version, parts in (("v5", v5), ("v6", v6)):
                data, metrics = measure(parts)
                name = f"{voice}-{slug}-{version}.wav"
                (out / name).write_bytes(data)
                report.append(
                    {
                        "file": name,
                        "voice": voice,
                        "style": style,
                        "text": text,
                        "slug": slug,
                        "version": version,
                        "pairedSourceSha256": hashlib.sha256(raw).hexdigest()
                        if same
                        else None,
                        "longestInnerQuietMs": inner_quiet(data),
                        **metrics,
                    }
                )
                print(name, metrics["durationMs"], metrics["peakDbfs"], flush=True)
    (out / "emotions.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    asyncio.run(compare(cli.parse_args().out))
