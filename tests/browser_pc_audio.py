"""Chromium and real models on one host. No Windows, physical GPU or WAN inference."""

import argparse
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

from engine.pc_audio import PCAudio
from engine.server import app_for
from scripts import pc_agent
from scripts.acceptance import launch
from tests.browser_free import local_models
from tests.browser_status import SCENARIO


class NoGPU:
    async def ready(self):
        return False

    async def warm(self):
        return False


async def replay(page, key, url, audio, clip):
    js = (
        SCENARIO.replace("key,voice,clip,clips", "key,voice,clip,clips,pcId,pcAudio")
        .replace(
            "VoiceClient({key,", "VoiceClient({key,...(pcId ? {pcId,pcAudio} : {}),"
        )
        .replace(
            "if(type==='metrics') for",
            """if(type==='metrics'){
        for(const k of ['pcRoute','pcSTT','pcTTS']) if(e[k])result[k]=e[k];
    }
    if(type==='metrics') for""",
        )
    )
    await page.goto(url + "/?noMic=1")
    auth = {"Authorization": "Bearer " + key}
    async with pc_agent.connection() as client:
        async with client.post(url + "/v1/pc/pair", headers=auth) as r:
            r.raise_for_status()
            invitation = (await r.json())["code"]
        link = await pc_agent.link_pc(client, url, invitation, "Banc")

        async def state():
            async with client.get(url + "/v1/pc", headers=auth) as r:
                r.raise_for_status()
                return await r.json()

        async def wait(active):
            async with asyncio.timeout(5):
                while bool((await state())["services"]) != active:
                    await asyncio.sleep(0.1)

        def join():
            return asyncio.create_task(
                pc_agent.join(
                    client,
                    link,
                    NoGPU(),
                    lambda: True,
                    audio=audio,
                    services=("stt", "tts"),
                )
            )

        rows = []
        task = join()
        try:
            await wait(True)
            for label in ("text-only", "audio", "offline", "restored"):
                if label == "offline":
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    await wait(False)
                if label == "restored":
                    task = join()
                    await wait(True)
                row = await page.evaluate(
                    js,
                    dict(
                        key=key,
                        voice="ff_siwis",
                        clip=base64.b64encode(clip).decode(),
                        pcId=link["pcId"],
                        pcAudio=label != "text-only",
                    ),
                )
                if (
                    not row.get("answer")
                    or not row.get("onsetMs")
                    or not row.get("drainedMs")
                    or row.get("renderConfirmed") is not True
                    or row.get("complete") is not True
                ):
                    raise AssertionError("Incomplete turn")
                if label == "text-only" and ("pcSTT" in row or "pcTTS" in row):
                    raise AssertionError("Missing permission")
                if label == "offline" and (row.get("pcSTT"), row.get("pcTTS")) != (
                    "offline",
                    "offline",
                ):
                    raise AssertionError("Incorrect offline route")
                rows.append(dict(mode=label, **row))
                print(
                    label,
                    row.get("pcSTT"),
                    row.get("pcTTS"),
                    row["onsetMs"],
                    flush=True,
                )
            counts = (await state())["counts"]
            if not counts.get("pc_stt_requests") or not counts.get("pc_tts_requests"):
                raise AssertionError("PC not contacted")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await pc_agent.unlink_pc(client, link)
    return dict(
        browser=page.context.browser.version,
        protocol="Same synthetic French utterance in four independent calls. One Linux machine, loopback WebSocket. Whisper and Kokoro on the agent and the server. Qwen3 0.6B CPU compact on the server. ONNX CPU arenas disabled. No GPU or microphone.",
        sha256=hashlib.sha256(clip).hexdigest(),
        physical=False,
        backend=audio.backend.copy(),
        counts=counts,
        turns=rows,
    )


async def main(clip):
    key = secrets.token_urlsafe(32)
    with ExitStack() as stack:
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        with socket.socket() as test:
            test.bind(("127.0.0.1", 0))
            env = local_models(test.getsockname()[1])
        env.update(
            VOICE_PC_AGENT="1",
            VOICE_PC_AUDIO="1",
            VOICE_QWEN="1",
            VOICE_QWEN_COMPACT="1",
            VOICE_ONNX_ARENA="0",
            WHISPER_FR_SMALL="0",
            VOICE_ORIGINS=url,
            VOICE_KITTEN_FR="0",
            VOICE_LAZY_KOKORO="0",
        )
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        launch(stack, "engine.inference", env, env["VOICE_STT_URL"] + "/health")
        runner = web.AppRunner(app_for({"bench": key}, ":memory:"), access_log=None)
        await runner.setup()
        audio = PCAudio()
        try:
            await web.SockSite(runner, sock).start()
            if await audio.warm() != {"stt", "tts"}:
                raise RuntimeError("Audio models not ready")
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=[
                        "--autoplay-policy=no-user-gesture-required",
                        "--disable-dev-shm-usage",
                    ],
                )
                try:
                    page = await browser.new_page()
                    return await replay(page, key, url, audio, clip)
                finally:
                    await browser.close()
        finally:
            await audio.close()
            await runner.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(main((args.fixtures / "q-2.wav").read_bytes()))
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
