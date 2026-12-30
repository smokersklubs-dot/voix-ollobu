"""Software timing gates for the matched French replay, with synthetic V8 data."""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.score_v8 import compare

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "docs/v7/conversation.json"


class ScoreV8(unittest.TestCase):
    def setUp(self):
        self.ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
        self.new = deepcopy(self.ref)
        self.new["localTools"] = True
        for i, row in enumerate(self.new["runs"]):
            row.update(
                sttMs=200,
                replyMs=300,
                onsetMs=500 + i,
                lastActiveMs=900,
                drainedMs=1050,
                source=("cldr", "arithmetic", "cldr")[i] if i < 3 else "llm",
            )

    def test_exact_counts_and_percentiles_by_source(self):
        report = compare(self.ref, self.new)
        self.assertTrue(report["require800Met"])
        self.assertFalse(report["physical"])
        self.assertFalse(report["semanticsVerified"])
        self.assertEqual(report["reference"]["all"]["below800"], 3)
        score = report["candidate"]
        self.assertEqual(score["answers"], score["all"])
        self.assertEqual(score["all"]["below800"], 16)
        self.assertEqual(score["all"]["p50Ms"], 507.5)
        self.assertEqual(score["all"]["p90Ms"], 514)
        sources = score["bySource"]
        self.assertEqual(sources["llm"]["confirmed"], 13)
        self.assertEqual(sources["cldr"]["below800"], 2)
        self.assertEqual(sources["cldr"]["p50Ms"], 501)
        self.assertEqual(sources["arithmetic"]["p90Ms"], 501)
        self.assertIsNone(sources["clarification"]["p90Ms"])

    def test_quick_clarification_is_not_an_answer(self):
        self.new["runs"][1]["source"] = "clarification"
        result = compare(self.ref, self.new)
        self.assertTrue(result["completed"])
        self.assertFalse(result["require800Met"])
        score = result["candidate"]
        self.assertEqual(score["answers"]["below800"], 15)
        self.assertEqual(score["all"]["below800"], 16)
        self.assertEqual(score["bySource"]["clarification"]["below800"], 1)

    def test_failures_on_either_side_invalidate_even_with_a_first_frame(self):
        for side in [self.ref, self.new]:
            row = side["runs"][-1]
            row["failed"] = True
            row.pop("source", None)
            result = compare(self.ref, self.new)
            self.assertFalse(result["completed"])
            self.assertFalse(result["require800Met"])
            del row["failed"]
        self.assertEqual(result["candidate"]["all"]["attempts"], 16)
        self.assertEqual(result["candidate"]["all"]["confirmed"], 15)
        self.assertEqual(result["candidate"]["answers"]["below800"], 15)

    def test_configuration_provenance_and_proof(self):
        for key, bad in [
            ("browser", "different"),
            ("model", "different"),
            ("input", "different"),
            ("threads", {}),
            ("quickFacts", True),
            ("lowLatency", False),
            ("localTools", False),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(self.ref, {**self.new, key: bad})
        for key, bad in [
            ("sha256", "0" * 64),
            ("voice", "fm_theo"),
            ("question", "changed"),
            ("call", True),
            ("turn", 2),
            ("source", "cache"),
            ("source", None),
            ("onsetMs", 0),
            ("onsetMs", True),
            ("onsetMs", 100.5),
            ("lastActiveMs", 450),
            ("drainedMs", None),
            ("recognized", ""),
            ("answer", " "),
            ("notAttempted", True),
            ("failed", "false"),
        ]:
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                broken = deepcopy(self.new)
                broken["runs"][0][key] = bad
                compare(self.ref, broken)
        self.new["runs"].pop()
        with self.assertRaises(ValueError):
            compare(self.ref, self.new)
        self.ref["runs"].pop()
        with self.assertRaises(ValueError):
            compare(self.ref, self.new)

    def test_cli_json_and_strict_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp) / "candidate.json"

            def run(expected, *args):
                candidate.write_text(json.dumps(self.new), encoding="utf-8")
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "scripts.score_v8",
                        REFERENCE,
                        candidate,
                        *args,
                    ],
                    capture_output=True,
                    cwd=ROOT,
                    check=False,
                )
                self.assertEqual(result.returncode, expected, result.stderr)
                return json.loads(result.stdout)

            row = self.new["runs"][0]
            row["onsetMs"] = 799
            self.assertTrue(run(0, "--require-800")["require800Met"])
            row["onsetMs"] = 800
            self.assertFalse(run(0)["require800Met"])
            data = run(2, "--require-800")
            self.assertEqual(data["candidate"]["all"]["below800"], 15)
            del row["source"]
            self.assertIn("error", run(1, "--require-800"))
