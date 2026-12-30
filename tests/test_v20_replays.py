"""Resynthesis is offline and distinct from browser playback timing."""

import base64
import unittest
from unittest.mock import Mock, patch

from engine.audio import pcm_info
from scripts import atelier_replays


class Listening(unittest.TestCase):
    def row(self, verdict="correct", voice="ff_amelie"):
        return dict(voice=voice, variants=[
            dict(answer="Bonjour", verdict=verdict, onsetMs=823, profile=profile)
            for profile in ("temoin", "direct")
        ])

    def test_same_text_and_voice_only_render_once_without_changing_times(self):
        speak = Mock(return_value=b"\x00\x15" * 24)
        first, second = atelier_replays.render([self.row(), self.row(voice="fm_theo")], speak)
        self.assertEqual(speak.call_count, 2)
        for group in (first, second):
            for item in group["variants"]:
                pcm, rate = pcm_info(base64.b64decode(item["audio"]), 24000)
                self.assertEqual(pcm, speak.return_value)
                self.assertEqual(item["onsetMs"], 823)

    def test_no_partial_or_failed_replays(self):
        speak = Mock()
        result = atelier_replays.render([self.row("failed"), self.row("incomplete")], speak)
        speak.assert_not_called()
        self.assertTrue(all(v["audio"] is None for x in result for v in x["variants"]))

    def test_reject_unexpected_voice_and_bad_audio(self):
        with self.assertRaises(ValueError):
            atelier_replays.render([self.row(voice="unknown")], Mock())
        for data in (b"", b"x"):
            with self.assertRaises(ValueError):
                atelier_replays.render([self.row()], Mock(return_value=data))

    def test_reject_outdated_campaign_before_loading_models(self):
        with patch.object(atelier_replays, "campaign", return_value={"fake": 1}), \
             patch.object(atelier_replays.score_v19, "read", return_value={}):
            with self.assertRaises(ValueError):
                atelier_replays.replays()
