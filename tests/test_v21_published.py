"""Recompute the evidence in CI, independently of access to the models."""

import unittest
from unittest.mock import patch

from scripts import atelier, atelier_replays, score_v21
from scripts.emotions_v21 import LINES, VOICES
from scripts.field_v21 import DIALOGUE, SINGLE

ROOT = score_v21.DEFAULT.parent


class Published(unittest.TestCase):
    def test_comparison(self):
        for folder in ("initial", "intermediaire", "prechauffage", "reprises", "mesures"):
            with self.subTest(folder=folder):
                root = ROOT / folder
                report = score_v21.campaign(root)
                self.assertEqual(report, score_v21.read(root / "bilan.json"))
                self.assertEqual(report["profiles"]["candidat"]["flags"], {"VOICE_V21_CALL": "1"})
                for side, totals in score_v21.budget(root).items():
                    profile = report["profiles"][side]["all"]
                    self.assertEqual(sum(totals.values()), profile["attempts"])
                    self.assertEqual(totals["usefulBelow800"], profile["usefulBelow800"])
                    self.assertEqual(totals["failed"], profile["failed"])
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

    def test_followup_campaigns(self):
        for name in ("terrain-reprises", "terrain-dialogue", "terrain-final"):
            field = score_v21.read(ROOT / (name + ".json"))
            self.assertEqual(tuple(r["question"] for r in field["runs"]), SINGLE + DIALOGUE)
            prior = score_v21.read(ROOT / "terrain-initial.json")
            self.assertEqual([r["sha256"] for r in field["runs"]], [r["sha256"] for r in prior["runs"]])
            self.assertEqual(field["runs"][4]["source"], "clarification")
            self.assertIn("pas accès au suivi", field["runs"][4]["answer"])
        mobile = score_v21.read(ROOT / "mobile-reprises.json")
        self.assertIs(mobile["physical"], False)
        self.assertEqual(len(mobile["runs"]), 2)
        for row in mobile["runs"]:
            self.assertIs(row["hardwareVerified"], False)
            self.assertTrue(row["cookieRevoked"])
            self.assertTrue(row["reportExcludedFromHardware"])
            self.assertEqual(row["confirmedCalls"], 1)

    def test_windows_cpu_reports(self):
        from statistics import median

        models = score_v21.read(ROOT / "windows-qwen.json")
        self.assertEqual({row["model"] for row in models},
                         {"qwen3:0.6b", "qwen3:1.7b", "qwen3:4b-instruct"})
        for model in models:
            rows = model["rows"]
            self.assertEqual(len(rows), 9)
            self.assertTrue(all(r["complete"] is True for r in rows))
            self.assertEqual(model["exact"], sum(r["score"] == "exact" for r in rows))
            self.assertEqual(model["recognized"], sum(r["score"] != "non reconnu" for r in rows))
            self.assertEqual(model["firstMedianMs"], median(r["firstMs"] for r in rows))
            self.assertEqual(model["totalMedianMs"], median(r["totalMs"] for r in rows))

    def test_deadline_is_strict_and_counts_failed_calls_once(self):
        rows = [({"sttMs": 800, "replyMs": 800, "onsetMs": 981}, "correct"),
                ({"sttMs": 600, "replyMs": 800, "onsetMs": 890}, "correct"),
                ({"sttMs": 500, "replyMs": 700, "onsetMs": 800}, "correct"),
                ({"sttMs": 500, "replyMs": 700, "onsetMs": 799}, "wrong"),
                ({"sttMs": 500, "replyMs": 700, "onsetMs": 799}, "correct"),
                ({}, "failed")]
        groups = {"first": dict.fromkeys(score_v21.SIDES, rows)}
        with patch.object(score_v21, "_reviewed", return_value=(groups, {}, {})):
            self.assertEqual(score_v21.budget()["candidat"],
                             dict(stt=1, reply=1, audio=1, failed=1, notUseful=1, usefulBelow800=1))

    def test_expressive_calls_include_overload_and_normal_replay(self):
        from scripts.emotion_context_v21 import CASES

        busy = score_v21.read(ROOT / "appels-emotions-charge.json")
        normal = score_v21.read(ROOT / "appels-emotions.json")
        self.assertEqual(sum(r.get("failed") is True for r in busy["runs"]), 3)
        for previous, row, (text, expected) in zip(busy["runs"], normal["runs"], CASES, strict=True):
            self.assertEqual(previous["sha256"], row["sha256"])
            self.assertEqual(text, row["question"])
            self.assertEqual(row["source"], "llm")
            self.assertTrue(row["complete"] and row["renderConfirmed"])
            self.assertEqual(set(row["styles"]), {expected})

    def test_audio_failover_reports(self):
        for name in ("agent-audio", "agent-audio-charge"):
            report = score_v21.read(ROOT / (name + ".json"))
            self.assertFalse(report["physical"])
            self.assertEqual([r["mode"] for r in report["turns"]],
                             ["text-only", "audio", "offline", "restored"])
            self.assertTrue(all(r["renderConfirmed"] and r["complete"] for r in report["turns"]))
            first, _, offline, _ = report["turns"]
            for key in ("pcSTT", "pcTTS"):
                self.assertNotIn(key, first)
                self.assertEqual(offline[key], "offline")
