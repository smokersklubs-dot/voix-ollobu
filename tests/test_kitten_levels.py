"""Static Kitten levels on the studio path, including real HTTP packetization."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from aiohttp import web
from aiohttp.test_utils import TestServer

from engine.alignment import MIME, prefix
from engine.audio import pcm_info
from engine.kitten import KITTEN_FR, REV
from engine.levels import TRIM_DB, balance, voice_gain
from engine.tts import synthesize
from scripts.calibrate_kitten_levels import FIT, HOLDOUT, fit, span


class Levels(unittest.TestCase):
    def test_pinned_measurements_and_independent_phrases(self):
        path = Path(__file__).resolve().parents[1] / "docs/consolidation/niveaux.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(report["corpus"], {"calibration": FIT, "validation": HOLDOUT})
        self.assertTrue(set(FIT).isdisjoint(HOLDOUT))
        self.assertTrue(set(FIT.values()).isdisjoint(HOLDOUT.values()))
        self.assertEqual(REV, report["packRevisions"])
        rows = report["measurements"]
        self.assertEqual(set(rows), set(KITTEN_FR))
        self.assertEqual(TRIM_DB, report["gainUsedDB"])
        self.assertEqual(fit(rows), (report["targetLUFS"], TRIM_DB))
        for key in HOLDOUT:
            before, after = span(rows, key, "rawLUFS"), span(rows, key, "outputLUFS")
            self.assertEqual(
                report["validationSpanLU"][key],
                {"rawLUFS": before, "outputLUFS": after},
            )
            self.assertLess(after, before)
            for row in rows.values():
                self.assertLess(row[key]["outputTruePeakDBTP"], 0.0)
                row[key]["rawLUFS"] = -12
        self.assertEqual(fit(rows)[1], TRIM_DB)

    def test_pcm_is_monotone_bounded_and_independent_of_framing(self):
        signal = np.arange(-32768, 32768, dtype="<i2")
        pcm = signal.tobytes()
        mid = signal[32768 - 5000 : 32768 + 5001].astype(float)
        for voice, db in TRIM_DB.items():
            with (
                self.subTest(voice=voice),
                patch.dict(os.environ, VOICE_KITTEN_LEVELS="1"),
            ):
                gain = voice_gain(voice)
                self.assertAlmostEqual(gain, 10 ** (db / 20))
                self.assertLessEqual(abs(db), 6)
                audio = balance(pcm, gain)
                self.assertEqual(len(audio), len(pcm))
                x = np.frombuffer(audio, "<i2").astype(int)
                self.assertTrue(np.all(np.diff(x) >= 0))
                self.assertEqual(x[32768], 0)
                self.assertLessEqual(int(np.max(np.abs(x))), 29204)
                self.assertLessEqual(
                    np.max(np.abs(x[32768 - 5000 : 32768 + 5001] - mid * gain)), 0.501
                )
                fragments = b"".join(
                    balance(pcm[i : i + 1730], gain) for i in range(0, len(pcm), 1730)
                )
                self.assertEqual(audio, fragments)

    def test_other_suppliers_and_disabled_gain_are_bit_exact(self):
        pcm = np.array([32767, 0, -32768], dtype="<i2").tobytes()
        for voice in ["ff_siwis", "fr-nacre", "unknown", "ff_amelie-2", "espeak-fr-m"]:
            self.assertIsNone(voice_gain(voice))
        with patch.dict(os.environ, VOICE_KITTEN_LEVELS="0"):
            self.assertIsNone(voice_gain("ff_amelie"))
            self.assertIs(balance(pcm, voice_gain("ff_amelie")), pcm)


class StudioLevels(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.headers = []
        self.pcm = (
            bytes(400)
            + np.rint(22000 * np.sin(np.arange(104000) * 2 * np.pi * 144 / 24000))
            .astype("<i2")
            .tobytes()
            + bytes(1800)
        )
        self.cues = [(200, 1870, "a"), (1870, 7700, "ʃ"), (100000, 104000, "m")]

        async def handler(request):
            self.headers.append(request.headers.get("X-Ollobu-Level"))
            if request.headers.get("X-Ollobu-Alignment") == "kitten-v1":
                return web.Response(
                    body=prefix(self.pcm, self.cues) + self.pcm,
                    content_type=MIME,
                    headers={"X-Ollobu-Contour": "pitch-v1"},
                )
            return web.Response(body=self.pcm, content_type="audio/pcm")

        app = web.Application()
        app.router.add_post("/v1/audio/speech", handler)
        server = TestServer(app)
        self.addAsyncCleanup(server.close)
        await server.start_server()
        self.enterContext(
            patch.dict(
                os.environ,
                VOICE_KITTEN_FR="all",
                VOICE_BREATH="1",
                VOICE_LOCAL="1",
                VOICE_KOKORO_URL=str(server.make_url("/")).rstrip("/"),
                VOICE_KOKORO="1",
                VOICE_KOKORO_LANGS="fr",
                VOICE_KOKORO_IDS="",
            )
        )

    async def render(self, voice, style, levels):
        with patch.dict(os.environ, VOICE_KITTEN_LEVELS=levels):
            packets = [
                x async for x in synthesize("Je peux continuer.", voice, style=style)
            ]
        return [
            (pcm_info(packet, 24000)[0], getattr(packet, "phonemes", []))
            for packet in packets
        ]

    async def test_exactly_one_gain_after_style_with_matching_pauses_and_marks(self):
        for style in ("neutral", "warm", "calm", "lively"):
            with self.subTest(style=style):
                raw = await self.render("ff_amelie", style, "0")
                adjusted = await self.render("ff_amelie", style, "1")
                with patch.dict(os.environ, VOICE_KITTEN_LEVELS="1"):
                    gain = voice_gain("ff_amelie")
                self.assertEqual(self.headers[-2:], ["client-v1", "client-v1"])
                self.assertNotEqual(raw, adjusted)
                self.assertTrue(any(cues for _, cues in raw))
                self.assertEqual(
                    adjusted, [(balance(pcm, gain), cues) for pcm, cues in raw]
                )
                if style == "warm":
                    self.assertGreater(sum(len(pcm) for pcm, _ in raw), len(self.pcm))
                    self.assertTrue(any(raw[-1][0]))

    async def test_kokoro_unchanged(self):
        raw = await self.render("ff_siwis", "neutral", "0")
        adjusted = await self.render("ff_siwis", "neutral", "1")
        self.assertEqual(self.headers, [None, None])
        self.assertEqual(raw, adjusted)
