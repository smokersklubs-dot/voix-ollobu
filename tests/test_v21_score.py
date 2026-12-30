"""Rejeu local des archives et des seuils. Aucune inférence ni publication."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.score_v19 import read
from scripts.score_v21 import DOCS, campaign, examples, review_form


class PairedDialogue(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory()))
        self.add_pair("")
        self.add_pair("-extra")

    def add_pair(self, suffix):
        doc = read(DOCS / "v19" / ("temoin" + suffix + ".json"))
        for side, flag in (("temoin", "0"), ("candidat", "1")):
            doc["optimizations"]["VOICE_V21_CALL"] = flag
            self.write(side + suffix, doc)

    def write(self, name, obj):
        (self.base / (name + ".json")).write_text(json.dumps(obj), encoding="utf-8")

    def report(self):
        self.write("avis", review_form(self.base))
        return campaign(self.base)

    def test_paired_transfer_repeat_and_examples(self):
        report = self.report()
        self.assertFalse(report["physical"])
        self.assertFalse(report["semanticsVerified"])
        self.assertTrue(report["allRendered"])
        self.assertTrue(report["routesPreserved"])
        self.assertFalse(report["require95Met"])
        self.assertEqual(report["comparison"]["medianDeltaMs"], 0)
        self.assertEqual(report["series"]["first"]["temoin"]["all"]["attempts"], 16)
        self.assertEqual(report["series"]["transfer"]["candidat"]["all"]["attempts"], 9)
        self.assertEqual(len(examples(self.base)), 25)
        with self.assertRaises(ValueError):
            examples(self.base, "repeat")
        self.add_pair("-bis")
        repeated = self.report()
        old = read(DOCS / "v19/bilan.json")["reference"]
        for key in ("all", "llm", "stages"):
            self.assertEqual(repeated["profiles"]["candidat"][key], old[key])
        self.assertEqual(len(examples(self.base)), 41)
        cases = examples(self.base, "repeat")
        self.assertEqual(len(cases), 16)
        self.assertEqual([v["profile"] for v in cases[0]["variants"]], ["temoin", "candidat"])

    def test_reuse_v20_and_refuse_changed_context_or_verdict(self):
        doc = read(self.base / "candidat.json")
        doc["runs"] = read(DOCS / "v20/ecoute.json")["runs"]
        self.write("candidat", doc)
        self.report()
        doc["runs"][12].update(answer="À Paris.", firstClause="À Paris.")
        self.write("candidat", doc)
        with self.assertRaises(ValueError):
            campaign(self.base)
        form = review_form(self.base)
        pending = [t for e in form.values() if e["verdict"] == "pending" for t in e["turns"]]
        self.assertIn("candidat:13", pending)
        self.assertIn("candidat:16", pending)
        self.write("avis", form)
        with self.assertRaises(ValueError):
            examples(self.base, "transfer")

    def test_failures_count_even_with_unknown_provider(self):
        previous = self.report()["profiles"]["candidat"]["llm"]
        doc = read(self.base / "candidat.json")
        row = doc["runs"][0]
        self.assertEqual(row.pop("source"), "llm")
        row.update(failed=True)
        self.write("candidat", doc)
        report = self.report()
        self.assertFalse(report["allRendered"])
        current = report["profiles"]["candidat"]["llm"]
        self.assertEqual(current["failed"], 1)
        self.assertEqual(current["attempts"], previous["attempts"])
        case = examples(self.base)[0]["variants"][1]
        self.assertEqual(case["verdict"], "failed")
        self.assertIsNone(case["answer"])
        self.assertIsNone(case["onsetMs"])

    def test_paired_review_applies_identically_even_when_only_latency_changes(self):
        doc = read(self.base / "candidat-extra.json")
        for row in doc["runs"]:
            for key in ("onsetMs", "lastActiveMs", "drainedMs"):
                row[key] += 15
        self.write("candidat-extra", doc)
        report = self.report()
        useful = report["series"]["transfer"]["temoin"]["all"]["useful"]
        self.assertGreater(useful, 0)
        self.assertEqual(report["comparison"]["slower"], useful)
        self.assertEqual(report["comparison"]["lostUseful"], 0)
        self.assertEqual(report["comparison"]["gainedUseful"], 0)
        notes = read(self.base / "avis.json")
        entry = next(v for v in notes.values() if "temoin:5" in v["turns"])
        self.assertIn("candidat:5", entry["turns"])
        entry["turns"].remove("temoin:5")
        self.write("avis", notes)
        with self.assertRaises(ValueError):
            campaign(self.base)

    def test_repeat_requires_paired_and_identical_inputs(self):
        self.add_pair("-bis")
        for side in ("temoin", "candidat"):
            doc = read(self.base / (side + "-bis.json"))
            doc["runs"][2]["sha256"] = "0" * 64
            self.write(side + "-bis", doc)
        with self.assertRaises(ValueError):
            review_form(self.base)
        (self.base / "temoin-bis.json").unlink()
        with self.assertRaises(ValueError):
            review_form(self.base)

    def test_no_selection_or_configuration_drift(self):
        for section, key, wrong in (
            ("optimizations", "VOICE_V21_CALL", "0"),
            ("optimizations", "VOICE_V21_OTHER", "1"),
            ("optimizations", "VOICE_V20_DIRECT", "1"),
            ("optimizations", "VOICE_V19_ASR", "1"),
            ("threads", "MODEL_THREADS", "2"),
            ("runs", "renderConfirmed", False),
            ("runs", "sha256", "0" * 64),
            ("runs", "firstClause", "Sans rapport."),
            ("runs", "llmBackend", "cuda"),
        ):
            doc = read(self.base / "temoin-extra.json")
            doc["optimizations"]["VOICE_V21_CALL"] = "1"
            target = doc[section][0] if section == "runs" else doc[section]
            target[key] = wrong
            self.write("candidat-extra", doc)
            with self.subTest(key=key), self.assertRaises(ValueError):
                review_form(self.base)
        for side in ("temoin", "candidat"):
            (self.base / f"{side}-extra.json").unlink()
        with self.assertRaises(ValueError):
            review_form(self.base)

    def test_cli_and_exact_threshold(self):
        def run(code, *flags):
            child = subprocess.run(
                [sys.executable, "-m", "scripts.score_v21", str(self.base), *flags],
                check=False, capture_output=True,
            )
            self.assertEqual(child.returncode, code, child.stderr)
            return json.loads(child.stdout)

        run(1, "--require-95")
        self.write("avis", run(0, "--review-template"))
        self.assertFalse(run(2, "--require-95")["require95Met"])
        # Cas artificiel limité au dossier temporaire pour isoler le seuil.
        for name in ("candidat", "candidat-extra"):
            doc = read(self.base / (name + ".json"))
            for row in doc["runs"]:
                text = "Exemple uniquement pour le calcul du seuil."
                row.update(recognized=row["question"], answer=text, firstClause=text,
                           source="llm", complete=True, sttMs=300, replyMs=420,
                           onsetMs=799, lastActiveMs=920, drainedMs=1050)
                for k in ("profile", "backend", "fallback"):
                    row["llm" + k.title()] = doc["backend"][k]
            self.write(name, doc)
        form = review_form(self.base)
        for entry in form.values():
            if entry["verdict"] == "pending":
                entry["verdict"] = "correct"
        self.write("avis", form)
        doc["runs"][0]["onsetMs"] = 800
        self.write("candidat-extra", doc)
        passed = run(0, "--require-95")
        self.assertEqual(passed["profiles"]["candidat"]["llm"]["usefulBelow800"], 24)
        doc["runs"][1]["onsetMs"] = 800
        self.write("candidat-extra", doc)
        self.assertFalse(run(2, "--require-95")["require95Met"])
        # Le calcul a été confié au modèle par le témoin. Une délégation
        # à un outil ne peut pas qualifier la variante, même très rapide.
        reference = read(self.base / "temoin-extra.json")
        row = reference["runs"][5]
        row["source"] = "llm"
        for k in ("profile", "backend", "fallback"):
            row["llm" + k.title()] = reference["backend"][k]
        self.write("temoin-extra", reference)
        doc["runs"][1]["onsetMs"] = 799
        doc["runs"][5]["source"] = "arithmetic"
        self.write("candidat-extra", doc)
        report = run(2, "--require-95")
        self.assertTrue(report["profiles"]["candidat"]["all"]["targetMet"])
        self.assertTrue(report["profiles"]["candidat"]["llm"]["targetMet"])
        self.assertFalse(report["routesPreserved"])
