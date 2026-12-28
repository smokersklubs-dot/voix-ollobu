"""Model-free coverage of per-turn packaging hints and their isolation."""

import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import aiohttp
from aiohttp.test_utils import TestClient, TestServer

from engine.audio import pcm_info, wav
from engine.glossary import HEADER, PACKAGING, TERMS, prompt, pronounce
from engine.inference import Models, create
from engine.providers import Providers, Transcript
from engine.tts import _diction, synthesize


class Vocabulary(unittest.TestCase):
    def test_strict_language_and_pack(self):
        for lang, words in TERMS.items():
            text = prompt(PACKAGING, lang)
            self.assertTrue(all(term in text for term in words))
            self.assertTrue(
                all(
                    term not in text
                    for other in TERMS
                    if other != lang
                    for term in TERMS[other]
                )
            )
        self.assertEqual(prompt(None, "auto"), "")
        for key, lang in [
            (PACKAGING, "auto"),
            ("", "fr"),
            ("customer", "fr"),
            (False, "en"),
            ({"en": "secret"}, "en"),
        ]:
            with self.assertRaises(ValueError):
                prompt(key, lang)

    def test_pronunciation_only_for_matching_language_and_entire_terms(self):
        original = "BAT CMJN 350 g/m²."
        self.assertEqual(_diction(original, "fr"), original)
        self.assertEqual(
            _diction(original, "fr", glossary=PACKAGING),
            "bon à tirer C M J N 350 grammes par mètre carré.",
        )
        self.assertEqual(
            pronounce("Use CMYK, 300 GSM.", "en", PACKAGING),
            "Use C M Y K, 300 grams per square metre.",
        )
        self.assertEqual(
            pronounce("确认CMYK印刷。", "zh", PACKAGING),
            "确认青色、品红色、黄色和黑色印刷。",
        )
        for text in (
            "BAT007",
            "ABAT",
            "BAT-123",
            "le bat",
            "10,52 €",
            "CMYK",
            "http://localhost/BAT",
            "BAT@example.net",
        ):
            self.assertEqual(pronounce(text, "fr", PACKAGING), text)
        self.assertEqual(pronounce("BAT", "en", PACKAGING), "BAT")

    def test_legacy_or_unrequested_hints_are_not_reported_as_active(self):
        for requested, reply in [
            (None, {"glossary": PACKAGING}),
            (PACKAGING, {}),
            (PACKAGING, {"glossary": True}),
        ]:
            text = Transcript("Bonjour", "fr", reply, glossary=requested)
            self.assertFalse(text.glossary_applied)
            self.assertEqual(text, ("Bonjour", "fr"))

    def test_english_short_context_is_unchanged_unless_hints_are_active(self):
        seen = []

        def decode(_data, **kwargs):
            seen.append(kwargs["audio_ctx"])
            return [SimpleNamespace(text="ok")]

        worker = Models()
        self.addCleanup(lambda: [p.shutdown() for p in worker.pools.values()])
        worker.asr = SimpleNamespace(transcribe=decode, _params=SimpleNamespace())
        with patch.dict(os.environ, WHISPER_AUDIO_CTX="512", WHISPER_ADAPT="1"):
            for pack in (None, PACKAGING, None):
                worker.decode(bytes(64000), "en", glossary=pack)
        self.assertEqual(seen, [256, 512, 256])

    def test_whisper_resets_prompt_after_success_and_error(self):
        seen = []

        def decode(_data, **kwargs):
            self.assertTrue(kwargs["no_context"])
            native._params.initial_prompt = kwargs["initial_prompt"]
            seen.append(kwargs["initial_prompt"])
            if len(seen) == 2:
                raise RuntimeError("decoder failure")
            return [SimpleNamespace(text="ok")]

        native = SimpleNamespace(
            transcribe=decode, _params=SimpleNamespace(initial_prompt="stale")
        )
        worker = Models()
        self.addCleanup(lambda: [p.shutdown() for p in worker.pools.values()])
        worker.fr_asr = worker.asr = native
        for index, (lang, pack) in enumerate(
            [("fr", PACKAGING), ("zh", PACKAGING), ("en", None)]
        ):
            if index == 1:
                with self.assertRaises(RuntimeError):
                    worker.decode(bytes(64000), lang, glossary=pack)
            else:
                self.assertEqual(worker.decode(bytes(64000), lang, glossary=pack), "ok")
            self.assertEqual(native._params.initial_prompt, "")
        self.assertEqual(seen, [prompt(PACKAGING, "fr"), prompt(PACKAGING, "zh"), ""])


