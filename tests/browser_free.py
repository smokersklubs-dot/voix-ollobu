"""Measure general French Qwen replies with the same Web Audio clock as the order desk."""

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
from playwright.async_api import Error as BrowserError
from playwright.async_api import async_playwright

from engine.server import app_for
from engine.qwen_profiles import PROFILES, selected
from scripts.acceptance import launch, request
from tests.browser_status import SCENARIO

QUESTIONS = (
    "Quelle est la capitale de la France ?",
    "Combien font six fois huit ?",
    "Quelle est la capitale du Japon ?",
    "Qui a écrit les Misérables ?",
    "Donne-moi une idée de petit déjeuner.",
    "Propose un nom pour une marque de café.",
    "Comment appelle-t-on un bébé chat ?",
    "Pourquoi les feuilles sont vertes ?",
    "Explique-moi la photosynthèse.",
    "Traduis bonjour en anglais.",
    "Cite une couleur chaude.",
    "Je voudrais une idée de cadeau pour ma sœur.",
)


FOLLOW_UP = (
    "Quelle est la capitale de la France ?",
    "Et celle de l'Italie ?",
    "Quelle langue parle-t-on dans ce pays ?",
    "Propose un plat typique.",
)


# Additional cases fixed after implementation. Keep them out of the V7 pair.
TRANSFER = (
    "Que veut dire le mot fragile ?",
    "Donne une idée de slogan pour une boîte de thé.",
    "Traduis merci en anglais.",
    "Quel est le contraire de froid ?",
    "À quoi sert un code barre ?",
    "Combien font douze plus cinq ?",
)
TRANSFER_DIALOGUE = (
    "Quelle est la capitale du Portugal ?",
    "Et celle de la Belgique ?",
    "Quelles langues parle-t-on dans ce pays ?",
)


async def generate(directory, questions=QUESTIONS, follow_up=FOLLOW_UP):
    # Keep the stimulus generator out of the resident inference process.
    from engine.audio import wav
    from engine.inference import Models
    from engine.isolate import offline

    directory.mkdir(exist_ok=True, parents=True)
    models = Models()

    def synthesize(text):
        offline()
        return wav(models.speak(text, "ff_siwis", 1.0), 24000)

    try:
        for i, q in enumerate(questions + follow_up):
            sample = await models.run("tts", synthesize, q)
            with (directory / f"q-{i}.wav").open("xb") as f:
                f.write(sample)
    finally:
        for pool in models.pools.values():
            pool.shutdown(wait=True)


def local_models(port):
    """Shared local French model configuration for the Chromium replays."""
    worker = f"http://127.0.0.1:{port}"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("MODEL", "VOICE_", "WHISPER_"))
    }
    env.update(
        VOICE_PARTIALS=os.getenv("VOICE_PARTIALS", "1"),
        VOICE_QUICK_FACTS=os.getenv("VOICE_QUICK_FACTS", "0"),
        MODEL_WARMUP="1",
        WHISPER_THREADS=os.getenv("WHISPER_THREADS", "6"),
        VOICE_LOCAL_TOOLS=os.getenv("VOICE_LOCAL_TOOLS", "1"),
        VOICE_LOW_LATENCY=os.getenv("VOICE_LOW_LATENCY", "1"),
        VOICE_WARM_PREFIXES=os.getenv("VOICE_WARM_PREFIXES", "stock"),
        VOICE_QWEN_MMAP=os.getenv("VOICE_QWEN_MMAP", "1"),
        VOICE_QWEN_COMPACT=os.getenv("VOICE_QWEN_COMPACT", "0"),
        VOICE_V11_ENDPOINT=os.getenv("VOICE_V11_ENDPOINT", "0"),
        VOICE_V19_ASR=os.getenv("VOICE_V19_ASR", "0"),
        VOICE_V19_DIALOGUE=os.getenv("VOICE_V19_DIALOGUE", "0"),
        VOICE_V20_DIRECT=os.getenv("VOICE_V20_DIRECT", "0"),
        VOICE_V21_CALL=os.getenv("VOICE_V21_CALL", "0"),
        VOICE_V19_TURN=os.getenv("VOICE_V19_TURN", "0"),
        VOICE_V17_DRAFT=os.getenv("VOICE_V17_DRAFT", "0"),
        VOICE_V17_PICO=os.getenv("VOICE_V17_PICO", "0"),
        VOICE_LLM_THREADS=os.getenv("VOICE_LLM_THREADS", "6"),
        VOICE_LAZY_KOKORO="1",
        MODEL_THREADS=os.getenv("MODEL_THREADS", "3"),
        MODELS_PORT=str(port),
        MODELS_BIND="127.0.0.1",
        VOICE_KITTEN_FR="pico",
        WHISPER_FR_SMALL="1",
        WHISPER_ADAPT="1",
        WHISPER_AUDIO_CTX="512",
        VOICE_STT_URL=worker,
        VOICE_KOKORO_URL=worker,
        VOICE_KOKORO_LANGS="fr",
        VOICE_QWEN="1",
        VOICE_QWEN_PROFILE=selected(),
        VOICE_DEVICE=os.getenv("VOICE_DEVICE", "cpu"),
        VOICE_LLM_URL=worker,
        MODEL_DIR="models",
    )
    if os.getenv("VOICE_V24_CPU_FAST") == "1":
        if env["VOICE_DEVICE"] != "cpu":
            raise ValueError("Profil V24 CPU strict")
        env["VOICE_V24_CPU_FAST"] = "1"
        env["VOICE_WHISPER_DEVICE"] = "cpu"
    if os.getenv("VOICE_V26_CPU_FAST") == "1":
        if env.get("VOICE_V24_CPU_FAST") != "1":
            raise ValueError("V26 exige le profil CPU V24")
        env["VOICE_V26_CPU_FAST"] = "1"
    if os.getenv("VOICE_QWEN_CUDA_FAST") == "1":
        env["VOICE_QWEN_CUDA_FAST"] = "1"
    if os.getenv("VOICE_WHISPER_DEVICE") == "cuda":
        env["VOICE_WHISPER_DEVICE"] = "cuda"
    if os.getenv("VOICE_V25_AUDIO_AHEAD") == "1":
        if env["VOICE_DEVICE"] != "cuda-llm" or env.get("VOICE_WHISPER_DEVICE") != "cuda":
            raise ValueError("Audio anticipé exige le double CUDA strict")
        env["VOICE_V25_AUDIO_AHEAD"] = "1"
    if os.getenv("VOICE_V22_ASR_SMALL_FIRST") == "1":
        env["VOICE_V22_ASR_SMALL_FIRST"] = "1"
    return env


