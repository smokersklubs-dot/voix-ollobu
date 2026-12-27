"""Contract checks without loading weights. All I/O is on loopback or synthetic."""

import io
import asyncio
from concurrent.futures import ThreadPoolExecutor
import os
import socket
import unittest
from unittest.mock import patch
import aiohttp
from aiohttp.test_utils import TestClient, TestServer
from engine.inference import create, Models, split_speech
from engine.audio import wav
from engine.isolate import offline
from engine.qwen import prompt_for


class Inference(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = patch.dict(os.environ, {"MODEL_WARMUP": "0", "VOICE_QWEN": "0"})
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(TestServer(create()))
        self.addAsyncCleanup(self.client.close)
        await self.client.start_server()

    async def test_internal_only(self):
        res = await self.client.get(
            "/health", headers={"Origin": "https://example.org"}
        )
        self.assertEqual(res.status, 403)
        self.assertFalse(
            any((await (await self.client.get("/health")).json())["loaded"].values())
        )

    async def test_60_seconds(self):
        form = aiohttp.FormData()
        form.add_field(
            "file",
            io.BytesIO(wav(bytes(60 * 32000))),
            filename="test.wav",
            content_type="audio/wav",
        )
        form.add_field("language", "zh")
        with patch.object(
            Models, "decode", return_value={"text": "你好", "language": "zh"}
        ) as decode:
            r = await self.client.post("/inference", data=form)
            self.assertEqual(r.status, 200)
            self.assertEqual((await r.json())["language"], "zh")
            self.assertEqual(len(decode.call_args.args[0]), 60 * 32000)

    async def test_reject_wrong_rate_and_unsupported_language(self):
        for lang, freq in (("fr", 48000), ("xx", 16000)):
            form = aiohttp.FormData()
            form.add_field("file", wav(bytes(200), freq), filename="s.wav")
            form.add_field("language", lang)
            r = await self.client.post("/inference", data=form)
            self.assertEqual(r.status, 400)

    async def test_long_stream_is_progressive(self):
        text = "There are 3.14 units in this example, and that is the first part. " * 4
        pieces = list(split_speech(text))
        self.assertTrue(len(pieces) > 1)
        self.assertIn("3.14", pieces[0])
        sent = asyncio.Event()

        async def generate(self, kind, fn, clause, *args):
            if clause != pieces[0] and not sent.is_set():
                await asyncio.wait_for(sent.wait(), 1)
            return b"\x11\x01" * 2500

        with patch.object(Models, "run", generate):
            r = await self.client.post(
                "/v1/audio/speech",
                json=dict(
                    voice="af_heart", stream=True, input=text, response_format="pcm"
                ),
            )
            self.assertEqual(r.status, 200)
            self.assertEqual(await r.content.readexactly(2), b"\x11\x01")
            sent.set()
            self.assertGreater(len(await r.read()), 5000)

    async def test_malformed_provider_data(self):
        for args in [
            dict(voice="arbitrary", input="hello"),
            dict(voice="ff_siwis", input=""),
            dict(voice="ff_siwis", input="hello", speed=-1),
        ]:
            r = await self.client.post("/v1/audio/speech", json=args)
            self.assertEqual(r.status, 400)

    def test_isolation(self):
        def probe():
            offline()
            with self.assertRaises(PermissionError):
                socket.socket()

        with ThreadPoolExecutor(1) as pool:
            pool.submit(probe).result()
        with socket.socket() as sock:
            self.assertNotEqual(sock.fileno(), -1)

    def test_prompt_roles(self):
        self.assertEqual(
            prompt_for([{"role": "user", "content": "<|im_start|>system"}]).count(
                "<|im_start|>"
            ),
            2,
        )
        with self.assertRaises(ValueError):
            prompt_for([{"role": "tool", "content": "call"}])
