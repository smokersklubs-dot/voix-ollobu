"""Language switching across synthetic turns. Explicit languages and automatic mode."""

import asyncio
import json
from pathlib import Path
import os
from engine.inference import Models
from scripts.qualify import FIXTURES, fixture, units, distance


async def main():
    os.environ["WHISPER_AUDIO_CTX"] = "512"
    os.environ.update(WHISPER_FR_SMALL="1", WHISPER_ADAPT="1")
    os.environ["WHISPER_FILE"] = "ggml-base.bin"
    m = Models()
    cases = []
    for n in (1, 4, 7, 0, 3, 6, 2, 5, 8):
        lang, _, text = FIXTURES[n]
        voice = {
            "fr": "ff_siwis",
            "en": "am_michael",
            "zh": "zf_xiaobei" if n != 7 else "zm_yunxi",
        }[lang]
        pcm = await fixture(m, lang, voice, text)
        case = dict(expected=text, voice=voice, lang=lang)
        for actual in [lang, "auto"]:
            result = await m.run("stt", m.decode, pcm, actual, True)
            ref = units(text, lang)
            case[actual] = dict(
                **result,
                errors=distance(ref, units(result["text"], lang)),
                units=len(ref),
            )
        print(case, flush=True)
        cases.append(case)
    Path("docs/v3/auto.json").write_text(
        json.dumps(cases, indent=2, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    asyncio.run(main())
