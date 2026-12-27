"""Offline loopback qualification with the real three models and Chromium."""

import os
import subprocess
import json
from pathlib import Path
import tempfile
import secrets
import sys
import time
from urllib.request import build_opener, ProxyHandler, Request
from contextlib import ExitStack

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
    for _ in range(300):
        if p.poll() is not None:
            raise RuntimeError(module + " failed")
        try:
            request(url)
            return
        except OSError:
            time.sleep(0.4)
    raise RuntimeError(module + " not ready")


def main():
    key = secrets.token_urlsafe(32)
    url = "http://127.0.0.1:8766"
    studio = "http://127.0.0.1:8765"
    env = dict(
        os.environ,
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
        "protocol": "small q5 fr 1.6–8s + base / Qwen3 0.6B Q8 / Kokoro INT8 / 3 threads / warm / partials",
        "clock": "Client VAD end to signal. inputToSignalMs starts at last active mic frame. Synthetic microphone.",
        "runs": [],
    }
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        launch(stack, "engine.inference", env, url + "/health")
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
            path = sample(a, phrase, lang)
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
                    VOICE_TEST_OVERLAP=sample(a, overlap, "cut"),
                )
                results["overlap"] = dict(first=phrase, second=overlap, **trial)
    Path("docs/v3/browser.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    main()
