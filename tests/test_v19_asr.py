"""Model-free coverage of V19's optional short, isolated French speech path."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from engine.glossary import PACKAGING
from engine.inference import Models, balanced_turn


class BalancedAsr(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                {"VOICE_V19_ASR": "1", "WHISPER_FR_SMALL": "1"},
                clear=True,
            )
        )
        self.model = Models()
        self.addCleanup(lambda: [p.shutdown() for p in self.model.pools.values()])
        self.base = self.model.asr = object()
        self.small = self.model.fr_asr = object()
        self.phrase = "Indique le chemin du retour."
        self.read = self.enterContext(
            patch("engine.inference.whisper_text", return_value=self.phrase)
        )
        self.scores = self.enterContext(
            patch("engine.inference.whisper_probabilities", return_value=[0.7] * 5)
        )

    def recognize(self, samples=32000, **kw):
        return self.model.decode(
            bytes(2 * samples), "fr", with_language=True, conversational=True, **kw
        )

    def test_flag_is_opt_in_and_does_not_replace_text(self):
        for flag in ("0", "true", ""):
            with patch.dict(os.environ, VOICE_V19_ASR=flag):
                self.assertTrue(self.recognize()["refine"])
        self.assertEqual(
            self.recognize(),
            {"text": self.phrase, "language": "fr", "draft": "qwen-local-v1"},
        )
        self.assertIs(self.read.call_args.args[0], self.base)

    def test_minimum_token_and_word_counts_and_window(self):
        self.assertIn("draft", self.recognize(40960))
        self.assertTrue(self.recognize(40961)["refine"])
        self.assertFalse(balanced_turn(self.phrase, [0.7] * 3, 32000))
        self.assertFalse(balanced_turn("Prépare la suite !", [0.7] * 5, 32000))
        self.assertFalse(balanced_turn(self.phrase, [0.67] * 6, 32000))
        self.assertFalse(balanced_turn(self.phrase, [0.34] + [0.78] * 5, 32000))
        self.assertTrue(balanced_turn(self.phrase, [0.35] + [0.78] * 5, 32000))

    def test_uncertain_tokens_numbers_and_bad_decodes_still_refine(self):
        for phrase in ("", "Donne le prix de 75 pièces", "J’ai dit ３ cartons",
                       "[bruit] Explique la phrase entière", "♪ " + self.phrase):
            self.read.return_value = phrase
            self.assertTrue(self.recognize()["refine"])
        self.read.return_value = self.phrase
        for probs in ([], [0.7] * 4 + [float("nan")], [0.34] + [0.78] * 5):
            self.scores.return_value = probs
            self.assertTrue(self.recognize()["refine"])

    def test_no_change_to_preview_dictation_other_languages_and_glossary(self):
        for options in ({"preview": True}, {"glossary": PACKAGING}):
            self.assertEqual(self.recognize(**options), {"text": self.phrase, "language": "fr"})
        for lang in ("fr", "en", "zh"):
            self.model.decode(bytes(64000), lang, with_language=True)
        for lang in ("en", "zh"):
            self.model.decode(bytes(64000), lang, with_language=True, conversational=True)
        self.scores.assert_not_called()

    def test_context_and_retry_once_without_rerecording_or_prompt(self):
        self.read.side_effect = ["[parasite]", self.phrase]
        result = self.model.decode(bytes(64000), "fr", refine=True)
        self.assertEqual(result, self.phrase)
        first, retry = [c.args for c in self.read.call_args_list]
        self.assertIs(first[0], self.small)
        self.assertIs(retry[0], self.small)
        self.assertEqual(first[3:], (160, ""))
        self.assertEqual(retry[3:], (192, ""))
        self.assertTrue((first[1] == retry[1]).all())
        self.read.side_effect = None
        with patch.dict(os.environ, VOICE_V19_ASR="0"):
            self.model.decode(bytes(64000), "fr", refine=True)
            self.assertEqual(self.read.call_args.args[3], 128)
