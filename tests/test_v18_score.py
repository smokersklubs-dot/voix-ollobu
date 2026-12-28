"""Vérification des bilans publiés et des cas limites sans charger les modèles."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from engine.qwen_profiles import PROFILES
from scripts.campaign_v18 import campaign
from scripts.score_v18 import compare

ROOT = Path(__file__).parents[1]


def fixture(name="candidat", key="qwen3:0.6b"):
    # Les archives V17 ne constituent pas une preuve V18. Les valeurs inventées
    # ici restent locales aux tests et ne sont jamais publiées comme mesures.
    path = ROOT / "docs" / "v17" / f"{name}.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["model"] = PROFILES[key].label
    doc["backend"] = {
        "profile": key, "sha256": PROFILES[key].digest,
        "backend": "cpu", "requested": "auto", "fallback": "cuda_unavailable",
        "totalLayers": 37 if key == "qwen3:4b-instruct" else 29, "offloadedLayers": 0,
    }
    for row in doc["runs"]:
        row.update(
            sttMs=300,
            replyMs=420,
            onsetMs=799,
            lastActiveMs=920,
            drainedMs=1050,
            renderConfirmed=True,
            complete=row["source"] != "clarification",
            firstClause=row["answer"],
        )
    return doc


def perfect_delivery():
    doc = fixture()
    answers = {
        4: "Victor Hugo.",
        5: "Une tartine de confiture.",
        6: "Matin gourmand.",
        7: "Un chaton.",
        8: "La chlorophylle réfléchit surtout le vert.",
        9: "Les plantes utilisent la lumière pour transformer eau et CO2 en sucres.",
        11: "Rouge.",
        12: "Un album de photos.",
        16: "Des lasagnes.",
    }
    for i, answer in answers.items():
        row = doc["runs"][i - 1]
        row.update(
            source="llm",
            recognized=row["question"],
            answer=answer,
            firstClause=answer,
            complete=True,
        )
    return doc


class QualityLatency(unittest.TestCase):
    def test_published_reports_share_reviews_and_recompute_exactly(self):
        def read(name):
            return json.loads((ROOT / "docs/v18" / f"{name}.json").read_text(encoding="utf-8"))

        data = campaign(ROOT / "docs/v18")
        self.assertEqual(data, read("campagne"))
        self.assertTrue(all(model["all"]["attempts"] == 41 for model in data["models"]))

    def test_repeat_validates_same_inputs_backend_and_scores(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            for original in (ROOT / "docs/v18").glob("*.json"):
                (path / original.name).write_bytes(original.read_bytes())
            target = path / "large-repeat.json"
            original = json.loads(target.read_text())
            for key, value in (("llmBackend", "cuda"), ("sha256", "0" * 64), ("onsetMs", 0)):
                data = deepcopy(original)
                data["runs"][0][key] = value
                target.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    campaign(path)

    def test_compute_evidence_cannot_turn_cpu_fallback_into_gpu_success(self):
        ref = fixture()
        gpu = fixture(key="qwen3:4b-instruct")
        gpu["backend"].update(backend="cuda", offloadedLayers=37, fallback=None)
        report = compare(ref, gpu)
        self.assertEqual(report["reference"]["fallback"], "cuda_unavailable")
        self.assertEqual(report["candidate"]["modelId"], "qwen3:4b-instruct")
        self.assertEqual(report["candidate"]["backend"], "cuda")
        self.assertIsNone(report["candidate"]["fallback"])
        for doc, key, value in [
            (ref, "backend", "cuda"), (ref, "requested", "cuda"),
            (ref, "fallback", None), (ref, "offloadedLayers", False),
            (gpu, "offloadedLayers", 36), (gpu, "totalLayers", 29),
            (gpu, "sha256", "0" * 64), (gpu, "fallback", "cuda_load"),
            (gpu, "requested", "cpu"), (gpu, "url", "privé"),
        ]:
            broken = deepcopy(doc)
            broken["backend"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                compare(ref, broken)

    def test_fast_delivery_does_not_certify_content(self):
        ref = fixture()
        larger = fixture(key="qwen3:1.7b")
        result = compare(ref, larger)
        self.assertFalse(result["physical"] or result["semanticsVerified"])
        self.assertFalse(result["require95Met"])
        total = result["candidate"]["all"]
        self.assertEqual(total["attempts"], 16)
        self.assertEqual(total["below800"], 14)
        self.assertEqual(total["clarifications"], 2)
        self.assertEqual(total["wrong"], 3)
        self.assertEqual(total["pendingReview"], 4)
        self.assertEqual(total["usefulBelow800"], 7)
        self.assertEqual(result["candidate"]["llm"]["attempts"], 12)
        self.assertNotIn("Paris", json.dumps(result))

    def test_other_corpus_and_non_answers(self):
        doc = fixture("transfert")
        report = compare(doc, doc, transfer=True)["candidate"]
        self.assertEqual(report["all"]["attempts"], 9)
        self.assertEqual(report["all"]["wrong"], 2)
        self.assertEqual(report["all"]["useful"], 5)
        self.assertEqual(report["verdicts"][3], "wrong")
        with self.assertRaises(ValueError):
            compare(doc, doc)

    def test_reviews_are_bound_to_reply_first_clause_context_and_input(self):
        ref, other = perfect_delivery(), perfect_delivery()
        template = compare(ref, other, template=True)
        self.assertTrue(template)
        self.assertTrue(all(len(item["turns"]) == 2 for item in template.values()))
        for item in template.values():
            item["verdict"] = "correct"
        self.assertTrue(compare(ref, other, reviews=template)["require95Met"])
        for turn, changes in [
            (5, {"recognized": "Une autre demande."}),
            (5, {"answer": "Une tartine de miel.", "firstClause": "Une tartine de miel."}),
            (5, {"firstClause": "Une tartine"}),
            (14, {"answer": "Milan.", "firstClause": "Milan."}),
        ]:
            modified = deepcopy(other)
            modified["runs"][turn - 1].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                compare(ref, modified, reviews=template)
        for value in ("yes", True, None, 1):
            next(iter(template.values()))["verdict"] = value
            with self.assertRaises(ValueError):
                compare(ref, other, reviews=template)

    def test_95_percent_needs_all_sixteen_and_strictly_less_than_800(self):
        ref, other = perfect_delivery(), perfect_delivery()
        template = compare(ref, other, template=True)
        for item in template.values():
            item["verdict"] = "correct"
        other["runs"][0]["onsetMs"] = 800
        verdict = compare(ref, other, reviews=template)
        self.assertFalse(verdict["require95Met"])
        summary = verdict["candidate"]["all"]
        self.assertEqual(summary["p95Ms"], 800)
        self.assertEqual(summary["usefulBelow800"], 15)
        self.assertEqual(summary["correct"], 16)
        self.assertFalse(summary["targetMet"])

    def test_lead_in_is_not_a_useful_answer(self):
        doc = perfect_delivery()
        doc["runs"][0].update(firstClause="Très bien.", answer="Très bien. Paris.")
        form = compare(doc, doc, template=True)
        for entry in form.values():
            entry["verdict"] = "late" if "candidate:1" in entry["turns"] else "correct"
        report = compare(doc, doc, reviews=form)["candidate"]
        self.assertEqual(report["all"]["correct"], 16)
        self.assertEqual(report["all"]["useful"], 15)
        self.assertEqual(report["verdicts"][0], "late")
        for text in ("Pas Paris.", "Paris ou Lyon.", "Paris. Non, Lyon."):
            doc["runs"][0].update(firstClause=text, answer=text)
            self.assertEqual(compare(doc, doc)["candidate"]["verdicts"][0], "pending")
        text = "Victor Hugo raconte la vie de Jean Valjean."
        doc["runs"][3].update(firstClause=text, answer=text)
        self.assertEqual(compare(doc, doc)["candidate"]["verdicts"][3], "pending")

    def test_no_missing_or_corrupt_evidence(self):
        ref = fixture()
        old = json.loads((ROOT / "docs/v17/candidat.json").read_text(encoding="utf-8"))
        old["backend"] = ref["backend"]
        with self.assertRaises(ValueError):
            compare(ref, old)
        for key, value in [
            ("renderConfirmed", 1), ("renderConfirmed", False), ("complete", 0),
            ("firstClause", "Par"), ("firstClause", ""), ("onsetMs", -1),
            ("onsetMs", True), ("turn", 2), ("question", "Faux"),
            ("sha256", "0" * 64), ("voice", "autre"), ("source", "cldr"),
        ]:
            other = deepcopy(ref)
            other["runs"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(ref, other)
        for key, value in [
            ("optimizations", {}), ("model", "autre"), ("backend", {}),
            ("browser", "différent"), ("threads", {"MODEL_THREADS": "1"}),
            ("localTools", False), ("quickFacts", True),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(ref, {**ref, key: value})

    def test_incomplete_failed_skipped_and_clarification_count_against_budget(self):
        doc = perfect_delivery()
        rows = doc["runs"]
        rows[0]["complete"] = False
        rows[1].update(failed=True)
        rows[2].update(failed=True, notAttempted=True)
        rows[3].update(source="clarification", complete=False)
        report = compare(doc, doc)["candidate"]["all"]
        self.assertEqual(report["attempts"], 16)
        self.assertEqual(report["confirmed"], 14)
        self.assertEqual(report["incomplete"], 1)
        self.assertEqual(report["below800"], 12)
        self.assertEqual(report["clarifications"], 1)
        for r in rows:
            r.update(failed=True)
        empty = compare(doc, doc)["candidate"]["all"]
        self.assertIsNone(empty["p95Ms"])
        self.assertEqual(empty["usefulBelow800"], 0)

    def test_cli_template_and_budget_return_codes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            review = Path(tmp) / "review.json"
            path.write_text(json.dumps(perfect_delivery()), encoding="utf-8")
            cmd = [sys.executable, "-B", "-m", "scripts.score_v18", path, path]

            def read(code, *flags):
                result = subprocess.run(cmd + list(flags), cwd=ROOT, capture_output=True)
                self.assertEqual(result.returncode, code, result.stderr)
                return json.loads(result.stdout)

            read(1, "--transfer")
            read(2, "--require-95")
            form = read(0, "--review-template")
            for item in form.values():
                item["verdict"] = "correct"
            review.write_text(json.dumps(form), encoding="utf-8")
            self.assertTrue(read(0, "--reviews", review, "--require-95")["require95Met"])
