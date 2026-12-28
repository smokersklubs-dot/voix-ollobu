"""French, same weights and same text, V2 delivery rules compared to V3."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch

from engine.prosody import FrenchDelivery, contextual_rate, intent
from engine.tts import STYLES, _diction, _kokoro, _packets, synthesize
from scripts.voice_catalogue import measure

CASES = (
    ("celebrate", "neutral", "Bravo, tu as réussi du premier coup !"),
    (
        "reassure",
        "warm",
        "Je comprends, prends ton temps. On peut reprendre ensemble quand tu te sentiras prêt.",
    ),
)


async def compare(out):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = []
    for label, style, text in CASES:
        spoken = _diction(text, "fr")
        if intent(spoken) != label:
            raise ValueError("Intention imprévue")
        tempo = STYLES[style][0]
        for variant in ("v2", "v3", "v3-air") if label == "reassure" else ("v2", "v3"):
            if variant == "v2":
                rate = tempo
                async with _kokoro(spoken, "ff_siwis", rate) as (stream, hz):
                    parts = [
                        w
                        async for w in _packets(
                            stream, hz, FrenchDelivery(spoken, style, hz)
                        )
                    ]
            else:
                rate = contextual_rate(spoken, tempo, style)
                with patch.dict(
                    os.environ, {"VOICE_BREATH": "1" if variant == "v3-air" else "0"}
                ):
                    parts = [w async for w in synthesize(text, "ff_siwis", style=style)]
            audio, metrics = measure(parts)
            name = f"{label}-{variant}.wav"
            (out / name).write_bytes(audio)
            report.append(
                {
                    "file": name,
                    "id": "ff_siwis",
                    "lang": "fr",
                    "text": text,
                    "style": style,
                    "variant": variant,
                    "speed": round(rate, 4),
                    "intent": label,
                    **metrics,
                }
            )
            print(name, metrics["durationMs"], metrics["trailingQuietMs"], flush=True)
    (out / "manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    asyncio.run(compare(parser.parse_args().out))
