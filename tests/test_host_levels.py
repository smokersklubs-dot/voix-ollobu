"""One loudness trim, regardless of the host's supported wire format."""

import os
import unittest
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from engine.audio import pcm_info
from engine.inference import Models, create
from engine.levels import balance, voice_gain


class LevelProtocol(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                MODEL_WARMUP="0",
                VOICE_QWEN="0",
                VOICE_KITTEN_FR="pico",
                VOICE_KITTEN_LEVELS="1",
            )
        )
        self.client = TestClient(TestServer(create()))
        self.addAsyncCleanup(self.client.close)
        await self.client.start_server()
        self.raw = bytes.fromhex("e803 ffff 0000 007f 00ff") * 500
        self.enterContext(patch.object(Models, "speak", return_value=self.raw))

    async def sound(self, voice="ff_amelie", fmt="pcm", stream=True, headers=None):
        data = {
            "model": "kokoro",
            "input": "Bonjour.",
            "voice": voice,
            "response_format": fmt,
            "stream": stream,
        }
        async with self.client.post(
            "/v1/audio/speech", json=data, headers=headers
        ) as res:
            self.assertEqual(res.status, 200)
            self.assertEqual(res.headers["Cache-Control"], "no-store")
            buf = await res.read()
            return pcm_info(buf, 24000)[0] if fmt == "wav" else buf

    async def test_unmodified_host_only_receives_one_trim(self):
        gain = voice_gain("ff_amelie")
        expected = balance(self.raw, gain)
        self.assertNotEqual(expected, self.raw)
        for fmt, stream in [("wav", False), ("pcm", False), ("pcm", True)]:
            with self.subTest(fmt=fmt, stream=stream):
                self.assertEqual(await self.sound(fmt=fmt, stream=stream), expected)
                self.assertEqual(
                    await self.sound(
                        fmt=fmt, stream=stream, headers={"X-Ollobu-Level": "client-v1"}
                    ),
                    self.raw,
                )

    async def test_other_voices_and_opt_out_keep_original_pcm(self):
        self.assertEqual(await self.sound(voice="ff_siwis"), self.raw)
        os.environ["VOICE_KITTEN_LEVELS"] = "0"
        self.assertEqual(await self.sound(), self.raw)
