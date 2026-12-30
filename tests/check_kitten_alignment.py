"""One real inference per voice and two speeds. No sockets or files of speech."""

from engine.isolate import offline

if __name__ == "__main__":
    offline()

import json
from pathlib import Path
from unittest.mock import patch

from engine import alignment
from engine.kitten import KITTEN_FR, speak


def main():
    rows = []
    for voice, meta in KITTEN_FR.items():
        for speed in [1.0, 1.25]:
            with patch.object(alignment, "_lag", wraps=alignment._lag) as measured:
                out = speak(
                    Path("models"),
                    "Bravo, tu as réussi du premier coup !",
                    voice,
                    speed,
                    1,
                )
            assert measured.call_count == 1 and len(out.alignment) >= 8
            offset = 0
            for a, b, phone in out.alignment:
                assert 0 <= offset <= a < b <= len(out) // 2 and phone
                offset = b
            pcm, marks = measured.call_args.args
            lag = alignment._lag(pcm, marks)
            assert len(pcm) == len(out)
            rows.append(
                {
                    "pack": meta["pack"],
                    "voice": voice,
                    "speed": speed,
                    "predictedIntervals": len(out.alignment),
                    "waveformMs": round(len(out) / 48, 2),
                    "energyAdjustmentMs": lag / 24,
                }
            )
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
