"""Model-independent protocol regression tests for the rendered Kitten cues."""

import asyncio
import os
import unittest
from unittest.mock import patch

import numpy as np
from aiohttp.test_utils import TestClient, TestServer

from engine.alignment import (
    MIME,
    PredictedAudio,
    PredictiveStream,
    _lag,
    predict,
    prefix,
)
from engine.audio import pcm_info
from engine.inference import Models, create
from engine.tts import _packets


def stream_of(payload):
    reader = asyncio.StreamReader()
    reader.feed_data(payload)
    reader.feed_eof()
    return PredictiveStream(reader, contour=True)


class Predictions(unittest.IsolatedAsyncioTestCase):
    def test_graph_crop_stress_and_combining_nasal(self):
        symbols = {1: "b", 2: "ɔ", 3: "̃", 4: "ˈ", 5: "u"}
        ids = np.asarray([0, 1, 2, 3, 4, 5, 10, 0])
        times = np.asarray([2, 1, 1, 1, 1, 1, 1, 2])
        pcm = bytes(8400)
        self.assertEqual(
            predict(ids, times, symbols, 6000, pcm, 900),
            [(300, 900, "b"), (900, 2100, "ɔ̃"), (2100, 3300, "u")],
        )
        for bad in [None, times[:-1], times.astype(float), times * 0, times * 2]:
            self.assertEqual(predict(ids, bad, symbols, 6000, pcm, 900), [])

    def test_measured_negative_offset_and_quiet_fallback(self):
        samples = np.zeros(12000, dtype="<i2")
        samples[2400:4800] = 3000
        samples[6600:8400] = 2800
        cue = [(3600, 6000, "a"), (7800, 9600, "i")]
        self.assertEqual(_lag(samples.tobytes(), cue), -1200)
        self.assertEqual(_lag(bytes(24000), cue), 0)

    async def test_cue_splits_and_source_clause_boundaries(self):
        a, b = bytes(2 * 1920), bytes(2 * 7200)
        stream = stream_of(
            prefix(a, [(960, 1920, "p")]) + a + prefix(b, [(0, 4800, "a")]) + b
        )
        frames = [x async for x in _packets(stream, 24000)]
        self.assertEqual(b"".join(pcm_info(f)[0] for f in frames), a + b)
        self.assertEqual(
            [
                [(m["startMs"], m["endMs"], m["phoneme"]) for m in f.phonemes]
                for f in frames
            ],
            [[(40, 50, "p")], [(0, 30, "p"), (30, 200, "a")], [(0, 30, "a")]],
        )
        self.assertTrue(all(m["predicted"] for f in frames for m in f.phonemes))

    async def test_malformed_stream_never_yields_late_markers(self):
        pcm = bytes(4800)
        blob = prefix(pcm, [(0, 300, "m")])
        for bad in (
            blob[:-1],
            b"bad!" + blob[4:] + pcm,
            blob + pcm[:-2],
            prefix(pcm, [(0, 2401, "m")]) + pcm,
            prefix(pcm, [(0, 400, "p"), (380, 650, "u")]) + pcm,
            prefix(pcm, [(0, 600, "<html>")]) + pcm,
        ):
            with self.assertRaises((ValueError, asyncio.IncompleteReadError)):
                await stream_of(bad).read(16384)

    async def test_stream_requires_explicit_opt_in_and_preserves_wire_pcm(self):
        source = PredictedAudio(bytes(7300))
        source.alignment = ((1200, 2400, "b"),)
        with (
            patch.dict(
                os.environ, MODEL_WARMUP="0", VOICE_QWEN="0", VOICE_KITTEN_FR="pico"
            ),
            patch.object(Models, "speak", return_value=source),
        ):
            async with TestClient(TestServer(create())) as client:
                body = {
                    "voice": "ff_amelie",
                    "input": "Bravo.",
                    "stream": True,
                    "response_format": "pcm",
                }
                async with client.post("/v1/audio/speech", json=body) as r:
                    self.assertEqual(r.content_type, "audio/pcm")
                    self.assertEqual(await r.read(), source)
                headers = {
                    "X-Ollobu-Alignment": "kitten-v1",
                    "X-Ollobu-Contour": "neutral",
                }
                async with client.post(
                    "/v1/audio/speech", json=body, headers=headers
                ) as r:
                    self.assertEqual(r.content_type, MIME)
                    self.assertEqual(r.headers.get("X-Ollobu-Contour"), "pitch-v1")
                    self.assertEqual(
                        await r.read(), prefix(source, source.alignment) + source
                    )
