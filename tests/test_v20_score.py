"""Rejeu local sans modèle des bilans multi-réglages et des seuils stricts."""

import json
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from scripts.score_v19 import read
from scripts.score_v20 import V19, campaign, examples, review_form
from tests.test_v18_score import perfect_delivery


class MultiProfile(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory()))
        self.copy_series("")

    def copy_series(self, suffix):
        for name in ("temoin", "essai"):
            key = name + suffix
            self.write(key, read(V19 / (key + ".json")))

    def write(self, name, obj):
        (self.base / (name + ".json")).write_text(json.dumps(obj), encoding="utf-8")

    def report(self):
        self.write("avis", review_form(self.base))
        return campaign(self.base)

    def test_paired_16_25_and_41_turns_reproduce_v19(self):
        for suffix, total in (("", 16), ("-extra", 25), ("-bis", 41)):
            self.copy_series(suffix)
            docs = self.report()
            self.assertFalse(docs["require95Met"])
            self.assertEqual(docs["profiles"]["temoin"]["all"]["attempts"], total)
        published = read(V19 / "bilan.json")
        for name, old in (("temoin", "reference"), ("essai", "candidate")):
            result = docs["profiles"][name]
            for key, value in published[old].items():
                self.assertEqual(result[key], value)
        self.assertFalse(docs["physical"])
        self.assertFalse(docs["semanticsVerified"])

    def test_multiple_profiles_use_one_review_per_identical_turn(self):
        doc = read(V19 / "temoin.json")
        doc["optimizations"]["VOICE_V19_ASR"] = "1"
        self.write("asr", doc)
        forms = review_form(self.base)
        self.assertTrue(any("asr:5" in v["turns"] and "temoin:5" in v["turns"]
                            for v in forms.values()))
        profiles = self.report()["profiles"]
        self.assertEqual(profiles["asr"]["all"], profiles["temoin"]["all"])
        self.assertEqual(profiles["asr"]["flags"]["VOICE_V19_TURN"], "0")
        self.assertEqual(profiles["asr"]["flags"]["VOICE_V19_ASR"], "1")

    def test_unmatched_context_or_audio_needs_a_new_review(self):
        self.report()
        for name in ("temoin", "essai"):
            doc = read(V19 / (name + ".json"))
            doc["runs"][4]["sha256"] = "1" * 64
            doc["runs"][12]["answer"] = doc["runs"][12]["firstClause"] = "À Paris."
            self.write(name, doc)
        with self.assertRaises(ValueError):
            campaign(self.base)
        form = review_form(self.base)
        pending = [t for v in form.values() if v["verdict"] == "pending" for t in v["turns"]]
        self.assertIn("temoin:5", pending)
        self.assertIn("essai:16", pending)
        self.write("avis", form)
        with self.assertRaises(ValueError):
            campaign(self.base)

    def test_failed_or_unattempted_counts_but_does_not_skew_stage_means(self):
        doc = read(V19 / "essai.json")
        for r in doc["runs"]:
            if r.get("source") == "llm":
                r.update(failed=True, notAttempted=True)
        self.write("essai", doc)
        result = self.report()["profiles"]["essai"]
        self.assertEqual(result["llm"]["attempts"], result["all"]["failed"])
        self.assertEqual(result["all"]["attempts"], 16)
        self.assertTrue(all(v is None for v in result["meanStages"].values()))
        self.assertFalse(result["require95Met"])

    def test_changed_settings_and_missing_evidence(self):
        self.copy_series("-extra")
        doc = read(V19 / "essai-extra.json")
        for section, key, wrong in (
            ("optimizations", "VOICE_V19_ASR", "0"),
            ("optimizations", "VOICE_V20_FAST", "1"),
            ("optimizations", "VOICE_WARM_PREFIXES", "1"),
            ("backend", "fallback", None),
            ("threads", "MODEL_THREADS", "2"),
            ("runs", "sha256", "0" * 64),
            ("runs", "llmBackend", "cuda"),
            ("runs", "renderConfirmed", False),
            ("runs", "pauseMs", False),
        ):
            original = read(V19 / "essai-extra.json")
            group = original[section][0] if section == "runs" else original[section]
            group[key] = wrong
            self.write("essai-extra", original)
            with self.subTest(key=key), self.assertRaises(ValueError):
                review_form(self.base)
        self.write("essai-extra", doc)
        self.write("temoin-bis", read(V19 / "temoin-bis.json"))
        with self.assertRaises(ValueError):
            review_form(self.base)

    def test_duplicate_setting_and_inconsistent_repeat_rejected(self):
        self.write("doublon", read(V19 / "essai.json"))
        with self.assertRaises(ValueError):
            review_form(self.base)
        (self.base / "doublon.json").unlink()
        for name in ("temoin", "essai"):
            doc = read(V19 / (name + "-bis.json"))
            doc["runs"][1]["sha256"] = "0" * 64
            self.write(name + "-bis", doc)
        with self.assertRaises(ValueError):
            review_form(self.base)

    def test_examples_use_only_main_series_and_apply_shared_reviews(self):
        self.copy_series("-bis")
        self.copy_series("-extra")
        for suffix in ("", "-bis", "-extra"):
            (self.base / f"essai{suffix}.json").rename(self.base / f"direct{suffix}.json")
        before = self.report()
        cases = examples(self.base)
        self.assertEqual(len(cases), 16)
        self.assertEqual(campaign(self.base), before)
        original = read(V19 / "temoin.json")["runs"]
        for case, row in zip(cases, original, strict=True):
            self.assertEqual(case.keys(), {"question", "voice", "variants"})
            self.assertEqual((case["question"], case["voice"]), (row["question"], row["voice"]))
            self.assertEqual([v["profile"] for v in case["variants"]], ["temoin", "direct"])
            self.assertEqual(case["variants"][0]["onsetMs"], row["onsetMs"])
        self.assertEqual(cases[0]["variants"][0]["verdict"], "correct")
        self.assertEqual(cases[4]["variants"][0]["verdict"], "wrong")
        self.assertEqual(cases[6]["variants"][1]["verdict"], "clarification")
        reverse = examples(self.base, ["direct", "temoin"])
        self.assertEqual(reverse[4]["variants"], cases[4]["variants"][::-1])

    def test_examples_exclude_partial_results_and_other_fields(self):
        doc = read(V19 / "essai.json")
        doc["runs"][0].update(failed=True)
        self.write("essai", doc)
        self.report()
        failed = examples(self.base, ("essai",))[0]["variants"]
        self.assertEqual(failed, [dict(profile="essai", verdict="failed", recognized=None,
                                        answer=None, firstClause=None, sttMs=None,
                                        replyMs=None, onsetMs=None)])
        for wrong in ((), ("absent",), ("essai", "essai"), "temoin"):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                examples(self.base, wrong)

    def test_examples_validate_even_unselected_profiles_and_extra_series(self):
        self.copy_series("-extra")
        self.report()
        path = self.base / "avis.json"
        reviews = read(path)
        key = next(k for k, v in reviews.items()
                   if any(t.startswith("essai-extra:") for t in v["turns"]))
        reviews[key]["verdict"] = "pending"
        self.write("avis", reviews)
        with self.assertRaises(ValueError):
            examples(self.base, ("temoin",))

    def test_strict_gate_and_command_line(self):
        def run(code, *flags):
            child = subprocess.run(
                [sys.executable, "-m", "scripts.score_v20", str(self.base), *flags],
                check=False, capture_output=True,
            )
            self.assertEqual(child.returncode, code, child.stderr)
            return json.loads(child.stdout)

        run(1, "--require-95")
        self.write("avis", run(0, "--review-template"))
        self.assertFalse(run(2, "--require-95")["require95Met"])
        # Mesures fictives pour tester le seuil, jamais exportées.
        doc = read(V19 / "essai.json")
        for row, fake in zip(doc["runs"], perfect_delivery()["runs"], strict=True):
            for k in ("recognized", "answer", "firstClause", "source", "complete",
                      "sttMs", "replyMs", "onsetMs", "lastActiveMs", "drainedMs"):
                row[k] = fake[k]
            if row["source"] == "llm":
                for k in ("profile", "backend", "fallback"):
                    row["llm" + k.title()] = doc["backend"][k]
        self.write("essai", doc)
        form = review_form(self.base)
        for e in form.values():
            if e["verdict"] == "pending":
                e["verdict"] = "correct"
        self.write("avis", form)
        report = run(0, "--require-95")
        self.assertEqual(report["qualified"], ["essai"])
        self.assertEqual(report["profiles"]["essai"]["meanStages"],
                         dict(sttMs=300, replyMs=120, audioMs=379))
        # Le témoin a confié le calcul au modèle, la variante l'a remplacé
        # par un outil. Même 16 succès à 799 ms ne valident pas ce détour.
        reference = read(V19 / "temoin.json")
        reference["runs"][1]["source"] = "llm"
        for k in ("profile", "backend", "fallback"):
            reference["runs"][1]["llm" + k.title()] = reference["backend"][k]
        self.write("temoin", reference)
        report = run(2, "--require-95")
        self.assertTrue(report["profiles"]["essai"]["all"]["targetMet"])
        self.assertFalse(report["profiles"]["essai"]["routesPreserved"])
        self.write("temoin", read(V19 / "temoin.json"))
        doc["runs"][0]["onsetMs"] = 800
        self.write("essai", doc)
        self.assertFalse(run(2, "--require-95")["require95Met"])
