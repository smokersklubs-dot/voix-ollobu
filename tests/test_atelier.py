"""Portable listening room, with generated test tones and no model weights."""

import base64
import hashlib
import io
import json
import math
import os
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from scripts import atelier

INJECTION = '</script><img src="network"> & \u2028'
SHELL = """<!doctype html><html data-edition="studio"><head>
<link rel="stylesheet" href="/demo/atelier.css">
<script type="module" src="/demo/atelier.mjs"></script>
</head><body><script type="application/json" id="dataset">__DATASET__</script></body></html>"""


def tone(amplitude):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(struct.pack("<hhhh", 0, amplitude, 0, -amplitude) * 6000)
    return buffer.getvalue()


class Atelier(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.clips = self.root / "clips"
        self.clips.mkdir()
        self.bench = self.root / "docs/v16/rendu.json"
        self.bench.parent.mkdir(parents=True)
        self.bench.write_text(
            json.dumps({"physical": False, "turns": [], "protocol": INJECTION})
        )
        self.index = {}
        for i, (voice, (name, lang, provider)) in enumerate(atelier.VOICES.items()):
            amplitude = 2048 * (i + 1)
            raw = tone(amplitude)
            filename = voice + ".wav"
            (self.clips / filename).write_bytes(raw)
            self.index[voice] = {
                "voiceId": voice,
                "name": name,
                "lang": lang,
                "provider": provider,
                "text": INJECTION,
                "file": filename,
                "sampleRate": 24000,
                "durationMs": 1000,
                "modelLicense": "Apache-2.0",
                "rmsDbfs": round(20 * math.log10(amplitude / 32768 / math.sqrt(2)), 2),
                "peakDbfs": round(20 * math.log10(amplitude / 32768), 2),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        self.write_index(dict(reversed(list(self.index.items()))))

    def write_index(self, index):
        (self.clips / "index.json").write_text(json.dumps(index), encoding="utf-8")

    def test_tuning_optional_dynamic_and_aggregated(self):
        from scripts.score_v18 import _summary

        def pack():
            return json.loads(atelier.bundle(self.clips, self.bench))

        self.assertNotIn("tuning", pack())
        path = self.root / "docs/v20/bilan.json"
        path.parent.mkdir()
        turns = [({"onsetMs": 650}, "correct"), ({"onsetMs": 800}, "correct"),
                 ({"onsetMs": 500}, "wrong"), ({}, "failed")]
        profile = {
            "modelId": "qwen3:1.7b", "backend": "cpu", "fallback": None,
            "all": _summary(turns), "llm": _summary(turns[:2]),
            "note": "privé",
        }
        source = {
            "physical": False, "semanticsVerified": False,
            "profiles": {key: profile for key in ("direct", "temoin", "combine", "privé")},
        }
        path.write_text(json.dumps(source))
        result = pack()["tuning"]
        rows = result["rows"]
        self.assertNotIn("privé", json.dumps(result, ensure_ascii=False))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["name"], "Témoin")
        self.assertEqual(rows[1]["name"], "Réponse directe")
        self.assertEqual(rows[2]["all"]["attempts"], 4)
        self.assertEqual(rows[2]["llm"]["usefulBelow800"], 1)
        for area, key, invalid in (
            (None, "physical", True), (None, "semanticsVerified", True),
            ("direct", "modelId", "custom"), ("direct", "backend", "cuda"),
            ("all", "attempts", 2), ("all", "correct", -1),
            ("llm", "usefulBelow800", 2), ("llm", "p50Ms", "texte"),
            ("llm", "p95Ms", float("inf")),
        ):
            with self.subTest(area=area, key=key), self.assertRaises(ValueError):
                bad = json.loads(json.dumps(source))
                target = bad if area is None else bad["profiles"]["direct"]
                if area in ("all", "llm"):
                    target = target[area]
                target[key] = invalid
                path.write_text(json.dumps(bad))
                pack()

    def test_quality_comparison_without_individual_replies(self):
        def pack():
            return json.loads(atelier.bundle(self.clips, self.bench))

        self.assertNotIn("performance", pack())
        source = atelier.ROOT / "docs/v18/campagne.json"
        campaign = json.loads(source.read_text(encoding="utf-8"))
        report = {"physical": False, "semanticsVerified": False, "require95Met": False}
        for role, model in zip(("reference", "candidate"), campaign["models"][:2], strict=True):
            model["stages"] = {
                "sttMs": 400, "replyMs": 225.5, "audioMs": 100, "answer": "privé",
            }
            model["all"]["text"] = model["llm"]["audio"] = "privé"
            report[role] = model
        path = self.root / "docs/v19/bilan.json"
        path.parent.mkdir()
        path.write_text(json.dumps(report))
        view = pack()["performance"]
        self.assertNotIn("privé", json.dumps(view, ensure_ascii=False))
        self.assertEqual(view["reference"]["all"]["attempts"], 41)
        self.assertEqual(view["candidate"]["llm"]["attempts"], 32)
        self.assertEqual(view["candidate"]["stages"]["replyMs"], 225.5)
        for group, key, value in (
            (None, "physical", True), (None, "semanticsVerified", True),
            (None, "require95Met", True), ("candidate", "modelId", "confidentiel"),
            ("candidate", "backend", "cuda"), ("candidate", "fallback", "privé"),
            ("all", "attempts", 32), ("all", "failed", -1), ("all", "useful", True),
            ("all", "targetMet", True), ("all", "clarifications", 5),
            ("llm", "wrong", 13), ("llm", "correct", -1), ("llm", "p50Ms", 999999),
            ("stages", "sttMs", float("inf")), ("stages", "audioMs", -1),
            ("stages", "replyMs", None), ("stages", "sttMs", "privé"),
        ):
            with self.subTest(group=group, key=key), self.assertRaises(ValueError):
                bad = json.loads(json.dumps(report))
                target = bad if group is None else bad["candidate"]
                if group in ("all", "llm", "stages"):
                    target = target[group]
                target[key] = value
                path.write_text(json.dumps(bad))
                pack()


    def test_optional_quality_requires_three_models_and_one_reference(self):
        bench = self.root / "docs/v18"
        bench.mkdir()
        medium, large = bench / "bilan-medium.json", bench / "bilan-large.json"

        def pack():
            return json.loads(atelier.bundle(self.clips, self.bench))

        def record(key):
            return {
                "modelId": key, "backend": "cpu", "fallback": "cuda_unavailable",
                "verdicts": ["confidentiel"],
                "all": {
                    "attempts": 16, "confirmed": 16, "correct": 11,
                    "below800": 5, "usefulBelow800": 3, "pendingReview": 0,
                    "p50Ms": 842.5, "p95Ms": 1280, "answer": "confidentiel",
                },
            }

        def score(key):
            return {
                "physical": False, "semanticsVerified": False,
                "reference": record("qwen3:0.6b"), "candidate": record(key),
            }

        self.assertNotIn("quality", pack())
        medium.write_text(json.dumps(score("qwen3:1.7b")))
        self.assertNotIn("quality", pack())
        data = score("qwen3:4b-instruct")
        data["candidate"].update(backend="cuda", fallback=None)
        data["candidate"]["all"].update(correct=12, usefulBelow800=5)
        large.write_text(json.dumps(data))
        view = pack()["quality"]
        self.assertNotIn("confidentiel", json.dumps(view))
        self.assertEqual(len(view), 3)
        self.assertEqual(view[0]["p50Ms"], 842.5)
        self.assertEqual(view[1]["fallback"], "cuda_unavailable")
        self.assertEqual(view[2]["backend"], "cuda")
        self.assertEqual(view[2]["usefulBelow800"], 5)
        for side, field, value in [
            ("reference", "correct", 10), ("candidate", "attempts", 9),
            ("candidate", "confirmed", 10), ("candidate", "p50Ms", "texte"),
            ("candidate", "p95Ms", 700), ("candidate", "usefulBelow800", 6),
            ("candidate", "correct", True), ("candidate", "pendingReview", 10),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                bad = score("qwen3:4b-instruct")
                bad[side]["all"][field] = value
                large.write_text(json.dumps(bad))
                pack()
        for key, value in (
            ("modelId", "qwen3:1.7b"), ("backend", "cuda"), ("fallback", "privé"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                bad = score("qwen3:4b-instruct")
                bad["candidate"][key] = value
                large.write_text(json.dumps(bad))
                pack()

    def test_optional_dialogue_only_embeds_numeric_qwen_aggregates(self):
        from scripts.score_v17 import compare

        def pack():
            return json.loads(atelier.bundle(self.clips, self.bench))

        self.assertNotIn("dialogue", pack())
        archive = atelier.ROOT / "docs/v15/cpu-temoin.json"
        baseline = json.loads(archive.read_text(encoding="utf-8"))
        score = compare(baseline, baseline)
        path = self.root / "docs/v17/bilan.json"
        path.parent.mkdir()
        score["candidate"]["llm"]["answer"] = "confidentiel"
        score["reference"]["all"]["text"] = "confidentiel"
        path.write_text(json.dumps(score), encoding="utf-8")
        view = pack()["dialogue"]
        self.assertNotIn("confidentiel", json.dumps(view))
        self.assertEqual(view["reference"], view["candidate"])
        self.assertEqual(view["reference"]["attempts"], 12)
        self.assertEqual(view["reference"]["below800"], 2)
        self.assertEqual(view["candidate"]["p50Ms"], 1165)
        self.assertEqual(view["candidate"]["firstClauseToOutput"], 243)
        for field, value in (("below800", 13), ("attempts", True), ("p50Ms", "texte")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                bad = compare(baseline, baseline)
                bad["candidate"]["llm"][field] = value
                path.write_text(json.dumps(bad), encoding="utf-8")
                pack()

    def test_escaped_ordered_and_lossless(self):
        raw = atelier.bundle(self.clips, self.bench)
        for c in "<>&\u2028":
            self.assertNotIn(c, raw)
        data = json.loads(raw)
        self.assertEqual(data["bench"]["protocol"], INJECTION)
        self.assertEqual(
            [row["voiceId"] for row in data["clips"]],
            ["ff_amelie", "fm_theo", "af_heart", "zf_xiaobei"],
        )
        for row in data["clips"]:
            content = base64.b64decode(row.pop("audio"), validate=True)
            self.assertEqual(content, (self.clips / row["file"]).read_bytes())
            self.assertEqual(row, self.index[row["voiceId"]])

    def test_metadata_inconsistency_and_traversal(self):
        for bad in [
            {"name": "unknown"},
            {"file": "../ff_amelie.wav"},
            {"voiceId": "fm_theo"},
            {"lang": "en"},
            {"provider": "remote"},
            {"durationMs": 42},
            {"sha256": "0" * 64},
            {"rmsDbfs": 0},
            {"peakDbfs": -90},
            {"extra": "secret"},
            {"text": "other"},
        ]:
            with self.subTest(bad=bad):
                self.write_index(
                    {**self.index, "ff_amelie": {**self.index["ff_amelie"], **bad}}
                )
                with self.assertRaises(ValueError):
                    atelier.bundle(self.clips, self.bench)
        self.write_index({})
        with self.assertRaises(ValueError):
            atelier.bundle(self.clips, self.bench)

    def test_invalid_audio_even_with_matching_hash(self):
        wav = self.clips / "ff_amelie.wav"
        audio = wav.read_bytes()
        for bad in (
            b"",
            b"X" + audio[1:],
            audio[:-1],
            audio + b"oops",
            tone(0),
            b"A" * 480045,
        ):
            wav.write_bytes(bad)
            self.index["ff_amelie"]["sha256"] = hashlib.sha256(bad).hexdigest()
            self.write_index(self.index)
            with self.assertRaises(ValueError):
                atelier.bundle(self.clips, self.bench)

    @unittest.skipIf(os.name == "nt", "Création de liens soumise à autorisation")
    def test_symlinks_refused(self):
        for path in (
            self.clips / "index.json",
            self.clips / "af_heart.wav",
            self.bench,
            self.clips,
        ):
            with self.subTest(name=path.name):
                saved = path.rename(self.root / "saved")
                path.symlink_to(saved)
                with self.assertRaises(ValueError):
                    atelier.bundle(self.clips, self.bench)
                path.unlink()
                saved.rename(path)

    def test_portable_and_private_output(self):
        demo = self.root / "demo"
        demo.mkdir()
        (demo / "atelier.html").write_text(SHELL)
        (demo / "atelier.css").write_text("body{color:black}")
        (demo / "atelier-report.mjs").write_text("export const MAX_REPORT_BYTES=4096;")
        (demo / "atelier-gpu.mjs").write_text("export async function readGpuReport() {}")
        (demo / "atelier.mjs").write_text(
            "import { readGpuReport } from './atelier-gpu.mjs';\n"
            "import { readReport, MAX_REPORT_BYTES } from './atelier-report.mjs';\nvoid MAX_REPORT_BYTES;"
        )
        page = atelier.portable(self.clips, self.root)
        self.assertIn('data-edition="portable"', page)
        self.assertNotIn("import {", page)
        self.assertNotIn("/demo/", page)
        self.assertNotIn("__DATASET__", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("connect-src 'none'", page)
        self.assertIn("media-src blob:", page)
        output = self.root / "atelier.html"
        with (
            patch.object(atelier, "portable", return_value=page),
            patch("sys.argv", ["atelier", str(self.clips), str(output)]),
        ):
            atelier.main()
            self.assertEqual(output.read_text(encoding="utf-8"), page)
            if os.name == "posix":
                self.assertEqual(output.stat().st_mode & 0o077, 0)
            with self.assertRaises(FileExistsError):
                atelier.main()
        (demo / "atelier.html").write_text(SHELL + "__DATASET__")
        with self.assertRaises(ValueError):
            atelier.portable(self.clips, self.root)
