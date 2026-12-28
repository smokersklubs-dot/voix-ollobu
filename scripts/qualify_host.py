"""Two clients, same spoken question, different authorized SQLite rows. Synthetic only."""

import argparse
import asyncio
import socket
from pathlib import Path
import json
import os
import secrets
import subprocess
from contextlib import ExitStack, closing
from time import monotonic
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from engine.audio import pcm_info
from engine.server import app_for
from examples.orders import OrderDesk
from scripts.acceptance import launch, request

MODEL = "http://127.0.0.1:8766"
QUESTION = "Où est ma commande ?"


async def exercise(http, token, pcm, expected, barrier):
    async with http.post(
        "/v1/tickets",
        headers={"Authorization": "Bearer " + token},
        json={"botId": "support", "consent": True, "mode": "call"},
    ) as res:
        res.raise_for_status()
        ticket = (await res.json())["ticket"]
    async with http.ws_connect("/v1/voice/support") as ws:
        await ws.send_json(
            {
                "type": "hello",
                "mode": "call",
                "sampleRate": 16000,
                "ticket": ticket,
                "lang": "fr",
                "voice": "ff_siwis",
            }
        )
        ready = await ws.receive_json()
        assert ready["type"] == "ready" and ready["llm"] == "host"
        await barrier.wait()
        start = monotonic()
        for index in range(0, len(pcm), 640):
            await asyncio.sleep(max(0, start + index / 32000 - monotonic()))
            await ws.send_bytes(pcm[index : index + 640])
        transcript, reply, samples = [], [], 0
        timing = {}
        while True:
            event = await ws.receive_json()
            kind = event["type"]
            assert kind not in {"error", "draft", "notice", "barge_in"}, event.get(
                "key"
            )
            if kind == "final":
                transcript.append(event["text"])
            elif kind == "reply":
                reply.append(event["text"])
            elif kind == "audio":
                assert event["voice"] == "ff_siwis"
                raw, _ = pcm_info(await ws.receive_bytes(), 24000)
                samples += len(raw) // 2
                # Backpressure credit only. Never claim a hardware or browser render.
                await ws.send_json({"type": "played", "id": event["id"]})
            elif kind == "metrics":
                timing.update(
                    {k: v for k, v in event.items() if k.endswith("Ms") and k != "atMs"}
                )
            elif kind == "drained":
                assert not event["renderConfirmed"]
                break
        assert len(transcript) == 1 and reply == [expected] and samples > 2400, (
            transcript,
            reply,
        )
        assert "hostMs" in timing and "sttMs" in timing
        return {
            "recognized": transcript[0],
            "answer": reply[0],
            "samples24k": samples,
            "timing": timing,
        }


async def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--rounds", type=int, choices=[1, 2, 3], default=1)
    args = parser.parse_args()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("VOICE_", "WHISPER_", "MODEL"))
    }
    env.update(
        MODELS_BIND="127.0.0.1",
        MODELS_PORT="8766",
        MODEL_DIR="models",
        WHISPER_FR_SMALL="1",
        WHISPER_ADAPT="1",
        WHISPER_AUDIO_CTX="512",
        MODEL_WARMUP="1",
        MODEL_THREADS="3",
        VOICE_STT_URL=MODEL,
        VOICE_KOKORO_URL=MODEL,
        VOICE_KOKORO_LANGS="fr",
        VOICE_REQUIRE_SCOPE="1",
    )
    with (
        ExitStack() as stack,
        patch.dict(os.environ, env, clear=True),
        closing(OrderDesk()) as desk,
    ):
        launch(stack, "engine.inference", env, MODEL + "/health")
        signal = request(
            MODEL + "/v1/audio/speech",
            {"input": QUESTION, "voice": "ff_siwis", "response_format": "wav"},
        )
        pcm = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                "pipe:0",
                "-ar",
                "16000",
                "-f",
                "s16le",
                "pipe:1",
            ],
            input=signal,
            check=True,
            capture_output=True,
        ).stdout
        pcm = bytes(3840) + pcm + bytes(30080)
        keys = {k: secrets.token_urlsafe(32) for k in ("alpha", "beta")}
        barrier = asyncio.Barrier(2)
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        os.environ["VOICE_ORIGINS"] = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = TestServer(
            app_for(keys, ":memory:", host=desk), socket_factory=lambda *_: sock
        )
        async with (
            TestClient(server) as http,
            asyncio.timeout(75 + 60 * args.rounds),
        ):
            async with asyncio.TaskGroup() as group:
                tasks = [
                    group.create_task(exercise(http, keys[k], pcm, expected, barrier))
                    for k, expected in [
                        ("alpha", "Votre commande est prête."),
                        ("beta", "Votre commande est en route."),
                    ]
                ]
            results = [task.result() for task in tasks]
            browser = None
            if args.browser:
                from tests.browser_host import browsers

                browser = await browsers(http, keys, signal, args.rounds)
        report = json.dumps(
            {
                "question": QUESTION,
                "input": "Kokoro synthetic",
                "store": "SQLite in-memory",
                "clients": results,
                "playback": "simulated credits only",
                "browser": browser,
            },
            ensure_ascii=False,
            indent=2,
        )
        if args.out:
            with args.out.open("x", encoding="utf-8") as file:
                file.write(report + "\n")
        print(report)


if __name__ == "__main__":
    asyncio.run(main())