async def run(fixtures, questions=QUESTIONS, follow_up=FOLLOW_UP, *, expressive=False):
    key = secrets.token_urlsafe(32)
    with ExitStack() as stack:
        with socket.socket() as test:
            test.bind(("127.0.0.1", 0))
            env = local_models(test.getsockname()[1])
        worker = env["VOICE_STT_URL"]
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        env["VOICE_ORIGINS"] = url
        scenario = SCENARIO
        if expressive:
            env["VOICE_V21_EMOTION"] = "1"
            scenario = scenario.replace("autoReconnect:false,voice,",
                                        "autoReconnect:false,voice,style:'lively',").replace(
                "if(type==='reply'){",
                "if(type==='reply'){(result.styles??=[]).push(e.style);",
            )
            if "style:'lively'" not in scenario or "result.styles" not in scenario:
                raise RuntimeError("Instrumentation de style indisponible")
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        launch(stack, "engine.inference", env, worker + "/health")
        profile = PROFILES[env["VOICE_QWEN_PROFILE"]]
        health = json.loads(request(worker + "/health"))
        device = health["dialogue"]
        speech = health.get("speechRecognition", {})
        if env.get("VOICE_WHISPER_DEVICE") == "cuda":
            if (device["backend"] != "cuda" or set(speech) != {"base", "small"}
                    or any(v.get("backend") != "cuda" for v in speech.values())):
                raise RuntimeError("Double accélération CUDA non confirmée")
        if device["profile"] != selected() or device["sha256"] != profile.digest:
            raise RuntimeError("Profil de dialogue non vérifié")
        runner = web.AppRunner(app_for({"bench": key}, ":memory:"), access_log=None)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        rows = []
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=[
                        "--autoplay-policy=no-user-gesture-required",
                        "--disable-dev-shm-usage",
                    ],
                )
                try:
                    groups = [(i,) for i in range(len(questions))]
                    if follow_up:
                        groups.append(tuple(range(len(questions), len(questions + follow_up))))
                    for indices in groups:
                        samples = [
                            (fixtures / f"q-{i}.wav").read_bytes() for i in indices
                        ]
                        voice = ("ff_amelie", "fm_theo")[indices[0] % 2]
                        page = await browser.new_page()
                        await page.goto(url + "/?noMic=1")
                        params = {
                            "key": key,
                            "voice": voice,
                            "clips": [base64.b64encode(x).decode() for x in samples],
                        }
                        try:
                            results = await page.evaluate(scenario, params)
                        except BrowserError as exc:
                            print(str(exc)[:155], flush=True)
                            results = [{"failed": True} for _ in samples]
                        finally:
                            await page.close()
                        for i, sample, row in zip(
                            indices, samples, results, strict=True
                        ):
                            if row.get("source") == "llm" and not row.get("failed"):
                                if any(
                                    row.get(field) != device[key]
                                    for field, key in (
                                        ("llmProfile", "profile"),
                                        ("llmBackend", "backend"),
                                        ("llmFallback", "fallback"),
                                    )
                                ):
                                    row["failed"] = True
                                    print("Dialogue différent de celui annoncé", flush=True)
                            row.update(
                                question=(questions + follow_up)[i],
                                sha256=hashlib.sha256(sample).hexdigest(),
                                voice=voice,
                                call=indices[0] + 1,
                                turn=i - indices[0] + 1,
                            )
                            print(json.dumps(row, ensure_ascii=False), flush=True)
                            rows.append(row)
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()
        data = {
            "browser": browser.version,
            "model": profile.label,
            "backend": device,
            "localTools": env["VOICE_LOCAL_TOOLS"] == "1"
            and env["VOICE_LOW_LATENCY"] == "1",
            "quickFacts": env["VOICE_QUICK_FACTS"] == "1",
            "lowLatency": env["VOICE_LOW_LATENCY"] == "1",
            "optimizations": {
                k: env[k]
                for k in (
                    "VOICE_WARM_PREFIXES",
                    "VOICE_QWEN_MMAP",
                    "VOICE_QWEN_COMPACT",
                    "VOICE_V19_ASR",
                    "VOICE_V19_DIALOGUE",
                    "VOICE_V20_DIRECT",
                    "VOICE_V21_CALL",
                    "VOICE_V19_TURN",
                    "VOICE_V17_DRAFT",
                    "VOICE_V17_PICO",
                    "VOICE_V11_ENDPOINT",
                    "VOICE_PARTIALS",
                )
            },
            "threads": {
                k: env[k]
                for k in ("WHISPER_THREADS", "VOICE_LLM_THREADS", "MODEL_THREADS")
            },
            "input": "synthetic ff_siwis",
            "runs": rows,
        }
        if env.get("VOICE_WHISPER_DEVICE") == "cuda":
            data["speechRecognition"] = speech
            data["optimizations"]["VOICE_WHISPER_DEVICE"] = "cuda"
        if env.get("VOICE_QWEN_CUDA_FAST") == "1":
            data["optimizations"]["VOICE_QWEN_CUDA_FAST"] = "1"
        if env.get("VOICE_V24_CPU_FAST") == "1":
            data["optimizations"]["VOICE_V24_CPU_FAST"] = "1"
            if speech.get("fast", {}).get("backend") != "cpu":
                raise RuntimeError("Whisper rapide CPU non confirmé")
            data["speechRecognition"] = speech
            data["optimizations"]["VOICE_WHISPER_DEVICE"] = "cpu"
            from importlib.metadata import version
            data["runtime"] = {name: version(name) for name in ("llama-cpp-python", "pywhispercpp")}
        if env.get("VOICE_V26_CPU_FAST") == "1":
            from engine.inference import TINY_SHA256
            fast = speech.get("fast", {})
            if fast.get("sha256") != TINY_SHA256 or fast.get("model") != "ggml-tiny.bin":
                raise RuntimeError("Whisper Tiny non confirmé")
            data["optimizations"]["VOICE_V26_CPU_FAST"] = "1"
        if env.get("VOICE_V25_AUDIO_AHEAD") == "1":
            data["optimizations"]["VOICE_V25_AUDIO_AHEAD"] = "1"
        if env.get("VOICE_V22_ASR_SMALL_FIRST") == "1":
            data["optimizations"]["VOICE_V22_ASR_SMALL_FIRST"] = "1"
        if expressive:
            data.update(physical=False, requestedStyle="lively")
            data["optimizations"]["VOICE_V21_EMOTION"] = env["VOICE_V21_EMOTION"]
        if os.getenv("DIALOGUE_REPORT"):
            Path(os.environ["DIALOGUE_REPORT"]).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            )

        if any(r.get("failed") for r in rows):
            raise RuntimeError("One or more calls had no confirmed playback")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("--generate", action="store_true")
    parser.add_argument(
        "--transfer",
        action="store_true",
        help="Nine additional questions in a separate directory",
    )
    args = parser.parse_args()
    corpus = (TRANSFER, TRANSFER_DIALOGUE) if args.transfer else (QUESTIONS, FOLLOW_UP)
    if args.transfer:
        args.fixtures = args.fixtures / "transfer"
    asyncio.run((generate if args.generate else run)(args.fixtures, *corpus))
