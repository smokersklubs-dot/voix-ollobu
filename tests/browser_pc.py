"""One real audio call, a controlled PC backend, and actual local CPU inference."""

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

from engine.qwen_profiles import PROFILES, selected
from engine.server import app_for
from scripts import pc_agent
from scripts.acceptance import launch
from tests.browser_free import QUESTIONS, local_models
from tests.browser_status import SCENARIO

STIMULI = (0, 2, 4, 5)
STATES = ("online", "disconnected", "slow", "restored")
MARKERS = {1: "Essai du poste.", 3: "Réponse tardive.", 4: "Retour du poste."}
ROUTES = ({"answer"}, {"offline"}, {"cpu_first", "timeout"}, {"answer"})


def scenario():
    # Keep one VoiceClient, one WebSocket and the original playback checks.
    # Change the PC only between drained and the next synthetic input.
    js = SCENARIO
    for old, new in [
        ("key,voice,clip,clips", "key,voice,clip,clips,pcId"),
        ("VoiceClient({key,", "VoiceClient({key,pcId,"),
        (
            "function play(){",
            """async function play(){
            try {await window.arrange(rows.length+1)}
            catch(error){reject(error);return}""",
        ),
        (
            "if(type==='metrics') for",
            """if(type==='metrics'&&e.pcRoute)result.pcRoute=e.pcRoute;
           if(type==='metrics') for""",
        ),
    ]:
        if js.count(old) != 1:
            raise RuntimeError("Unexpected browser scenario")
        js = js.replace(old, new)
    return js


class ControlledBackend:
    """Replace only the agent's GPU backend. Never benchmark these markers."""

    def __init__(self):
        self.turn = 0
        self.jobs = []
        self.cancelled = []

    async def ready(self):
        return True

    async def tokens(self, messages, draft):
        turn = self.turn
        self.jobs.append(turn)
        if turn == 3:
            try:
                await asyncio.sleep(2)
            except asyncio.CancelledError:
                self.cancelled.append(turn)
                raise
        yield MARKERS[turn]


async def replay(page, url, key, clips):
    auth = {"Authorization": "Bearer " + key}
    async with pc_agent.connection() as http:
        async with http.post(url + "/v1/pc/pair", headers=auth) as response:
            response.raise_for_status()
            code = (await response.json())["code"]
        link = await pc_agent.link_pc(http, url, code, "Controlled test")
        backend = ControlledBackend()
        task = None

        async def status():
            async with http.get(url + "/v1/pc", headers=auth) as response:
                response.raise_for_status()
                return await response.json()

        async def stop():
            nonlocal task
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                task = None

        async def arrange(turn):
            nonlocal task
            if turn != backend.turn + 1:
                raise RuntimeError("Turn order")
            backend.turn = turn
            if turn == 4 and (await status())["counts"].get("pc_timeout"):
                # The server backs off an unresponsive backend for 3 seconds.
                # Wait between turns, before the next audio sample starts.
                await asyncio.sleep(3.1)
            if turn == 2:
                await stop()
            if turn in (1, 3):
                task = asyncio.create_task(
                    pc_agent.join(http, link, backend, lambda: True)
                )
            async with asyncio.timeout(3):
                while True:
                    if task and task.done():
                        raise RuntimeError("PC socket lost")
                    state = await status()
                    if state["ready"] == state["connected"] == (turn != 2):
                        return
                    await asyncio.sleep(0.1)

        try:
            await page.expose_function("arrange", arrange)
            await page.goto(url + "/?noMic=1")
            params = {
                "key": key,
                "voice": "ff_amelie",
                "pcId": link["pcId"],
                "clips": [base64.b64encode(x).decode() for x in clips],
            }
            async with asyncio.timeout(110):
                rows = await page.evaluate(scenario(), params)
            counts = (await status())["counts"]
            for i, row in enumerate(rows, 1):
                print(
                    "Turn",
                    i,
                    row.get("pcRoute"),
                    row.get("source"),
                    row.get("failed", False),
                    flush=True,
                )
        finally:
            await stop()
            await pc_agent.unlink_pc(http, link)
    return rows, counts, backend


