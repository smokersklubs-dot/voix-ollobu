"""Signal checks. No assumption about a listener's subjective preference."""

import asyncio
import unittest
from contextlib import aclosing, asynccontextmanager
from unittest.mock import patch

import numpy as np

from engine import tts
from engine.audio import pcm_info
from engine.prosody import ConversationDelivery, contour_for, french_phrases


def sine(hz=24000, amp=15000):
    return (
        np.rint(amp * np.sin(np.arange(hz * 3) * (2 * np.pi * 220 / hz)))
        .astype("<i2")
        .tobytes()
    )


class ContourTests(unittest.TestCase):
    def test_fragment_invariance_and_preserved_attack(self):
        for quiet in (0, 7100):
            raw = bytes(quiet) + sine()

            def create():
                return contour_for("Bravo !", "lively", 24000, 1)

            whole = create().apply(raw)
            c = create()
            self.assertEqual(
                whole,
                b"".join(c.apply(raw[i : i + 466]) for i in range(0, len(raw), 466)),
            )
            self.assertEqual(whole[:2400], raw[:2400])
            self.assertLess(len(whole), len(raw))
            self.assertEqual(whole[:quiet], bytes(quiet))

    def test_limits_and_measured_accent_on_tone(self):
        data = sine(amp=32767)
        happy = contour_for("Bravo !", "lively", 24000, 1).apply(data)
        soft = contour_for("Prends ton temps.", "warm", 24000, 1).apply(data)

        def rising_edges(pcm):
            x = np.frombuffer(pcm, dtype="<i2")[2400:8400].astype(int)
            self.assertLess(np.abs(x).max(), 32767)
            return np.count_nonzero((x[:-1] < 0) & (x[1:] >= 0))

        self.assertGreater(rising_edges(happy), 55)
        self.assertLess(rising_edges(soft), 55)
        for text, rate in (("Bravo !", 1.4), ("Je comprends.", 0.7)):
            pcm = contour_for(text, "warm", 24000, rate).apply(data)
            self.assertEqual(len(pcm), len(data))
        self.assertIsNone(contour_for("Attention !", "neutral", 24000, 1))

    def test_written_hesitation_and_bounded_splits(self):
        for text in (
            "Bonjour",
            "3.14",
            "v2...v3",
            "12... 15",
            "... bonjour",
            "oui.... non",
        ):
            self.assertEqual(french_phrases(text), [text])
        self.assertEqual(
            french_phrases("Je vois… On y va... ensemble."),
            ["Je vois,", "On y va... ensemble."],
        )

    def test_air_explicit_long_quiet_and_deterministic(self):
        def tail(enabled):
            d = ConversationDelivery(
                "Je comprends.", "warm", 24000, breathe=enabled, tapered_air=True
            )
            d.apply(sine() * 2)
            return d.tail()

        self.assertFalse(any(tail(False)))
        self.assertTrue(any(tail(True)))
        self.assertEqual(tail(True), tail(True))
        self.assertLessEqual(
            np.max(np.abs(np.frombuffer(tail(True), dtype="<i2"))), 135
        )


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def test_odd_fragments_and_pcm_ceiling(self):
        class Stream:
            def __init__(self, chunks):
                self.chunks = iter(chunks)

            async def read(self, n):
                return next(self.chunks, b"")

        raw = sine()[:36000]

        async def run(step, blob=raw, **opts):
            stream = Stream([blob[i : i + step] for i in range(0, len(blob), step)])
            c = contour_for("Je comprends.", "warm", 24000, 1)
            return [
                pcm_info(w)[0]
                async for w in tts._packets(stream, 24000, contour=c, **opts)
            ]

        normal = await run(16384)
        self.assertEqual(normal, await run(971))
        self.assertEqual(len(normal[0]), 2400)
        with self.assertRaises(RuntimeError):
            await run(5000, raw[:-1])
        with self.assertRaises(RuntimeError):
            await run(5000, limit=len(raw))
        with self.assertRaises(RuntimeError):
            await run(5, b"RIFF" + raw[:120])

    async def test_hesitation_and_cancel_before_second_request(self):
        inputs = []

        @asynccontextmanager
        async def local(text, voice, rate, *, style=None):
            inputs.append(text)
            stream = asyncio.StreamReader()
            stream.feed_data(sine()[:24000])
            stream.feed_eof()
            yield stream, 24000

        voice = {
            "id": "ff_amelie",
            "available": True,
            "provider": "kitten",
            "lang": "fr",
        }

        def speak():
            return tts.synthesize(
                "Je comprends… On continue ?", voice["id"], style="calm"
            )

        with (
            patch.object(tts, "voices", return_value=[voice]),
            patch.object(tts, "_kokoro", local),
        ):
            async with aclosing(speak()) as gen:
                await anext(gen)
            self.assertEqual(inputs, ["Je comprends,"])
            inputs.clear()
            data = b"".join([pcm_info(w)[0] async for w in speak()])
            self.assertEqual(inputs, ["Je comprends,", "On continue?"])
            self.assertIn(bytes(48 * 329), data)
