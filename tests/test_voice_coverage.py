import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import catalogue, tts
from scripts.voice_coverage import inventory


class VoiceCoverage(unittest.TestCase):
    def setUp(self):
        for guard in (
            patch.dict(os.environ, {}, clear=True),
            patch.object(tts, "_flite_voices", return_value=set()),
            patch.object(tts, "_HAS_WORKER", False),
            patch.object(tts.shutil, "which", return_value=None),
        ):
            self.enterContext(guard)

    def test_reference_is_reproducible_without_a_single_model(self):
        expected = (
            Path(__file__).resolve().parents[1] / "docs/consolidation/catalogue.json"
        )
        report = inventory()
        self.assertEqual(report, json.loads(expected.read_text(encoding="utf-8")))
        self.assertEqual(report["totalStudioProfiles"], 62)
        self.assertEqual(
            {k: v["count"] for k, v in report["languages"].items()},
            {"fr": 19, "en": 33, "zh": 10},
        )
        self.assertEqual(
            report["categories"],
            {"neuralNative": 52, "neuralMix": 2, "formantVariant": 6, "fliteBase": 2},
        )
        os.environ.update(
            VOICE_EXTRA_LANGS="es,it,pt,hi",
            VOICE_KITTEN_FR="pico",
            VOICE_KOKORO_URL="http://models:9000",
        )
        self.assertEqual(inventory(), report)

    def test_no_aliases_or_private_profiles_in_studio_total(self):
        report = inventory()
        profiles = {
            p["id"]: p
            for lang in report["languages"].values()
            for p in lang["profiles"]
        }
        self.assertEqual(len(profiles), report["totalStudioProfiles"])
        self.assertTrue(profiles.keys().isdisjoint(catalogue.ALIASES.values()))
        self.assertTrue(profiles.keys().isdisjoint(catalogue.EXTRA_VOICES))
        self.assertEqual(
            profiles["fr-nacre"]["relativeWeights"], {"ff_siwis": 72, "am_michael": 28}
        )
        self.assertEqual(
            set(report["outsideStudio"]["optionalProfiles"]), {"es", "it", "pt", "hi"}
        )

    def test_no_endpoint_means_no_neural_voice_even_if_all_packs_selected(self):
        os.environ["VOICE_KITTEN_FR"] = "all"
        report = inventory(configured=True)
        self.assertEqual(report["languagesWithProfiles"], [])
        self.assertEqual(report["totalStudioProfiles"], 0)
        self.assertFalse(any(report["configuredEndpoints"].values()))

    def test_configuration_honours_studio_filters_without_exposing_urls(self):
        os.environ.update(
            VOICE_KITTEN_FR="all",
            VOICE_KOKORO_URL="http://models:9000",
            VOICE_STT_URL="http://whisper:8080",
            VOICE_LLM_URL="http://user:secret@localhost:5000",
            VOICE_KOKORO_LANGS="fr",
            VOICE_KOKORO_IDS="ff_nacre,ff_siwis,af_heart",
        )
        self.assertEqual(inventory(configured=True)["totalStudioProfiles"], 1)
        os.environ["VOICE_FR_NACRE"] = "1"
        report = inventory(configured=True)
        self.assertEqual(report["languagesWithProfiles"], ["fr"])
        self.assertEqual(report["totalStudioProfiles"], 2)
        self.assertTrue(report["configuredEndpoints"]["VOICE_STT_URL"])
        self.assertFalse(report["configuredEndpoints"]["VOICE_LLM_URL"])
        self.assertNotIn("http://", json.dumps(report))
        self.assertNotIn("secret", json.dumps(report))
