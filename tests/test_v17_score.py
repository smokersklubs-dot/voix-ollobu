"""Vérification du budget de dialogue sans démarrer le service des modèles."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.score_v17 import compare

ROOT = Path(__file__).parents[1]
BASE = ROOT / "docs/v15/cpu-temoin.json"


class LatencyReport(unittest.TestCase):
    def setUp(self):
        self.ref = json.loads(BASE.read_text(encoding="utf-8"))
        self.new = deepcopy(self.ref)
        self.new["optimizations"]["VOICE_V17_TEST"] = "1"

    def fast(self):
        for row in self.new["runs"]:
            row.update(
                source="llm",
                sttMs=300,
                replyMs=570,
                onsetMs=799,
                lastActiveMs=920,
                drainedMs=1050,
            )

    def test_published_cpu_reference_and_phase_percentiles(self):
        report = compare(self.ref, self.new)
        self.assertFalse(report["physical"] or report["semanticsVerified"])
        self.assertFalse(report["require800Met"])
        totals = report["candidate"]["all"]
        self.assertEqual((totals["p50Ms"], totals["p90Ms"]), (1025, 1840))
        self.assertEqual((totals["below800"], totals["clarifications"]), (4, 2))
        llm = report["candidate"]["llm"]
        self.assertEqual((llm["confirmed"], llm["below800"]), (12, 2))
        self.assertEqual((llm["p50Ms"], llm["p90Ms"]), (1165, 1840))
        self.assertEqual(
            (llm["missedWhileGenerating"], llm["missedWhileRendering"]), (7, 3)
        )
        self.assertEqual(llm["phases"]["lastInputToFinal"]["p50Ms"], 498)
        self.assertEqual(llm["phases"]["finalToFirstClause"]["p90Ms"], 850)
        self.assertEqual(llm["phases"]["firstClauseToOutput"]["p50Ms"], 243)

    def test_fast_clarification_failed_or_skipped_never_count_as_fast(self):
        self.fast()
        self.assertTrue(compare(self.ref, self.new)["require800Met"])
        rows = self.new["runs"]
        rows[0]["source"] = "clarification"
        self.assertFalse(compare(self.ref, self.new)["require800Met"])
        rows[-2].update(failed=True, onsetMs=100)
        rows[-1].update(failed=True, notAttempted=True)
        summary = compare(self.ref, self.new)["candidate"]["all"]
        self.assertEqual((summary["attempts"], summary["confirmed"]), (16, 14))
        self.assertEqual((summary["failed"], summary["clarifications"]), (2, 1))
        self.assertEqual(summary["below800"], 13)
        for row in rows:
            row["failed"] = True
        report = compare(self.ref, self.new)
        self.assertIsNone(report["candidate"]["all"]["p50Ms"])
        self.assertIsNone(report["candidate"]["llm"]["p90Ms"])
        self.assertEqual(report["sameTextLlmOnsetDelta"]["pairs"], 0)
        self.assertFalse(report["require800Met"])

    def test_strict_budget_and_signed_intervals(self):
        self.fast()
        for row in self.new["runs"]:
            row.update(sttMs=-50, replyMs=-10)
        report = compare(self.ref, self.new)
        phases = report["candidate"]["llm"]["phases"]
        self.assertEqual(phases["lastInputToFinal"]["p50Ms"], -50)
        self.assertEqual(phases["finalToFirstClause"]["p50Ms"], 40)
        self.assertTrue(report["require800Met"])
        self.new["runs"][0].update(sttMs=800, replyMs=800, onsetMs=800)
        self.new["runs"][1].update(replyMs=800, onsetMs=800)
        self.new["runs"][2].update(onsetMs=800)
        report = compare(self.ref, self.new)
        self.assertFalse(report["require800Met"])
        totals = report["candidate"]["all"]
        self.assertEqual(totals["below800"], 13)
        for k in ("missedBeforeFinal", "missedWhileGenerating", "missedWhileRendering"):
            self.assertEqual(totals[k], 1)

    def test_paired_deltas_exclude_changed_text_sources_and_lost_turns(self):
        rows = self.new["runs"]
        rows[0]["recognized"] = "différent"
        rows[1]["source"] = "llm"
        rows[2]["answer"] = "autre réponse"
        rows[3].update(failed=True, answer="partiel")
        for row in rows:
            row["onsetMs"] -= 10
        report = compare(self.ref, self.new)
        self.assertEqual(report["changedTextOrSourceOnCompletePairs"], [1, 2, 3])
        self.assertEqual(
            report["changedByField"], {"recognized": [1], "source": [2], "answer": [3]}
        )
        self.assertEqual(report["sameTextLlmOnsetDelta"]["pairs"], 9)
        self.assertEqual(report["sameTextLlmOnsetDelta"]["p50Ms"], -10)

    def test_invalid_inputs_and_unsupported_configuration_changes(self):
        for key, bad in [
            ("voice", "autre"),
            ("sha256", "b" * 64),
            ("question", "différente"),
            ("turn", True),
            ("sttMs", 610),
            ("replyMs", None),
            ("onsetMs", -1),
            ("lastActiveMs", True),
            ("drainedMs", 780),
            ("renderConfirmed", False),
            ("answer", " "),
            ("source", "cache"),
            ("notAttempted", True),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                broken = deepcopy(self.new)
                broken["runs"][0][key] = bad
                compare(self.ref, broken)
        for key, bad in [
            ("quickFacts", True),
            ("localTools", False),
            ("model", "autre"),
            ("threads", {"MODEL_THREADS": "1"}),
            ("browser", "différent"),
            ("optimizations", {"VOICE_QWEN_COMPACT": "1"}),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(self.ref, {**self.new, key: bad})
        with self.assertRaises(ValueError):
            compare(self.new, self.new)
        self.ref["runs"].pop()
        self.new["runs"].pop()
        with self.assertRaises(ValueError):
            compare(self.ref, self.new)

    def test_repeat_requires_two_distinct_replays_of_same_clips_and_profile(self):
        ref2, new2 = deepcopy(self.ref), deepcopy(self.new)
        with self.assertRaises(ValueError):
            compare(self.ref, self.new, repeat=(ref2, new2))
        ref2["runs"][0]["onsetMs"] += 1
        new2["runs"][0]["onsetMs"] += 1
        pooled = compare(self.ref, self.new, repeat=(ref2, new2))
        self.assertEqual(pooled["passes"], 2)
        self.assertEqual(pooled["candidate"]["llm"]["attempts"], 24)
        self.assertEqual(pooled["candidate"]["all"]["attempts"], 32)
        new2["optimizations"]["VOICE_V17_TEST"] = "0"
        with self.assertRaises(ValueError):
            compare(self.ref, self.new, repeat=(ref2, new2))
        new2["optimizations"]["VOICE_V17_TEST"] = "1"
        for doc in (ref2, new2):
            doc["runs"][0]["sha256"] = "a" * 64
        with self.assertRaises(ValueError):
            compare(self.ref, self.new, repeat=(ref2, new2))

    def test_transfer_and_cli_exit_status(self):
        archive = ROOT / "docs/v8/transfert.json"
        command = [sys.executable, "-m", "scripts.score_v17", archive, archive]
        for flags, code in [
            ([], 1),
            (["--transfer"], 0),
            (["--transfer", "--require-800"], 2),
        ]:
            with self.subTest(flags=flags):
                run = subprocess.run(command + flags, cwd=ROOT, capture_output=True)
                self.assertEqual(run.returncode, code, run.stderr)
                data = json.loads(run.stdout)
                self.assertFalse(data["require800Met"])
                if code != 1:
                    self.assertEqual(data["candidate"]["all"]["attempts"], 9)

    def test_published_reports_are_reproducible_without_running_models(self):
        def read(name):
            path = ROOT / "docs" / "v17" / f"{name}.json"
            return json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(
            compare(
                read("temoin"), read("candidat"),
                repeat=(read("retour"), read("confirmation"))
            ),
            read("bilan"),
        )
        self.assertEqual(
            compare(read("controle"), read("transfert"), transfer=True),
            read("bilan-transfert"),
        )

    def test_substituting_a_fast_tool_for_a_slow_llm_does_not_pass(self):
        self.fast()
        self.assertTrue(compare(self.ref, self.new)["require800Met"])
        self.new["runs"][0]["source"] = "cldr"
        self.assertFalse(compare(self.ref, self.new)["require800Met"])

    def test_lost_reference_or_no_llm_cannot_validate_free_dialogue(self):
        self.fast()
        self.ref["runs"][0]["failed"] = True
        self.assertFalse(compare(self.ref, self.new)["require800Met"])
        self.ref["runs"][0].pop("failed")
        for row in self.new["runs"]:
            row["source"] = "arithmetic"
        self.assertFalse(compare(self.ref, self.new)["require800Met"])
