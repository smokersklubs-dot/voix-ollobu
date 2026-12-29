"""Recompute the evidence in CI, independently of access to the models."""

import unittest
from unittest.mock import patch

from scripts import atelier, atelier_replays, score_v21
from scripts.emotions_v21 import LINES, VOICES
from scripts.field_v21 import DIALOGUE, SINGLE

ROOT = score_v21.DEFAULT.parent


class Published(unittest.TestCase):
    def test_comparison(self):
        for folder in ("initial", "intermediaire", "mesures"):
            with self.subTest(folder=folder):
                root = ROOT / folder
                report = score_v21.campaign(root)
                self.assertEqual(report, score_v21.read(root / "bilan.json"))
                self.assertEqual(report["profiles"]["candidat"]["flags"], {"VOICE_V21_CALL": "1"})
                board = atelier._tuning(root / "bilan.json", v21=True)
                self.assertEqual(board["require95Met"], report["require95Met"])
                self.assertEqual(board["profiles"][1]["all"]["attempts"], len(score_v21.examples(root)))

    def test_replays_check_bilan_before_synthesis(self):
        with patch.object(score_v21, "campaign", return_value={"fake": 1}):
            with self.assertRaises(ValueError):
                atelier_replays.replays(v21=True)

    def test_audio(self):
        data = score_v21.read(ROOT / "emotions.json")
        self.assertIs(data["physical"], False)
        self.assertIs(data["humanReview"], False)
        self.assertEqual(data["sampleRate"], 24000)
        pairs, protected = [], []
        for row in data["results"]:
            if "style" not in row:
                self.assertIs(row["livelyMatchesNeutral"], True)
                protected.append(row["voice"])
                continue
            pairs.append((row["voice"], row["style"]))
            self.assertEqual(row["text"], LINES[row["style"]])
            for take in ("neutral", "previous", "expressive"):
                self.assertLess(row[take]["peakDbfs"], 0)
                self.assertGreater(row[take]["predictedMarkers"], 0)
            for k in ("speechSamples", "predictedMarkers", "alignmentSha256"):
                self.assertEqual(row["previous"][k], row["expressive"][k])
            self.assertNotEqual(row["previous"]["pcmSha256"], row["expressive"]["pcmSha256"])
        self.assertCountEqual(pairs, [(v, s) for v in VOICES for s in LINES])
        self.assertCountEqual(protected, VOICES)

    def test_field_and_mobile_are_separate(self):
        field = score_v21.read(ROOT / "terrain.json")
        self.assertEqual(tuple(r["question"] for r in field["runs"]), SINGLE + DIALOGUE)
        self.assertEqual([r["turn"] for r in field["runs"][-4:]], [1, 2, 3, 4])
        self.assertEqual(field["optimizations"]["VOICE_V21_CALL"], "1")
        prior = score_v21.read(ROOT / "terrain-initial.json")
        self.assertEqual([r["sha256"] for r in field["runs"]], [r["sha256"] for r in prior["runs"]])
        self.assertEqual(field["runs"][4]["source"], "clarification")
        self.assertIn("pas accès au suivi", field["runs"][4]["answer"])
        self.assertEqual(field["runs"][8]["source"], "cldr")
        self.assertIn("grec", field["runs"][8]["answer"])
        self.assertIs(score_v21.read(ROOT / "mobile.json")["physical"], False)
