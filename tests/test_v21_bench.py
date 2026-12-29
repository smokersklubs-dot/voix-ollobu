"""Banc sans inférence. Les processus enfants rejouent les archives en mémoire."""

import io
import json
import os
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import bench_v21 as bench
from scripts.score_v21 import DOCS, campaign, read


class Launcher(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())) / "banc"
        self.calls = []
        self.failure = None
        self.enterContext(patch("sys.stdout", io.StringIO()))
        self.errors = self.enterContext(patch("sys.stderr", io.StringIO()))
        self.launch = self.enterContext(patch.object(bench.subprocess, "run", self.fake))

    def fake(self, cmd, *, cwd, env, check):
        self.assertEqual(cwd, bench.bench_v20.ROOT)
        self.assertEqual(cmd[1:4], ["-m", "tests.browser_free", str(self.base / "stimuli")])
        transfer = "--transfer" in cmd
        if "--generate" in cmd:
            self.assertTrue(check)
            self.assertEqual(env, bench.environment("cpu", "temoin"))
            self.calls.append("generate-extra" if transfer else "generate")
            return CompletedProcess(cmd, 0)
        self.assertFalse(check)
        path = Path(env["DIALOGUE_REPORT"])
        name = path.stem
        self.calls.append(name)
        self.assertEqual(path.parent, self.base / "mesures")
        self.assertEqual(transfer, name.endswith("-extra"))
        self.assertEqual(env["VOICE_DEVICE"], "cuda-llm")
        self.assertEqual(env["VOICE_V21_CALL"], "1" if name.startswith("candidat") else "0")
        doc = read(DOCS / "v19" / (name.replace("candidat", "temoin") + ".json"))
        doc["optimizations"]["VOICE_V21_CALL"] = env["VOICE_V21_CALL"]
        if self.failure == name:
            doc["runs"][0].update(failed=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
        return CompletedProcess(cmd, int(self.failure == name))

    @patch.dict(os.environ, {"VOICE_LLM_URL": "http://example.invalid", "VOICE_V21_CALL": "1",
                             "VOICE_V20_DIRECT": "1", "DIALOGUE_REPORT": "other"})
    def test_only_one_experimental_flag(self):
        before = bench.environment("auto-llm", "temoin")
        after = bench.environment("auto-llm", "candidat")
        self.assertEqual(before["VOICE_V21_CALL"], "0")
        self.assertEqual(before["VOICE_V20_DIRECT"], "0")
        self.assertEqual(before["VOICE_QWEN_PROFILE"], "qwen3:1.7b")
        self.assertEqual(after, dict(before, VOICE_V21_CALL="1"))
        self.assertNotIn("VOICE_LLM_URL", after)
        self.assertNotIn("DIALOGUE_REPORT", after)
        with self.assertRaises(ValueError):
            bench.environment("auto-llm", "inconnu")

    def test_reject_overwrite_and_invalid_mode_before_generating(self):
        with self.assertRaises(FileExistsError):
            bench.run(self.base.parent, "cpu")
        with self.assertRaises(ValueError):
            bench.run(bench.bench_v20.ROOT / "lab", "cpu")
        with self.assertRaises(ValueError):
            bench.run(self.base, "invalid")
        self.assertEqual(self.calls, [])
        self.assertFalse(self.base.exists())

    def test_tuned_threads_are_explicit_and_match_both_profiles(self):
        counts = bench.thread_profile("3,3,2")
        before = bench.environment("cpu", "temoin", threads=counts)
        after = bench.environment("cpu", "candidat", threads=counts)
        self.assertEqual(after, dict(before, VOICE_V21_CALL="1"))
        self.assertEqual(
            [before[k] for k in ("WHISPER_THREADS", "VOICE_LLM_THREADS",
                                "MODEL_THREADS", "OMP_NUM_THREADS")],
            ["3", "3", "2", "2"],
        )
        self.assertEqual(bench.environment("cpu", "temoin")["WHISPER_THREADS"], "6")

    def test_bad_thread_budgets_are_rejected_before_launch(self):
        import argparse

        for value in ("0,3,2", "3,3", "3,3,65", "x,3,2", "3,3,2,2"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                bench.thread_profile(value)
        for value in ((0, 3, 2), (3, 3), ("3", 3, 2), (True, 3, 2)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bench.run(self.base, "cpu", threads=value)
        self.assertFalse(self.base.exists())
        self.assertEqual(self.calls, [])

    def test_paired_25(self):
        self.assertEqual(bench.run(self.base, "cuda-llm"), 0)
        self.assertEqual(self.calls, ["generate", "generate-extra", "temoin",
                                      "temoin-extra", "candidat-extra", "candidat"])
        report = campaign(self.base / "mesures")
        self.assertEqual(report["profiles"]["candidat"]["all"]["attempts"], 25)

    def test_failure_retained_without_truncating_the_repeat(self):
        self.failure = "candidat-extra"
        self.assertEqual(bench.run(self.base, "cuda-llm", bis=True), 2)
        self.assertIn(self.failure, self.errors.getvalue())
        self.assertEqual(self.calls[-2:], ["candidat-bis", "temoin-bis"])
        report = campaign(self.base / "mesures")
        self.assertEqual(report["profiles"]["candidat"]["all"]["attempts"], 41)
        self.assertEqual(report["profiles"]["candidat"]["all"]["failed"], 1)
        self.assertFalse(report["require95Met"])

    def test_no_report_no_review(self):
        with patch.object(bench.subprocess, "run", return_value=CompletedProcess([], 0)), \
                self.assertRaisesRegex(RuntimeError, "sans rapport"):
            bench.run(self.base, "cpu")
        self.assertFalse((self.base / "mesures/avis.json").exists())
