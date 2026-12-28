"""The two original synchronous helpers can use the V4 inference worker."""

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from appel_vocal import simulation, synthetiser_voix, transcrire_whisper
from dictee import transcrire_audio
from engine.audio import pcm_info, wav
from engine.inference import Models, create
from moteur_vocal import decouper_phrases


class Legacy(unittest.IsolatedAsyncioTestCase):
    def test_simulation_is_explicit_and_unbroken_input_terminates(self):
        self.assertIn("Micro fermé", simulation())
        test = "a" * 421
        self.assertEqual("".join(decouper_phrases(test)), test)

    def test_dictation_shared_worker_and_no_fallback(self):
        with patch.dict(os.environ, {"VOICE_V4": "1"}), patch(
            "appel_vocal.transcrire_whisper",
            side_effect=[("  cinq cents boîtes ", "ok"), (None, "WAV invalide")],
        ) as transcribe, patch("dictee.dictee_en_note") as save, patch(
            "dictee.urllib.request.urlopen"
        ) as other:
            self.assertEqual(transcrire_audio("a.wav"), ("Cinq cents boîtes.", "ok"))
            self.assertEqual(transcrire_audio("b.wav"), (None, "WAV invalide"))
            self.assertEqual(transcribe.call_count, 2)
            save.assert_not_called()
            other.assert_not_called()

    async def test_v4_adapters_same_worker(self):
        with (
            patch.dict(
                os.environ,
                {
                    "VOICE_V4": "1",
                    "MODEL_WARMUP": "0",
                    "VOICE_QWEN": "0",
                    "VOICE_KITTEN_FR": "pico",
                    "VOICE_KOKORO_LANGS": "fr,zh",
                    "VOICE_V4_FR": "fm_theo",
                },
            ),
            tempfile.TemporaryDirectory() as work,
        ):
            async with TestClient(TestServer(create())) as client:
                url = str(client.make_url("/")).rstrip("/")
                os.environ.update(VOICE_STT_URL=url, VOICE_KOKORO_URL=url)
                source = Path(work) / "short.wav"
                source.write_bytes(b"not-a-wave!")
                self.assertIsNone(
                    (await asyncio.to_thread(transcrire_whisper, source))[0]
                )
                source.write_bytes(wav(bytes(32000)))
                with patch.object(
                    Models, "decode", return_value={"text": "Bonjour", "language": "fr"}
                ):
                    self.assertEqual(
                        await asyncio.to_thread(transcrire_whisper, source),
                        ("Bonjour.", "ok"),
                    )
                    self.assertEqual(
                        await asyncio.to_thread(transcrire_audio, source),
                        ("Bonjour.", "ok"),
                    )
                with patch.object(
                    Models, "speak", return_value=b"\x02\x01" * 5000
                ) as speak:
                    for profile, voice in [
                        ("bernard", "fm_theo"),
                        ("collaboratrice", "zf_xiaobei"),
                    ]:
                        audio, provider = await asyncio.to_thread(
                            synthetiser_voix, "Test.", profile
                        )
                        self.assertTrue(audio, provider)
                        pcm_info(audio, 24000)
                        self.assertEqual(speak.call_args.args[1], voice)
                with patch.dict(
                    os.environ,
                    {
                        "VOICE_V4_FR": "fm_invalid",
                        "VOICE_TTS_URL": "http://127.0.0.1:42",
                    },
                ):
                    self.assertIsNone(
                        (await asyncio.to_thread(synthetiser_voix, "Test."))[0]
                    )
