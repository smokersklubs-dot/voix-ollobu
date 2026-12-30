"""One real, local voice turn with separate learning consent, rating and erase."""

import json
import os
import secrets
import socket
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from scripts.acceptance import launch, request
from tests.browser_studio import synthetic_mic


def main():
    key = secrets.token_urlsafe(32)
    url = "http://127.0.0.1:8765"
    worker = "http://127.0.0.1:8766"
    for port in (8765, 8766):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("VOICE_", "WHISPER_", "MODEL"))
    }
    env.update(
        VOICE_KITTEN_FR="pico",
        WHISPER_THREADS="3",
        MODEL_THREADS="3",
        MODEL_DIR="models",
        MODEL_WARMUP="1",
        WHISPER_FR_SMALL="1",
        WHISPER_ADAPT="1",
        WHISPER_AUDIO_CTX="512",
        MODELS_PORT="8766",
        MODELS_BIND="127.0.0.1",
        VOICE_QWEN="1",
        VOICE_LLM_URL=worker,
        VOICE_STT_URL=worker,
        VOICE_KOKORO_URL=worker,
        VOICE_KOKORO_LANGS="fr",
        VOICE_BIND="127.0.0.1",
        VOICE_ORIGINS=url,
        VOICE_DB=":memory:",
        VOICE_KEYS_JSON=json.dumps({"bench": key}),
        OMP_NUM_THREADS="3",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        launch(stack, "engine.inference", env, worker + "/health")
        launch(stack, "engine.server", env, url + "/healthz")
        question = "Quelle est la capitale de la France ?"
        sample = folder / "question.wav"
        sample.write_bytes(
            request(
                worker + "/v1/audio/speech",
                dict(input=question, voice="ff_siwis", response_format="wav"),
            )
        )
        with patch.dict(os.environ, VOICE_TEST_WAV=str(sample)):
            mic = synthetic_mic(folder)
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-audio-capture={mic}%noloop",
            ],
        )
        stack.callback(browser.close)
        page = browser.new_page(
            viewport={"width": 430, "height": 920}, permissions=["microphone"]
        )
        page.goto(url)
        expect(page.locator("#health")).to_have_attribute(
            "data-online", "true", timeout=12000
        )
        page.fill("#key", key)
        page.fill("#botId", "demo")
        page.check("#consent")
        page.select_option("#lang", "fr")
        page.select_option("#voice", "fm_theo")

        def book(action=None, **args):
            endpoint = url + "/v1/learning/demo"
            headers = {"Authorization": "Bearer " + key}
            r = (
                page.request.post(
                    endpoint, headers=headers, data={"action": action, **args}
                )
                if action
                else page.request.get(endpoint, headers=headers)
            )
            assert r.ok
            return r.json()

        assert not book()["enabled"]
        assert book("enable")["enabled"]
        page.click("#start")
        expect(page.locator("#callTrace")).to_have_attribute(
            "data-state", "confirmed", timeout=45000
        )
        transcript = page.inner_text("#history")
        assert "Paris" in transcript and "capitale" in transcript
        state = book()
        assert len(state["recent"]) == 1
        row = state["recent"][0]
        assert row["mode"] == "call" and row["lang"] == "fr" and row["latencyMs"] > 0
        assert "Paris" not in json.dumps(state) and "capitale" not in json.dumps(state)
        result = book("feedback", id=row["id"], satisfied=True)
        assert result["weekly"][0]["positive"] == 1
        assert not book("erase")["enabled"] and not book()["monthly"]
        page.click("#start")
        print(
            json.dumps(
                {
                    "chromium": browser.version,
                    "syntheticInput": question,
                    "model": "Qwen3 0.6B Q8",
                    "output": "fm_theo",
                    "containsParis": True,
                    "capture": "synthetic Siwis PCM via Chromium",
                    "audio": "Web Audio",
                    "renderAckMs": row["latencyMs"],
                    "rating": "scripted",
                    "erase": True,
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    main()
