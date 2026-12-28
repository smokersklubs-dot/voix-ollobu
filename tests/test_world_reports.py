"""Cross-check published synthetic evidence in CI without downloading any weights."""

import json
import unittest
from pathlib import Path

import numpy as np

from engine import kitten, world
from scripts.qualify_languages import normalized
from scripts.score_v11 import compare

DOCS = Path(__file__).resolve().parents[1] / "docs"


def report(name):
    return json.loads((DOCS / (name + ".json")).read_text(encoding="utf-8"))


class PublishedWorld(unittest.TestCase):
    def test_native_rows_match_audio_with_no_mixes_or_multilingual_presets(self):
        rows = [
            row
            for pack in ("base", "kitten", "creations", "super")
            for row in report("v9/" + pack)["records"]
        ]
        self.assertEqual(len(rows), 182)
        self.assertEqual(len({r["sha256"] for r in rows}), 182)
        self.assertEqual(len({r["voice"] for r in rows}), 182)
        self.assertEqual({r["lang"] for r in rows}, set(world.LANGS))
        self.assertTrue(all(r["rms"] >= 20 and not r["saturated"] for r in rows))
        native = {
            r["voice"]: (r["lang"], r["source"][0])
            for r in rows
            if r["kind"] == "native"
        }
        self.assertEqual(len(native), 147)
        self.assertEqual(len({lang for lang, _ in native.values()}), 14)
        self.assertEqual(len({label for _, label in native.values()}), 111)
        self.assertTrue(
            all(r["license"] == "Apache-2.0" for r in rows if r["voice"] in native)
        )
        vectors = report("v9/vecteurs")["items"]
        self.assertEqual(len(vectors), 147)
        self.assertEqual({r["id"]: (r["lang"], r["source"]) for r in vectors}, native)
        self.assertEqual(len({r["tensorSha256"] for r in vectors}), 147)
        self.assertTrue(
            all(len(bytes.fromhex(r["tensorSha256"])) == 32 for r in vectors)
        )
        self.assertEqual(sum(r["kind"] == "mix" for r in rows), 4)
        super_rows = [r for r in rows if r["kind"] == "preset"]
        self.assertEqual(len(super_rows), 31)
        self.assertEqual({r["source"][0] for r in super_rows}, set(world.STYLES))

    def test_drafts_and_exclusions(self):
        data = report("v9/dictees")
        self.assertEqual(data["drafts"], 32)
        self.assertEqual(len(data["items"]), 32)
        self.assertEqual({row["lang"] for row in data["items"]}, set(world.LANGS))
        rows = report("v9/super")["records"]
        sources = {r["voice"]: r["sha256"] for r in rows}
        for row in data["items"]:
            if row["lang"] != "zh":
                self.assertEqual(row["sha256"], sources[row["voice"]])
            self.assertTrue(row["heard"])
            self.assertEqual(row["reference"], world.LANGS[row["lang"]][2])
            self.assertEqual(
                row["exact"], normalized(row["reference"]) == normalized(row["heard"])
            )
        self.assertEqual(sum(item["exact"] for item in data["items"]), data["exact"])
        self.assertEqual(report("v9/espeak")["excludedFromStudio"], ["ja"])
        self.assertFalse(report("v9/studio")["hardwareVerified"])

    def test_experimental_sdk_calls_reached_all_three_stages(self):
        calls = report("v9/appels")
        self.assertFalse(calls["hardwareVerified"] or calls["semanticsVerified"])
        self.assertEqual([r["lang"] for r in calls["runs"]], ["de", "es"])
        for row in calls["runs"]:
            self.assertFalse(row["failed"])
            self.assertTrue(row["captureConfirmed"] and row["renderConfirmed"])
            self.assertEqual(row["recognized"], row["question"])
            self.assertEqual(row["played"], row["rendered"])
            self.assertGreater(row["played"], 0)
            for name in ("whisper", "qwen", "kitten"):
                self.assertGreater(row["worker"][name], 0)
        mobile = report("v13/modeles-chromium")["runs"]
        self.assertEqual(len(mobile), 2)
        for row in mobile:
            self.assertFalse(row["hardwareVerified"])
            self.assertTrue(row["reportExcludedFromHardware"] and row["cookieRevoked"])

    def test_compare_variants_against_same_16_inputs(self):
        for suffix in ["fin-de-tour", "sans-partiels"]:
            table = compare(
                report("consolidation/conversation"), report("v11/" + suffix)
            )
            self.assertEqual(report("v11/bilan-" + suffix), table)
            self.assertFalse(table["physical"])

    def test_only_confirmed_start_marker_can_be_trimmed(self):
        voice = "kf_kit_de_lena"
        times = np.array([39, 2, 2, 1, 2])
        ids = np.array([0, 5, 4, 10, 0])
        x = np.zeros(sum(times) * 600, dtype=np.float32)
        x[9 * 600 : 27 * 600] = 0.06
        x[39 * 600 :] = 0.25
        frames = kitten._start_frames("mini", voice, times, ids, x)
        self.assertEqual(frames, 39)
        audio, shift = kitten._pcm(x, frames, with_crop=True)
        self.assertGreaterEqual(shift, 27 * 600)
        self.assertLess(shift, 39 * 600)
        self.assertGreaterEqual(len(audio) // 2, 7 * 600)
        self.assertEqual(kitten._start_frames("mini", voice, times + 1, ids, x), 0)
        self.assertEqual(kitten._start_frames("mini", "ff_chloe", times, ids, x), 0)
        self.assertEqual(kitten._start_frames("mini", voice, None, ids, x), 0)
        self.assertEqual(kitten._nano_start(np.full_like(x, 0.05), frames), 0)
