"""Recalcul des 82 rendus et vérifications des garde-fous de publication."""

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.score_v19 import campaign, read, review_form, summarize

ROOT = Path(__file__).parents[1] / "docs" / "v19"


class Comparison(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        for path in ROOT.glob("*.json"):
            shutil.copyfile(path, self.data / path.name)

    def test_published_results_and_reviews(self):
        result = campaign(self.data)
        self.assertEqual(read(self.data / "bilan.json"), result)
        self.assertEqual(result["candidate"]["all"]["attempts"], 41)
        self.assertFalse(result["physical"])
        self.assertFalse(result["semanticsVerified"])
        forms = review_form(self.data)
        self.assertTrue(all(entry["verdict"] == "pending"
                            for section in forms.values() for entry in section.values()))
        self.assertTrue(all(forms.values()))

    def test_changed_input_or_route_is_rejected(self):
        path = self.data / "essai-bis.json"
        original = path.read_text()
        for group, key, wrong in (
            ("backend", "profile", "qwen3:4b-instruct"),
            ("threads", "WHISPER_THREADS", "1"),
            ("optimizations", "VOICE_V19_TURN", "0"),
            ("optimizations", "VOICE_QUICK_FACTS", "1"),
            ("runs", "sha256", "0" * 64),
            ("runs", "llmBackend", "cuda"),
            ("runs", "renderConfirmed", False),
            ("runs", "pauseMs", -1),
        ):
            doc = json.loads(original)
            row = doc[group][0] if group == "runs" else doc[group]
            row[key] = wrong
            path.write_text(json.dumps(doc))
            with self.subTest(key=key), self.assertRaises(ValueError):
                campaign(self.data)

    def test_repeated_inputs_and_reviews_required(self):
        path = self.data / "avis.json"
        data = read(path)
        key = next(iter(data["-principal"]))
        data["-principal"][key]["verdict"] = "pending"
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            campaign(self.data)
        path.write_text('{"-bis": {}, "-bis": {}}')
        with self.assertRaises(ValueError):
            read(path)

    def test_stages_use_differences_and_exclude_missing_playback(self):
        examples = [
            (dict(source="llm", sttMs=230, replyMs=310, onsetMs=800), "correct"),
            (dict(source="llm", sttMs=360, replyMs=650, onsetMs=799), "correct"),
            (dict(source="llm", failed=True), "failed"),
            (dict(source="arithmetic", sttMs=10, replyMs=30, onsetMs=50), "correct"),
        ]
        result = summarize(examples, dict(profile="qwen3:1.7b", backend="cpu", fallback=None))
        self.assertEqual(result["llm"]["attempts"], 3)
        self.assertEqual(result["llm"]["usefulBelow800"], 1)
        self.assertEqual(result["all"]["usefulBelow800"], 2)
        self.assertFalse(result["all"]["targetMet"])
        self.assertEqual(result["stages"], {"sttMs": 295, "replyMs": 185, "audioMs": 319.5})
