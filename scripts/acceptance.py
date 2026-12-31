"""Offline loopback qualification with the real three models and Chromium."""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from engine.qwen_profiles import PROFILES, check_dialogue, selected

http = build_opener(ProxyHandler({}))


def request(url, body=None):
    req = Request(
        url,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with http.open(req, timeout=30) as r:
        return r.read()


def launch(stack, module, env, url):
    p = stack.enter_context(subprocess.Popen([sys.executable, "-m", module], env=env))
    stack.callback(p.terminate)
    for _ in range(600 if env.get("VOICE_V26_CPU_FAST") == "1" else 300):
        if p.poll() is not None:
            raise RuntimeError(module + " failed")
        try:
            request(url)
            return
        except OSError:
            time.sleep(0.4)
    raise RuntimeError(module + " not ready")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("docs/v4/browser.json"))
    parser.add_argument(
        "--pico",
        action="store_true",
        help="Amélie et Théo, entrée Siwis identique à la V3",
    )
    parser.add_argument("--whisper-threads", type=int, default=3, choices=range(1, 17))
    parser.add_argument("--fr-only", action="store_true")
    args = parser.parse_args()
    key = secrets.token_urlsafe(32)
    url = "http://127.0.0.1:8766"
    studio = "http://127.0.0.1:8765"
    env = dict(
        os.environ,
        VOICE_KITTEN_FR="pico" if args.pico else "0",
        WHISPER_THREADS=str(args.whisper_threads),
        MODEL_THREADS="3",
        MODEL_WARMUP="1",
        WHISPER_FR_SMALL=os.getenv("WHISPER_FR_SMALL", "1"),
        WHISPER_ADAPT=os.getenv("WHISPER_ADAPT", "1"),
        VOICE_WARM_CONTROLS="1",
        WHISPER_AUDIO_CTX="512",
        WHISPER_FILE="ggml-base.bin",
        MODELS_PORT="8766",
        MODELS_BIND="127.0.0.1",
        VOICE_QWEN="1",
        VOICE_LLM_URL=url,
        VOICE_STT_URL=url,
        VOICE_KOKORO_URL=url,
        VOICE_KOKORO_LANGS="fr,en,zh",
        VOICE_KOKORO_MIX="1",
        VOICE_FR_NACRE="1",
        VOICE_TEST_OBSERVE_SYNTHETIC="1",
        VOICE_TEST_URL=studio,
        VOICE_BIND="127.0.0.1",
        VOICE_ORIGINS=studio,
        VOICE_DB=":memory:",
        VOICE_PARTIALS="1",
        VOICE_KEYS_JSON=json.dumps({"bench": key}),
        VOICE_TEST_KEY=key,
    )
    results = {
        "protocol": f"Whisper / {PROFILES[selected()].label} / Siwis FR input / warm / partials",
        "physical": False,
        "llmThreads": int(env.get("VOICE_LLM_THREADS", env["MODEL_THREADS"])),
        "modelThreads": int(env["MODEL_THREADS"]),
        "options": {k: env.get(k, "0") for k in (
            "WHISPER_FR_SMALL", "WHISPER_ADAPT", "VOICE_V21_CALL", "VOICE_V21_EMOTION",
            "VOICE_LOW_LATENCY", "VOICE_V17_DRAFT", "VOICE_V17_PICO",
        )},
        "clock": "Client VAD end to signal. inputToSignalMs starts at last active mic frame. Synthetic microphone.",
        "frOutput": "KittenTTS 2 Pico" if args.pico else "Kokoro",
        "whisperThreads": args.whisper_threads,
        "runs": [],
    }
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        launch(stack, "engine.inference", env, url + "/health")
        health = json.loads(request(url + "/health"))
        check_dialogue(health)
        results["dialogue"] = health["dialogue"]
        launch(stack, "engine.server", env, studio + "/healthz")

        def sample(voice, phrase, name):
            path = folder / (name + ".wav")
            path.write_bytes(
                request(
                    url + "/v1/audio/speech",
                    dict(input=phrase, voice=voice, response_format="wav"),
                )
            )
            return str(path)

        def run(script, **kwargs):
            raw = subprocess.check_output(
                [sys.executable, "tests/" + script + ".py"],
                env=dict(env, **kwargs),
                timeout=145,
            )
            data = json.loads(raw)
            print(json.dumps(data, ensure_ascii=False), flush=True)
            return data

        for lang, a, b, phrase in [
            (
                "fr",
                "ff_siwis",
                "fr-nacre",
                "Bonjour, sur quoi voulez-vous travailler aujourd’hui ?",
            ),
            ("en", "af_heart", "am_michael", "What is the capital of France?"),
            ("zh", "zf_xiaobei", "zm_yunxi", "你好，你今天过得怎么样？"),
        ]:
            if lang != "fr" and args.fr_only:
                continue
            path = sample(a, phrase, lang)
            if args.pico and lang == "fr":
                a, b = "ff_amelie", "fm_theo"
            trial = run(
                "browser_studio",
                VOICE_TEST_LANG=lang,
                VOICE_TEST_PAIR=a + "," + b,
                VOICE_TEST_WAV=path,
            )
            results["runs"].append(dict(input=phrase, **trial))
            if lang == "fr":
                overlap = "Quelle est la capitale de la France ?"
                trial = run(
                    "browser_barge",
                    VOICE_TEST_LANG=lang,
                    VOICE_TEST_PAIR=a,
                    VOICE_TEST_WAV=path,
                    VOICE_TEST_OVERLAP=sample("ff_siwis", overlap, "cut"),
                )
                results["overlap"] = dict(first=phrase, second=overlap, **trial)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
