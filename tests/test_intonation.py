"""VOIX-16. Analytic tones and local streaming tests, without model weights."""

import os
import unittest
from unittest.mock import patch

import numpy as np
from aiohttp.test_utils import TestClient, TestServer

from engine.alignment import MIME, PredictedAudio, PredictiveStream
from engine.inference import Models, create
from engine.prosody import render_intonation


def tone(hz, amplitude=13600):
    wave = np.sin(np.arange(48000) * (2 * np.pi * hz / 24000))
    return (wave * amplitude).astype("<i2").tobytes()


def cycles(pcm, start):
    # Independent pitch check from positive zero crossings over 200 ms.
    frame = np.frombuffer(pcm, dtype="<i2")[start : start + 4800]
    return np.count_nonzero((frame[:-1] < 0) & (frame[1:] >= 0)) * 5


class Contour(unittest.TestCase):
    def test_motion_in_two_registers(self):
        for hz in (114, 198):
            original = tone(hz)
            question = render_intonation(original, "Tu veux essayer ?", "warm")
            comfort = render_intonation(original, "Je comprends.", "calm")
            joy = render_intonation(original, "Bravo !", "lively")
            self.assertGreater(cycles(question, 42000), hz * 1.06)
            self.assertLess(cycles(comfort, 42000), hz * 0.99)
            self.assertGreater(cycles(joy, 2400), hz * 1.03)
            for audio in (question, comfort, joy):
                self.assertEqual(len(audio), len(original))

    def test_question_after_frication_keeps_timing_and_silence(self):
        # A low ending after 200 ms of aperiodic material. Measure the final
        # periods independently from the autocorrelation used by the renderer.
        start = tone(110)[:48000]
        noise = (
            np.random.default_rng(42)
            .integers(-2500, 2500, size=4800, dtype="<i2")
            .tobytes()
        )
        silence = bytes(7200)
        boundary = len(start) + len(noise)

        def movement(data):
            x = np.frombuffer(data[boundary : -len(silence)], "<i2")
            marks = np.flatnonzero((x[:-1] < 0) & (x[1:] >= 0))
            pitch = 24000 / np.diff(marks)
            return np.median(pitch[:4]), np.median(pitch[-5:-1])

        for onset, release in [(98, 84), (110, 134)]:
            phase = np.cumsum(np.linspace(onset, release, 4560)) * (2 * np.pi / 24000)
            last = (9000 * np.sin(phase)).astype("<i2").tobytes()
            original = start + noise + last + silence
            rendered = render_intonation(original, "Tu reprends ?", "warm")
            self.assertEqual(len(rendered), len(original))
            self.assertEqual(rendered[-len(silence) :], silence)
            middle = slice(len(start) + 2400, boundary - 2400)
            self.assertEqual(rendered[middle], original[middle])
            first, final = movement(rendered)
            self.assertGreater(final, first + 8)
            # Do not double an existing rise.
            if release > onset:
                self.assertLess(final, 1.07 * release)

    def test_high_register_matches_the_previous_question(self):
        original = tone(198)
        with patch("engine.prosody._question_tail", return_value=False):
            previous = render_intonation(original, "Tu veux essayer ?", "calm")
        self.assertEqual(
            render_intonation(original, "Tu veux essayer ?", "calm"), previous
        )

    def test_preserve_neutral_weak_short_and_long(self):
        data = tone(180)
        noise = (
            np.random.default_rng(42)
            .integers(-8000, 8000, size=24000, dtype="<i2")
            .tobytes()
        )
        self.assertIs(render_intonation(data, "Bravo !", "neutral"), data)
        self.assertIs(render_intonation(data, "Tu reprends ?", "neutral"), data)
        for raw in (bytes(len(data)), data[:9000], data * 7, noise):
            self.assertIs(render_intonation(raw, "Bravo !", "lively"), raw)
            self.assertIs(render_intonation(raw, "Tu reprends ?", "warm"), raw)

    def test_gap_and_peak(self):
        part = tone(150, 32000)
        raw = part + bytes(24000) + part
        rendered = render_intonation(raw, "Bravo !", "lively")
        self.assertEqual(rendered, render_intonation(raw, "Bravo !", "lively"))
        self.assertEqual(rendered[len(part) : -len(part)], bytes(24000))
        self.assertLess(
            np.abs(np.frombuffer(rendered, dtype="<i2").astype(int)).max(), 32767
        )


class Worker(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = patch.dict(
            os.environ,
            MODEL_WARMUP="0",
            VOICE_KITTEN_FR="pico",
            VOICE_QWEN="0",
            VOICE_DIRECT_DIR="",
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(TestServer(create()))
        self.addAsyncCleanup(self.client.close)
        await self.client.start_server()
        self.source = PredictedAudio(tone(135))
        self.source.alignment = ((0, 24000, "a"),)
        self.payload = {
            "input": "Bravo !",
            "voice": "ff_amelie",
            "speed": 1,
            "response_format": "pcm",
            "stream": True,
        }
        self.headers = {"X-Ollobu-Alignment": "kitten-v1", "X-Ollobu-Contour": "lively"}

    async def speak(self):
        with patch.object(Models, "speak", return_value=self.source):
            res = await self.client.post(
                "/v1/audio/speech", json=self.payload, headers=self.headers
            )
            await res.read()
            return res

    async def test_preserves_markers_and_dry_source(self):
        for text, voice in [("Bravo !", "ff_amelie"), ("Tu reprends ?", "fm_theo")]:
            with self.subTest(text=text):
                self.payload.update(input=text, voice=voice)
                await self.check_alignment(text)

    async def check_alignment(self, text):
        with patch.object(Models, "speak", return_value=self.source):
            async with self.client.post(
                "/v1/audio/speech", json=self.payload, headers=self.headers
            ) as res:
                self.assertEqual(res.content_type, MIME)
                self.assertEqual(res.headers["X-Ollobu-Contour"], "pitch-v1")
                reader = PredictiveStream(res.content, contour=True)
                output = bytearray()
                while chunk := await reader.read(16384):
                    output.extend(chunk)
                self.assertEqual(
                    reader.take(0, len(output) // 2),
                    [{"startMs": 0, "endMs": 1000, "phoneme": "a", "predicted": True}],
                )
                expected = render_intonation(
                    self.source, text, "lively", voice=self.payload["voice"]
                )
                self.assertEqual(output, expected)
                self.assertNotEqual(output, self.source)
                self.assertEqual(self.source, tone(135))

    async def test_neutral_and_legacy_bypass(self):
        with patch("engine.prosody.render_intonation") as dsp:
            self.headers["X-Ollobu-Contour"] = "neutral"
            res = await self.speak()
            self.assertEqual(res.status, 200)
            self.assertTrue((await res.read()).endswith(self.source))
            self.headers = {"X-Ollobu-Contour": "lively"}
            res = await self.speak()
            self.assertEqual(res.content_type, "audio/pcm")
            self.assertNotIn("X-Ollobu-Contour", res.headers)
            self.assertEqual(await res.read(), self.source)
            dsp.assert_not_called()

    async def test_duration_mismatch_never_streams_wrong_markers(self):
        with patch("engine.prosody.render_intonation", return_value=bytes(24000)):
            res = await self.speak()
            self.assertEqual(res.status, 400)
            self.assertNotEqual(res.content_type, MIME)