class Worker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = patch.dict(os.environ, MODEL_WARMUP="0", VOICE_QWEN="0")
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(TestServer(create()))
        self.addAsyncCleanup(self.client.close)
        await self.client.start_server()
        url = str(self.client.make_url("/")).rstrip("/")
        os.environ.update(
            VOICE_STT_URL=url,
            VOICE_KOKORO_URL=url,
            VOICE_KOKORO_LANGS="fr,en,zh",
            VOICE_KOKORO_IDS="",
            VOICE_LOCAL="1",
            VOICE_KOKORO="1",
        )

    async def test_parallel_clients_do_not_share_glossary(self):
        def synthesize_result(raw, lang, with_language, preview, *, glossary=None):
            return {"text": "hint" if glossary else "default", "language": lang}

        shared = Providers()
        with patch.object(Models, "decode", side_effect=synthesize_result):
            enabled, disabled = await asyncio.gather(
                shared.transcribe(bytes(32000), "fr", glossary=PACKAGING),
                shared.transcribe(bytes(32000), "fr"),
            )
            self.assertEqual((enabled[0], disabled[0]), ("hint.", "default."))
            self.assertTrue(enabled.glossary_applied)
            self.assertFalse(disabled.glossary_applied)
            self.assertEqual(
                (await shared.transcribe(bytes(32000), "fr"))[0], "default."
            )

    async def test_http_and_plain_tts_transmit_only_authorized_notation(self):
        with patch.object(Models, "speak", return_value=b"\x05\x01" * 3000) as speak:
            for opt, expected in [(PACKAGING, "bon à tirer."), (None, "BAT.")]:
                frames = [w async for w in synthesize("BAT.", "ff_siwis", glossary=opt)]
                self.assertEqual(speak.call_args.args[0], expected)
                self.assertGreater(len(pcm_info(frames[0], 24000)[0]), 0)
            response = await self.client.post(
                "/v1/audio/speech",
                headers={HEADER: PACKAGING},
                json={"input": "印刷CMYK。", "voice": "zf_xiaobei"},
            )
            self.assertEqual(response.status, 200)
            await response.read()
            self.assertEqual(speak.call_args.args[0], "印刷青色、品红色、黄色和黑色。")

    async def test_bad_packs_rejected_before_native_execution(self):
        with (
            patch.object(Models, "decode") as decoder,
            patch.object(Models, "speak") as voice,
        ):
            for headers, lang in [
                ([(HEADER, "other")], "fr"),
                ([(HEADER, PACKAGING), (HEADER, "other")], "en"),
                ([(HEADER, PACKAGING)], "auto"),
            ]:
                form = aiohttp.FormData()
                form.add_field("file", wav(bytes(32000)), filename="demo.wav")
                form.add_field("language", lang)
                response = await self.client.post(
                    "/inference", headers=headers, data=form
                )
                self.assertEqual(response.status, 400)
                await response.read()
            response = await self.client.post(
                "/v1/audio/speech",
                headers={HEADER: "other"},
                json={"input": "Bonjour.", "voice": "ff_siwis"},
            )
            self.assertEqual(response.status, 400)
            await response.read()
            decoder.assert_not_called()
            voice.assert_not_called()
