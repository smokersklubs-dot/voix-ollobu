"""Two simultaneous accounts with real speech models and delayed client credits."""

import asyncio
import json
import os
from pathlib import Path
import secrets
import time
import subprocess
from contextlib import ExitStack
from aiohttp import ClientSession
from engine.audio import pcm_info
from scripts.acceptance import launch, request

URL = "http://127.0.0.1:8765"
MODEL = "http://127.0.0.1:8766"


async def client(token, lang, voice, pcm, barrier):
    async with ClientSession(headers={"Authorization": "Bearer " + token}) as http:

        async def open_socket():
            async with http.post(
                URL + "/v1/tickets",
                json=dict(botId="shared", consent=True, mode="call"),
            ) as r:
                ticket = (await r.json())["ticket"]
            ws = await http.ws_connect(URL + "/v1/voice/shared")
            await ws.send_json(
                dict(
                    type="hello",
                    sampleRate=16000,
                    ticket=ticket,
                    mode="call",
                    lang=lang,
                    voice=voice,
                )
            )
            ready = await ws.receive_json(timeout=4)
            assert ready["type"] == "ready" and ready["voice"] == voice
            return ws, ready["callId"]

        old, oldid = await open_socket()
        await old.send_bytes(pcm[:3200])
        assert (await old.receive_json())["type"] == "capture_ready"
        # Abrupt loss. Reconnect using a new one-shot ticket, never replay a buffered turn.
        old._response.connection.transport.abort()
        await old.close()
        ws, newid = await open_socket()
        assert oldid != newid
        await barrier.wait()
        started = time.monotonic()
        frames = 0
        for n, i in enumerate(range(0, len(pcm), 3200)):
            await asyncio.sleep([0.05, 0.14, 0.08, 0.13][n % 4])
            await ws.send_bytes(pcm[i : i + 3200])
        final = None
        ms = 0
        async with asyncio.timeout(80):
            while True:
                e = await ws.receive_json()
                if e["type"] == "final":
                    assert final is None and e["lang"] == lang
                    final = e["text"]
                if e["type"] == "audio":
                    assert e["voice"] == voice and final
                    block = await ws.receive_bytes()
                    raw, rate = pcm_info(block)
                    frames += 1
                    ms += len(raw) * 500 / rate
                    await asyncio.sleep(0.075)
                    # Flow-control simulation only. No rendered acknowledgments.
                    await ws.send_json(dict(type="played", id=e["id"]))
                if e["type"] == "drained":
                    assert not e["renderConfirmed"] and frames > 0
                    break
                assert e["type"] not in ["notice", "error", "draft"], (
                    lang,
                    e.get("key"),
                    e.get("code"),
                )
        async with http.get(URL + "/v1/me/shared") as r:
            assert (await r.json())["voice"] == voice
        await ws.close()
        return dict(
            lang=lang,
            transcript=final,
            voice=voice,
            chunks=frames,
            pcmMs=round(ms),
            elapsedMs=round(1000 * (time.monotonic() - started)),
            freshSession=True,
        )


async def main():
    keys = {k: secrets.token_urlsafe(32) for k in ("first", "second")}
    env = dict(
        os.environ,
        MODELS_BIND="127.0.0.1",
        MODELS_PORT="8766",
        VOICE_BIND="127.0.0.1",
        MODEL_WARMUP="1",
        WHISPER_FR_SMALL=os.getenv("WHISPER_FR_SMALL", "1"),
        WHISPER_ADAPT=os.getenv("WHISPER_ADAPT", "1"),
        VOICE_WARM_CONTROLS="1",
        WHISPER_AUDIO_CTX="512",
        VOICE_QWEN="1",
        MODEL_THREADS="3",
        VOICE_STT_URL=MODEL,
        VOICE_KOKORO_URL=MODEL,
        VOICE_KOKORO_LANGS="fr,en,zh",
        VOICE_LLM_URL=MODEL,
        VOICE_DB=":memory:",
        VOICE_KEYS_JSON=json.dumps(keys),
        VOICE_PARTIALS="1",
    )
    with ExitStack() as stack:
        launch(stack, "engine.inference", env, MODEL + "/health")
        launch(stack, "engine.server", env, URL + "/healthz")
        barrier = asyncio.Barrier(2)
        clients = []
        for key, lang, voice, phrase in [
            ("first", "fr", "ff_siwis", "Quelle est la capitale de la France ?"),
            ("second", "en", "am_michael", "What is the capital of England?"),
        ]:
            data = request(
                MODEL + "/v1/audio/speech",
                dict(input=phrase, voice=voice, response_format="wav"),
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
                input=data,
                check=True,
                capture_output=True,
            ).stdout
            clients.append(
                client(
                    keys[key], lang, voice, bytes(3200) + pcm + bytes(26000), barrier
                )
            )
        rows = await asyncio.gather(*clients)
        print(rows)
        Path("docs/v3/duplex.json").write_text(
            json.dumps(
                {
                    "scope": "loopback, synthetic PCM, no playback, simulated credits",
                    "jitterMs": [50, 140, 80, 130],
                    "creditDelayMs": 75,
                    "clients": rows,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n"
        )


if __name__ == "__main__":
    asyncio.run(main())
