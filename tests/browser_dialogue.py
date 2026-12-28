"""Measure general French Qwen replies with the same Web Audio clock as the order desk."""

import asyncio
import base64
import hashlib
import json
import os
import secrets
import socket
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright

from engine.server import app_for
from scripts.acceptance import launch, request
from tests.browser_status import SCENARIO


async def run():
    key = secrets.token_urlsafe(32)
    worker = "http://127.0.0.1:8783"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("MODEL", "VOICE_", "WHISPER_"))
    }
    env.update(
        VOICE_QUICK_FACTS=os.getenv("VOICE_QUICK_FACTS", "0"),
        MODEL_WARMUP="1",
        WHISPER_THREADS="4",
        MODEL_THREADS="3",
        MODELS_PORT="8783",
        MODELS_BIND="127.0.0.1",
        VOICE_KITTEN_FR="pico",
        WHISPER_FR_SMALL="1",
        WHISPER_ADAPT="1",
        WHISPER_AUDIO_CTX="512",
        VOICE_STT_URL=worker,
        VOICE_KOKORO_URL=worker,
        VOICE_KOKORO_LANGS="fr",
        VOICE_QWEN="1",
        VOICE_LLM_URL=worker,
        MODEL_DIR="models",
    )
    with ExitStack() as stack:
        with socket.socket() as test:
            test.bind(("127.0.0.1", 8783))
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        env["VOICE_ORIGINS"] = url
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        launch(stack, "engine.inference", env, worker + "/health")
        runner = web.AppRunner(app_for({"bench": key}, ":memory:"), access_log=None)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        rows = []
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=["--autoplay-policy=no-user-gesture-required"],
                )
                try:
                    for q in [
                        "Quelle est la capitale de la France ?",
                        "Combien font six fois huit ?",
                    ]:
                        sample = request(
                            worker + "/v1/audio/speech",
                            {"input": q, "voice": "ff_siwis", "response_format": "wav"},
                        )
                        for voice in ["ff_amelie", "fm_theo"]:
                            page = await browser.new_page()
                            await page.goto(url + "/?noMic=1")
                            params = {
                                "key": key,
                                "voice": voice,
                                "clip": base64.b64encode(sample).decode(),
                            }
                            row = await page.evaluate(SCENARIO, params)
                            await page.close()
                            row.update(
                                question=q,
                                sha256=hashlib.sha256(sample).hexdigest(),
                                voice=voice,
                            )
                            print(json.dumps(row, ensure_ascii=False), flush=True)
                            rows.append(row)
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()
        data = {
            "browser": browser.version,
            "model": "Qwen3 0.6B Q8",
            "quickFacts": env["VOICE_QUICK_FACTS"] == "1",
            "input": "synthetic ff_siwis",
            "runs": rows,
        }
        if os.getenv("DIALOGUE_REPORT"):
            Path(os.environ["DIALOGUE_REPORT"]).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            )


if __name__ == "__main__":
    asyncio.run(run())
