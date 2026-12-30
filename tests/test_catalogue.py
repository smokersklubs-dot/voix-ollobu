"""Catalogue and prosody tests without model weights."""

import os
import struct
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from aiohttp.test_utils import TestClient, TestServer

from engine.catalogue import (
    ALL_VOICES,
    BASE_VOICES,
    MODEL_LANG,
    installed,
    style_vector,
)
from engine.inference import create
from engine.prosody import ConversationDelivery, contextual_rate, intent
from engine.tts import voices


class Pack(unittest.IsolatedAsyncioTestCase):
    def test_inventory(self):
        self.assertEqual(
            Counter(k[:1] for k in BASE_VOICES), {"a": 20, "b": 8, "z": 8, "f": 1}
        )
        self.assertEqual(len(ALL_VOICES), 39)
        self.assertEqual(MODEL_LANG["bf_emma"], "en-gb")
        self.assertEqual(MODEL_LANG["af_bella"], "en-us")
        with patch.dict(
            os.environ,
            {
                "VOICE_KOKORO_URL": "http://kokoro:8880",
                "VOICE_KOKORO_LANGS": "fr,en,zh",
                "VOICE_KOKORO_IDS": "",
                "VOICE_KOKORO_MIX": "1",
                "VOICE_FR_NACRE": "1",
                "VOICE_KOKORO": "1",
                "VOICE_LOCAL": "1",
            },
        ):
            selected = [
                v for v in voices() if v["provider"] == "kokoro" and v["available"]
            ]
        self.assertEqual(set(ALL_VOICES), {v["id"] for v in selected})
        self.assertEqual(len({v["modelVoice"] for v in selected}), 39)
        self.assertTrue(all(v["license"] == "Apache-2.0" for v in selected))
        self.assertEqual(Counter(v["kind"] for v in selected), {"native": 37, "mix": 2})

    async def test_server_inventory_is_limited_to_installed_ids(self):
        with (
            TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"MODEL_WARMUP": "0", "VOICE_QWEN": "0"}),
            patch("engine.inference.BASE", Path(tmp)),
        ):
            file = Path(tmp) / "voices-v1.0.bin"
            self.assertEqual(installed(file), [])
            file.write_bytes(b"bad")
            self.assertEqual(installed(file), [])
            with ZipFile(file, "w") as archive:
                for v in ("ff_siwis", "am_michael", "af_bella", "custom"):
                    archive.writestr(v + ".npy", b"fixture")
            async with TestClient(TestServer(create())) as client:
                data = await (await client.get("/v1/audio/voices")).json()
                self.assertEqual(data["default_voice"], "ff_siwis")
                self.assertEqual(
                    {v["id"] for v in data["voices"]},
                    {"ff_siwis", "ff_nacre", "am_michael", "af_bella"},
                )
                self.assertNotIn("af_amber", {v["id"] for v in data["voices"]})

    def test_aliases_and_fixed_mix(self):
        bank = {"af_heart": 3.0, "af_bella": 0.0, "ff_siwis": 1.0, "am_michael": 0.0}
        for alias in ("ff_nacre", "fr-nacre"):
            self.assertEqual(style_vector(alias, bank), 0.72)
        for alias in ("af_amber", "mix-amber", "af_heart(2)+af_bella(1)"):
            self.assertEqual(style_vector(alias, bank), 2.0)
        with self.assertRaises(ValueError):
            style_vector("af_heart(3)+af_bella(1)", bank)


class Delivery(unittest.TestCase):
    def test_multilingual_cues(self):
        for phrase in ("Je comprends.", "Take your time.", "慢慢来。"):
            self.assertEqual(intent(phrase), "reassure")
            self.assertLess(contextual_rate(phrase, 1, "neutral"), 1)
        for phrase in ("Bien joué !", "Great news!", "太好了！"):
            self.assertEqual(intent(phrase), "celebrate")
            self.assertGreater(contextual_rate(phrase, 1, "neutral"), 1)
        for phrase in ("Tu veux essayer ?", "Shall we?", "你准备好了吗？"):
            self.assertEqual(intent(phrase), "question")
        self.assertEqual(intent("Attention !"), "statement")
        self.assertEqual(intent("First,"), "continue")
        self.assertEqual(contextual_rate("Bravo !", 1.4, "neutral"), 1.4)
        self.assertEqual(contextual_rate("Take your time.", 0.7, "calm"), 0.7)

    def test_optional_air_requires_complete_long_signal(self):
        pcm = struct.pack("<h", 1000) * 24000

        def tail(text="Je comprends.", style="warm", breath=True, n=4, silence=0):
            p = ConversationDelivery(text, style, 24000, breathe=breath)
            for _ in range(n):
                p.apply(pcm)
            if silence:
                p.apply(bytes(2 * silence))
            return p.tail()

        self.assertFalse(any(tail(breath=False)))
        self.assertFalse(any(tail(style="lively")))
        self.assertFalse(any(tail(text="Ça va ?")))
        self.assertFalse(any(tail(text="Je comprends, et toi ?")))
        self.assertFalse(any(tail(text="Take your time,")))
        self.assertFalse(any(tail(text="慢慢来")))
        self.assertTrue(any(tail(text="慢慢来。")))
        self.assertFalse(any(tail(n=3)))
        self.assertFalse(any(tail(silence=4800)))
        sample = tail()
        self.assertTrue(any(sample))
        self.assertLessEqual(
            max(abs(v) for (v,) in struct.iter_unpack("<h", sample)), 135
        )
        self.assertEqual(sample, tail())
