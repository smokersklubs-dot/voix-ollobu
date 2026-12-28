"""Contract tests for the optional multilingual packs, without model downloads."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from engine import world
from engine.session import settings
from engine.tts import voices


class World(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("VOICE_")}
        env["VOICE_KOKORO_URL"] = "http://127.0.0.1:8766"
        self.enterContext(patch.dict(os.environ, env, clear=True))

    def test_packs_off_and_stale_preferences(self):
        self.assertEqual(world.languages(), set())
        self.assertFalse(any(row["id"] in world.PROFILES for row in voices()))
        with self.assertRaises(ValueError):
            settings({"lang": "ar"}, {})
        with self.assertRaises(ValueError):
            settings({"lang": "fr", "voice": "ff_seve"}, {})
        self.assertNotEqual(
            settings({}, {"lang": "fr", "voice": "ff_seve"})["voice"], "ff_seve"
        )

    def test_distinct_profiles_not_speakers(self):
        self.assertEqual(len(world.LANGS), 32)
        self.assertEqual(len(world.KIT), 83)
        self.assertEqual(
            len({(v["lang"], v["sources"][0]) for v in world.KIT.values()}), 83
        )
        self.assertEqual(len(world.TONIC), 310)
        self.assertEqual(
            {v["sources"][0] for v in world.TONIC.values()}, set(world.STYLES)
        )
        self.assertEqual(
            {v["lang"] for v in world.TONIC.values()}, set(world.LANGS) - {"zh"}
        )
        self.assertEqual(len(world.PROFILES), 395)
        for key, row in world.PROFILES.items():
            self.assertEqual(key, row["id"])
            self.assertIn(row["lang"], world.LANGS)
            self.assertEqual(
                row["license"], "OpenRAIL-M" if key in world.TONIC else "Apache-2.0"
            )
        for spec in world.MIXES.values():
            self.assertEqual(sum(spec["weights"]), 100)
            self.assertEqual(len(spec["sources"]), len(spec["weights"]))

    def test_language_gate_and_mismatch(self):
        os.environ.update(
            VOICE_WORLD="fr, ar,de, xx, en,ge",
            VOICE_WORLD_KITTEN="1",
            VOICE_CREATIONS="1",
        )
        self.assertEqual(world.languages(), {"fr", "ar", "de", "en"})
        self.assertFalse(world.active("sf_st_ar_f1"))
        self.assertTrue(world.active("ff_seve"))
        self.assertTrue(world.active("kf_kit_de_lena"))
        self.assertFalse(world.active("kf_kit_ru_iris"))
        with self.assertRaises(ValueError):
            settings({"lang": "de", "voice": "ff_seve"}, {})
        corrected = settings({"lang": "de-DE"}, {"voice": "ff_seve"})
        self.assertEqual(corrected["lang"], "de")
        self.assertEqual(corrected["voice"], "kf_kit_de_lena")

    def test_allowlist_and_missing_files(self):
        os.environ.update(
            VOICE_WORLD="all",
            VOICE_WORLD_KITTEN="1",
            VOICE_SUPERTONIC="1",
            VOICE_CREATIONS="1",
            VOICE_KOKORO_IDS="fm_silex,sf_st_ar_f1",
        )
        rows = voices()
        self.assertEqual(len(rows), len({x["id"] for x in rows}))
        self.assertEqual(
            {x["id"] for x in rows if x["available"] and x["id"] in world.PROFILES},
            {"fm_silex", "sf_st_ar_f1"},
        )
        self.assertEqual(
            {x["lang"] for x in rows if x["provider"] == "espeak"}, set(world.LANGS)
        )
        self.assertFalse(
            any(
                row["available"]
                for row in rows
                if row["provider"] == "espeak" and row["lang"] == "ja"
            )
        )
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(RuntimeError):
                world.preflight(Path(folder))
            self.assertEqual(world.installed(Path(folder)), [])
        os.environ["VOICE_LOCAL"] = "0"
        self.assertFalse(
            any(x["available"] and x["id"] in world.PROFILES for x in voices())
        )

    def test_calls_require_host_or_llm(self):
        os.environ["VOICE_WORLD"] = "de"
        s = SimpleNamespace(providers=SimpleNamespace(llm="rules"), workspace=None)
        self.assertTrue(world.can_call("fr", s, None))
        self.assertFalse(world.can_call("de", s, None))
        self.assertTrue(world.can_call("de", s, object()))
        s.providers.llm = "local"
        self.assertTrue(world.can_call("de", s, None))
        self.assertFalse(world.can_call("ru", s, None))
        s.workspace = object()
        self.assertFalse(world.can_call("de", s, None))

    def test_filter_rate_and_rejection(self):
        def measured(hz):
            signal = np.sin(2 * np.pi * hz * np.arange(44100) / 44100).astype(
                np.float32
            )
            converted = world.downsample(signal)
            self.assertEqual(len(converted), 24000)
            self.assertTrue(np.all(np.isfinite(converted)))
            return np.sqrt(np.mean(converted[50:-50] ** 2))

        self.assertAlmostEqual(measured(1000), 2**-0.5, places=3)
        self.assertLess(measured(15000), 0.001)
        self.assertEqual(len(world.downsample(np.ones(148))), 81)
