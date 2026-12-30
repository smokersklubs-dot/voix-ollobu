"""Campaign launcher and integrity of the committed six-series comparison."""

import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from scripts import bench_v20 as bench
from scripts.score_v20 import campaign


class Campaign(unittest.TestCase):
    def test_published_comparison_matches_settings_and_recalculates(self):
        lab = bench.ROOT / "docs" / "v20"
        report = campaign(lab)
        self.assertEqual(report, json.loads((lab / "bilan.json").read_text(encoding="utf-8")))
        self.assertEqual(set(report["profiles"]), set(bench.PROFILES))
        for name, result in report["profiles"].items():
            env = bench.environment("auto-llm", name)
            self.assertEqual(result["flags"], {key: env[key] for key in bench.FLAGS})

    @patch.dict(os.environ, {"VOICE_LLM_URL": "http://example.invalid", "VOICE_V19_TURN": "1",
                             "VOICE_KEYS_JSON": "unrelated", "DIALOGUE_REPORT": "other"})
    def test_clean_worker_environment(self):
        env = bench.environment("cuda-llm", "direct")
        for key in ("VOICE_LLM_URL", "VOICE_KEYS_JSON", "DIALOGUE_REPORT"):
            self.assertNotIn(key, env)
        self.assertEqual(env["VOICE_DEVICE"], "cuda-llm")
        self.assertEqual(env["VOICE_V19_TURN"], "0")
        self.assertEqual(env["VOICE_V20_DIRECT"], "1")

    def test_refuse_overwrite_and_in_tree(self):
        with patch("scripts.bench_v20.subprocess.run") as launch:
            with self.assertRaises(ValueError):
                bench.run(bench.ROOT / "lab", "cpu")
            with TemporaryDirectory() as work, self.assertRaises(FileExistsError):
                bench.run(Path(work), "cpu")
            launch.assert_not_called()

    def test_failure_retained_but_other_profiles_still_run(self):
        captured = []
        def fake(cmd, *, env, **kwargs):
            if "--generate" in cmd:
                self.assertEqual(env["VOICE_DEVICE"], "cpu")
                return SimpleNamespace(returncode=0)
            report = Path(env["DIALOGUE_REPORT"])
            captured.append((cmd[-1], report.stem))
            report.write_text("{}", encoding="ascii")
            return SimpleNamespace(returncode=int(report.stem == "direct"))
        with TemporaryDirectory() as work, patch.object(bench.subprocess, "run", fake), \
                patch.object(bench, "review_form", return_value={}):
            folder = Path(work) / "lab"
            with patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()) as err:
                self.assertEqual(bench.run(folder, "cpu"), 2)
                self.assertIn("direct", err.getvalue())
            self.assertEqual(captured, [(str(folder / "stimuli"), name) for name in bench.PROFILES])
            self.assertTrue((folder / "mesures/avis.json").is_file())
