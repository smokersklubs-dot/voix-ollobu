"""Experimental private inference only. Never change call language selection."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer

from engine.audio import wav
from engine.catalogue import EXTRA_VOICES, installed, style_vector, MODEL_LANG
from engine.inference import Models, create
from engine.session import settings
from scripts.qualify_languages import normalized


class WorkerLanguages(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                VOICE_EXTRA_LANGS="",
                MODEL_WARMUP="0",
                VOICE_QWEN="0",
                VOICE_KITTEN_FR="0",
            )
        )
        self.client = TestClient(TestServer(create()))
        self.addAsyncCleanup(self.client.close)
        await self.client.start_server()
        self.pcm = b"\x18\x04" * 12000
        self.synth = self.enterContext(
            patch.object(Models, "speak", return_value=self.pcm)
        )
        self.recognize = self.enterContext(
            patch.object(
                Models,
                "recognize",
                return_value={"text": "Buenos días", "language": "es"},
            )
        )

    async def synthesize(self, voice):
        return await self.client.post(
            "/v1/audio/speech", json={"voice": voice, "input": "Buenos días"}
        )

    async def decode(self, lang):
        form = FormData()
        form.add_field(
            "file", wav(self.pcm), filename="x.wav", content_type="audio/wav"
        )
        form.add_field("language", lang)
        return await self.client.post("/inference", data=form)

    async def test_disabled_by_default_and_explicit_allowlist(self):
        self.assertEqual((await self.synthesize("ef_dora")).status, 400)
        self.assertEqual((await self.decode("es")).status, 400)
        with self.assertRaises(ValueError):
            style_vector("ef_dora", {})
        os.environ["VOICE_EXTRA_LANGS"] = "pt, es,zz,ja"
        for key in ("hf_alpha", "if_sara", "jf_nezumi"):
            self.assertEqual((await self.synthesize(key)).status, 400)
        for tag in ("zz", "it", "hi", "ja"):
            self.assertEqual((await self.decode(tag)).status, 400)
        self.synth.assert_not_called()
        self.recognize.assert_not_called()
        self.assertEqual((await self.synthesize("ef_dora")).status, 200)
        self.assertEqual((await self.decode("es")).status, 200)
        self.assertEqual(self.recognize.call_args.args[1], "es")
        self.assertEqual(style_vector("ef_dora", {}), "ef_dora")
        self.assertEqual(MODEL_LANG["pf_dora"], "pt-br")
        with self.assertRaises(ValueError):
            settings({"lang": "es"}, {})

    def test_only_installed_and_enabled(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "voices.bin"
            with ZipFile(path, "w") as archive:
                for key in ("ef_dora", "im_nicola", "pf_dora", "jf_nezumi", "hf_alpha"):
                    archive.writestr(key + ".npy", b"")
            self.assertFalse(installed(path))
            os.environ["VOICE_EXTRA_LANGS"] = "it,es,pt,hi"
            rows = installed(path)
            self.assertEqual(
                {r["id"] for r in rows}, {"ef_dora", "im_nicola", "pf_dora", "hf_alpha"}
            )
            self.assertTrue(all(r["experimental"] for r in rows))
            self.assertEqual(len(EXTRA_VOICES), 12)

    def test_marks_numbers_and_accents_survive_scoring(self):
        self.assertEqual(normalized("¿Cómo?"), normalized("cómo."))
        self.assertNotEqual(normalized("sí"), normalized("si"))
        self.assertNotEqual(normalized("तैयार है।"), normalized("तेयार है"))
        self.assertNotEqual(normalized("50"), normalized("500"))
