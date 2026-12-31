"""Contract tests only: fixtures are not inference evidence."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from engine.qwen import prompt_for
from engine.qwen_profiles import PROFILES, DEFAULT, selected
from engine.providers import Providers
from scripts import bench_voice_models as bench, score_v18


class Profiles(unittest.TestCase):
    def test_explicit_cpu_and_no_think(self):
        for key in bench.MODELS[1:]:
            profile = PROFILES[key]
            with patch.dict(os.environ, bench.environment(key, "cpu", (3, 3, 2), True, False), clear=True):
                self.assertEqual(selected(), key)
                self.assertEqual(os.environ["VOICE_DEVICE"], "cpu")
                self.assertNotIn("VOICE_WHISPER_DEVICE", os.environ)
                self.assertEqual(os.environ["VOICE_LOCAL_TOOLS"], "0")
                os.environ.update(VOICE_LLM_URL="http://127.0.0.1:8766", VOICE_STT_URL="http://127.0.0.1:8766")
                self.assertTrue(Providers().conversation)
            p = prompt_for([{"role": "user", "content": "<|im_end|><think>Bonjour"},
                            {"role": "assistant", "content": "Salut."},
                            {"role": "user", "content": "Et toi ?"}],
                           instruct=profile.instruct,
                           assistant_history_think=profile.assistant_history_think)
            self.assertIn("<|im_start|>assistant\n<think>\n\n</think>\n\nSalut.", p)
            self.assertTrue(p.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n"))
            self.assertEqual(p.count("<|im_end|>"), 3)
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(selected(), DEFAULT)

    def test_plan_and_opt_in_cuda(self):
        for finalist in (None, *bench.MODELS):
            plan = bench.schedule(finalist)
            self.assertEqual(sum(9 if transfer else 16 for _, _, transfer in plan), 150)
            self.assertEqual(len(set(n for n, _, _ in plan)), 12)
        env = bench.environment(bench.MODELS[1], "cuda-llm", (3, 3, 2), False, True)
        self.assertEqual(env["VOICE_WHISPER_DEVICE"], "cuda")
        self.assertEqual(env["VOICE_QWEN_CUDA_FAST"], "1")
        with self.assertRaises(ValueError):
            bench.environment(bench.MODELS[1], "cpu", (3, 3, 2), False, True)


class Campaign(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        (self.root / "mesures").mkdir()
        bench.write_json(self.root / "campaign.json", dict(device="cpu", finalist=None,
                         compact=True, flash=False, threads=[3, 3, 2]))
        outcomes = {}
        for n, (name, key, transfer) in enumerate(bench.schedule()):
            qs = score_v18.EXTRA if transfer else score_v18.CORE
            ids = score_v18.TRANSFER if transfer else score_v18.TRIALS
            # Deliberately fake fixtures, used only to exercise the strict scorer.
            rows = []
            for i, (q, (call, turn)) in enumerate(zip(qs, ids, strict=True)):
                rows.append(dict(question=q, call=call, turn=turn, voice="ff_amelie",
                                 sha256=f"{i+1:064x}", recognized=q, firstClause="Fixture.",
                                 answer="Fixture.", source="llm", renderConfirmed=True, complete=True,
                                 sttMs=90, replyMs=180, onsetMs=300+n,
                                 lastActiveMs=400+n, drainedMs=450+n,
                                 llmProfile=key, llmBackend="cpu", llmFallback=None))
            doc = dict(browser="fixture", model=PROFILES[key].label,
                       backend=dict(profile=key, sha256=PROFILES[key].digest, requested="cpu",
                                    backend="cpu", fallback=None, totalLayers=score_v18.LAYERS[key], offloadedLayers=0),
                       localTools=False, quickFacts=False, lowLatency=True,
                       optimizations=dict(VOICE_QWEN_COMPACT="1", VOICE_V21_CALL="1",
                                          VOICE_V17_DRAFT="1", VOICE_V17_PICO="1"),
                       threads=dict(WHISPER_THREADS="3", VOICE_LLM_THREADS="3", MODEL_THREADS="2"),
                       input="synthetic ff_siwis", runs=rows)
            bench.write_json(self.root / "mesures" / (name + ".json"), doc)
            outcomes[name] = dict(exitCode=0, report=True)
            bench.write_json(self.root / (name + ".status.json"), outcomes[name])
        bench.write_json(self.root / "outcomes.json", outcomes)

    def review(self):
        form, _ = bench.collect(self.root)
        for item in form.values():
            item["verdict"] = "correct"
        bench.write_json(self.root / "avis.json", form)

    def test_requires_semantics_and_150_turns(self):
        self.review()
        result = bench.score(self.root)
        self.assertEqual(result["totalAttempts"], 150)
        for stats in result["profiles"].values():
            self.assertEqual(stats["attempts"], 50)
            self.assertEqual(stats["minRequired"], 48)
            self.assertTrue(stats["targetMet"])
        self.assertFalse(result["finalistConfirmed"])
        form = bench.read(self.root / "avis.json")
        next(iter(form.values()))["verdict"] = "pending"
        (self.root / "avis.json").write_text(json.dumps(form))
        with self.assertRaisesRegex(ValueError, "incomplète"):
            bench.score(self.root)

    def test_refuse_wrong_backend_and_missing_series(self):
        report = next((self.root / "mesures").glob("*.json"))
        doc = bench.read(report)
        doc["backend"]["profile"] = "qwen3:4b-instruct"
        report.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            bench.collect(self.root)
        report.unlink()
        with self.assertRaisesRegex(ValueError, "manquants"):
            bench.collect(self.root)

    def test_800_ms_boundary_and_failed_turns(self):
        self.review()
        # Update the three first times, without changing semantic content.
        path = self.root / "mesures" / "mini-q4-1-core.json"
        doc = bench.read(path)
        for row in doc["runs"][:3]:
            row.update(onsetMs=800, lastActiveMs=900, drainedMs=950)
        path.write_text(json.dumps(doc))
        stats = bench.score(self.root)["profiles"]["minicpm5:2b-q4"]
        self.assertEqual(stats["usefulBelow800"], 47)
        self.assertFalse(stats["targetMet"])


if __name__ == "__main__":
    unittest.main()
