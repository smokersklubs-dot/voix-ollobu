"""French inflection errors must not send a clear public question to Qwen."""
import unittest
from engine.local_answers import resolve, asks_about_last_place, contextual_request


class SpeechInflection(unittest.TestCase):
    def test_language_inversion_with_plural_asr(self):
        for nation, capital, language in (
            ("Belgique", "Bruxelles", "néerlandais"),
            ("Suède", "Stockholm", "suédois"),
        ):
            history = [{"role": "user", "content": f"Quelle est la capitale de la {nation} ?"},
                       {"role": "assistant", "content": capital + "."}]
            for query in ("Quelles langues parlent-on dans ce pays ?",
                          "Quelles langues parle-t-on dans ce pays ?"):
                self.assertTrue(asks_about_last_place(query))
                source, reply = resolve(query, history)
                self.assertEqual(source, "cldr")
                self.assertIn(language, reply)
                self.assertIn(nation, reply)
                self.assertIsNone(resolve(query, []))
                self.assertIn(nation, contextual_request("Propose un plat typique.",
                    history + [{"role": "user", "content": query},
                               {"role": "assistant", "content": reply}]))

    def test_no_guessing_or_partial_match(self):
        history = [{"role": "user", "content": "Quelle est la capitale de la Belgique ?"},
                   {"role": "assistant", "content": "Bruxelles."}]
        for query in ("Quelles langues parlent-on dans ce pays et au Maroc ?",
                      "Quelles langues parlent-on dans mon entreprise ?",
                      "Quelles langues parlent-on dans ce pays sans apprendre ?"):
            self.assertIsNone(resolve(query, history))