def verify(rows, counts, backend, clips):
    if set(backend.jobs) != {1, 3, 4} or 3 not in backend.cancelled:
        raise RuntimeError(f"Unexpected job turns {backend.jobs} / {backend.cancelled}")
    turns = []
    for i, (row, clip, expected) in enumerate(zip(rows, clips, ROUTES, strict=True), 1):
        route = row.get("pcRoute")
        if (
            row.get("failed")
            or route not in expected
            or row.get("source") != "llm"
            or not row.get("answer")
            or not row.get("recognized")
            or not 0
            < row["sttMs"]
            <= row["replyMs"]
            <= row["onsetMs"]
            <= row["drainedMs"]
        ):
            raise RuntimeError(f"Turn {i}, route {route}, source {row.get('source')}")
        pc = route == "answer"
        if row.get("renderConfirmed") is not True:
            raise RuntimeError("Missing Web Audio evidence")
        if not pc and (row.get("llmProfile") != selected() or row.get("llmBackend") != "cpu"):
            raise RuntimeError("Unexpected fallback profile or device")
        if pc and row.get("llmProfile"):
            raise RuntimeError("Ambiguous PC answer provenance")
        if pc and row["answer"] != MARKERS[i]:
            raise RuntimeError(f"Unexpected PC marker on turn {i}")
        if not pc and any(x in row["answer"] for x in MARKERS.values()):
            raise RuntimeError("PC output leaked into CPU response")
        turn = {
            "turn": i,
            "agent": STATES[i - 1],
            "pcRoute": route,
            "backend": "test-double" if pc else PROFILES[selected()].label + " CPU",
            "question": QUESTIONS[STIMULI[i - 1]],
            "sha256": hashlib.sha256(clip).hexdigest(),
            "recognized": row["recognized"],
            "answer": row["answer"],
            "renderConfirmed": True,
        }
        if not pc:
            turn["timingsMs"] = {
                name: row[name] for name in ("sttMs", "replyMs", "onsetMs", "drainedMs")
            }
        turns.append(turn)
    return {
        "singleCall": True,
        "autoReconnect": False,
        "physical": False,
        "windowsOrGPU": False,
        "releaseBenchmark": False,
        "protocol": "Loopback. Real Chromium Web Audio, synthetic Siwis input, Whisper, Kitten Pico Amélie. PC responses are fixed test markers, excluded from latency measurements.",
        "clock": "Last active input to browser events, including end-of-turn silence.",
        "slowAgentDelayMs": 2000,
        "pcJobTurns": backend.jobs,
        "cancelledOnAgent": backend.cancelled,
        "counts": counts,
        "turns": turns,
    }


async def run(fixtures):
    clips = [(fixtures / f"q-{i}.wav").read_bytes() for i in STIMULI]
    key = secrets.token_urlsafe(32)
    with ExitStack() as stack:
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        with socket.socket() as test:
            test.bind(("127.0.0.1", 0))
            env = local_models(test.getsockname()[1])
        env.update(
            VOICE_PC_AGENT="1", VOICE_ORIGINS=url, VOICE_DEVICE="cpu",
            VOICE_V18_PC_CLAUSE=os.getenv("VOICE_V18_PC_CLAUSE", "0"),
        )
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        launch(stack, "engine.inference", env, env["VOICE_STT_URL"] + "/health")
        runner = web.AppRunner(app_for({"bench": key}, ":memory:"), access_log=None)
        await runner.setup()
        try:
            await web.SockSite(runner, sock).start()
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
                    report = verify(*await replay(page, url, key, clips), clips)
                    report["browser"] = browser.version
                    report["raceToClause"] = env["VOICE_V18_PC_CLAUSE"] == "1"
                    report["serverProfile"] = selected()
                    report["threads"] = {
                        k: env[k]
                        for k in (
                            "WHISPER_THREADS",
                            "VOICE_LLM_THREADS",
                            "MODEL_THREADS",
                        )
                    }
                    return report
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(run(args.fixtures))
    args.out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
