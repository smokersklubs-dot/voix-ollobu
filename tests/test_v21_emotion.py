"""V21. Contrôle acoustique et flux aligné sans poids ni périphérique."""

import os
import unittest
from unittest.mock import patch

import numpy as np
from aiohttp.test_utils import TestServer

from engine.alignment import PredictedAudio
from engine.inference import Models, create
from engine.prosody import delivery_style, render_intonation
from engine.tts import synthesize


def pulse(hz):
    t = np.arange(36000) / 24000
    envelope = 4000 + 13500 * np.exp(-(((t - 0.64) / 0.095) ** 2))
    return np.rint(np.sin(2 * np.pi * hz * t) * envelope).astype("<i2").tobytes()


def crest(pcm):
    # Independent pitch estimate over the known peak of the synthetic vowel.
    region = np.frombuffer(pcm, dtype="<i2")[13920:16800].astype(float)
    spectrum = np.fft.rfft(region * np.hanning(len(region)), 24000)
    return np.abs(spectrum).argmax(), region.std()


@patch.dict(os.environ, VOICE_V21_EMOTION="1")
class Emotion(unittest.TestCase):
    def test_acoustic_direction_in_both_registers(self):
        for voice, hz in (("ff_amelie", 211), ("fm_theo", 118)):
            pcm = pulse(hz)
            for text, style, sign in [
                ("Bravo !", "lively", 1),
                ("Je comprends.", "warm", -1),
                ("On essaie ensemble ?", "warm", 1),
            ]:
                with self.subTest(voice=voice, text=text):
                    with patch.dict(os.environ, VOICE_V21_EMOTION="0"):
                        old = render_intonation(pcm, text, style, voice=voice)
                    new = render_intonation(pcm, text, style, voice=voice)
                    self.assertEqual(len(new), len(pcm))
                    a, b = crest(old), crest(new)
                    self.assertGreater(sign * (int(b[0]) - int(a[0])), 1)
                    self.assertGreater(sign * (b[1] / a[1] - 1), 0.025)

    def test_numeric_and_error_guards_take_priority(self):
        pcm = pulse(125)
        for text in (
            "Super, le paiement a échoué !",
            "Bravo, une erreur !",
            "Ça coûte trente euros.",
            "Bonne nouvelle, 350 unités !",
            "Ce n’est pas une bonne nouvelle !",
            "Ce n’est pas vraiment une excellente nouvelle !",
        ):
            with self.subTest(text=text):
                result = render_intonation(pcm, text, "lively", voice="fm_theo")
                self.assertIs(result, pcm)
        self.assertEqual(
            delivery_style("À votre rythme.", "lively", "ff_amelie"), "warm"
        )
        with patch.dict(os.environ, VOICE_V21_EMOTION="0"):
            self.assertEqual(delivery_style("Erreur !", "lively", "fm_theo"), "lively")

    def test_scope_and_silences(self):
        pcm = pulse(205)
        raw = pcm + bytes(24000) + pcm
        text = "Bonne nouvelle, tu as réussi !"
        self.assertIs(render_intonation(raw, text, "neutral", voice="ff_amelie"), raw)
        new = render_intonation(raw, text, "lively", voice="ff_amelie")
        self.assertEqual(new[len(pcm) : -len(pcm)], bytes(24000))
        old = render_intonation(raw, text, "lively", voice="ff_lea")
        self.assertNotEqual(new, old)
        with patch.dict(os.environ, VOICE_V21_EMOTION="0"):
            self.assertEqual(
                old, render_intonation(raw, text, "lively", voice="ff_lea")
            )


class Streaming(unittest.IsolatedAsyncioTestCase):
    async def test_studio_and_worker_preserve_marks_and_guard_before_diction(self):
        source = PredictedAudio(pulse(118))
        source.alignment = ((0, 960, "a"),)
        profile = dict(id="fm_theo", lang="fr", available=True, provider="kitten")

        async def render(text, style):
            return [part async for part in synthesize(text, "fm_theo", style=style)]

        with (
            patch.dict(
                os.environ,
                MODEL_WARMUP="0",
                VOICE_QWEN="0",
                VOICE_DIRECT_DIR="",
                VOICE_KITTEN_FR="pico",
                VOICE_BREATH="0",
                VOICE_V21_EMOTION="1",
            ),
            patch("engine.tts.voices", return_value=[profile]),
            patch.object(Models, "speak", return_value=source),
        ):
            async with TestServer(create()) as server:
                url = str(server.make_url("/")).rstrip("/")
                with patch("engine.tts._endpoint", return_value=url):
                    for line in ("À 15h !", "Cela fera 35 € !", "Une erreur !"):
                        self.assertEqual(
                            await render(line, "lively"), await render(line, "neutral")
                        )
                    new = await render("Bravo !", "lively")
                    with patch.dict(os.environ, VOICE_V21_EMOTION="0"):
                        old = await render("Bravo !", "lively")
                    self.assertNotEqual(old, new)
                    self.assertEqual(list(map(len, new)), list(map(len, old)))
                    self.assertEqual(new[0].phonemes, old[0].phonemes)
                    self.assertEqual(new[0].phonemes[0]["endMs"], 40)
                    self.assertTrue(new[0].phonemes[0]["predicted"])
                    self.assertEqual(source, pulse(118))
