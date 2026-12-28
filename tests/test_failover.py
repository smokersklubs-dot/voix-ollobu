"""An unavailable Kokoro endpoint must lead to audible local PCM, once."""

import os
import unittest
from unittest.mock import patch
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from engine.server import app_for
from engine.audio import pcm_info, level


class RealFallback(unittest.IsolatedAsyncioTestCase):
    async def test_unavailable_kokoro_to_espeak(self):
        calls = []

        async def offline(request):
            calls.append((await request.json())["voice"])
            raise web.HTTPServiceUnavailable()

        fixture = web.Application()
        fixture.router.add_post("/v1/audio/speech", offline)
        async with TestServer(fixture) as down, patch_env(str(down.make_url("/"))):
            key = "test-voice-failover-key-local-only"
            async with TestClient(
                TestServer(app_for({"a": key}, ":memory:"))
            ) as client:
                response = await client.post(
                    "/v1/tickets",
                    headers={"Authorization": "Bearer " + key},
                    json={"botId": "local", "consent": True, "mode": "preview"},
                )
                ticket = (await response.json())["ticket"]
                socket = await client.ws_connect("/v1/voice/local")
                await socket.send_json(
                    dict(
                        type="hello",
                        ticket=ticket,
                        mode="preview",
                        sampleRate=16000,
                        voice="ff_siwis",
                        lang="fr",
                    )
                )
                self.assertEqual((await socket.receive_json())["tts"], "kokoro")
                await socket.send_json(
                    dict(type="preview", text="La voix locale fonctionne.")
                )
                blocks = []
                notices = []
                while True:
                    event = await socket.receive_json(timeout=8)
                    if event["type"] == "notice":
                        self.assertEqual(event["key"], "call.fallback")
                        notices.append(event["provider"])
                    if event["type"] == "audio":
                        self.assertEqual(event["voice"], "espeak-fr-f")
                        raw, hz = pcm_info(await socket.receive_bytes())
                        blocks.append(raw)
                        await socket.send_json(dict(type="played", id=event["id"]))
                    if event["type"] == "drained":
                        self.assertFalse(event["renderConfirmed"])
                        break
                self.assertEqual(calls, ["ff_siwis", "fr-nacre"])
                self.assertEqual(notices, ["kokoro", "espeak"])
                audio = b"".join(blocks)
                self.assertGreater(len(audio), hz)
                self.assertGreater(level(audio), 200)
                await socket.close()


class patch_env:
    def __init__(self, url):
        self.guard = patch.dict(
            os.environ,
            VOICE_KOKORO_URL=url,
            VOICE_KOKORO="1",
            VOICE_LOCAL="1",
            VOICE_KOKORO_LANGS="fr",
            VOICE_KOKORO_IDS="",
            VOICE_FR_NACRE="1",
        )

    async def __aenter__(self):
        self.guard.start()

    async def __aexit__(self, *args):
        self.guard.stop()
