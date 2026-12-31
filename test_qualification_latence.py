"""Regression tests for the native latency report. No model or external calls."""
import unittest
from unittest.mock import patch
from latence import mesurer, rapport_latence


class QualificationTests(unittest.TestCase):
    def test_partial_failures_cannot_pass_even_with_low_success_latency(self):
        calls = {}
        def call(component, config):
            calls[component] = calls.get(component, 0) + 1
            if component == "cerveau" and calls[component] == 1:
                raise TimeoutError("synthetic failure")
        with patch("latence._appel_reel", side_effect=call):
            result = mesurer(repetitions=3, simulation=False, budget_s=10)
        self.assertEqual(result["composants"]["cerveau"]["nombre"], 2)
        self.assertEqual(result["composants"]["cerveau"]["echecs"], 1)
        self.assertFalse(result["budget_respecte"])
        self.assertFalse(result["qualification_conversation"])

    def test_successful_separate_probes_are_still_not_conversation_proof(self):
        with patch("latence._appel_reel"):
            result = mesurer(repetitions=2, simulation=False, budget_s=10)
        self.assertTrue(result["budget_respecte"])
        self.assertFalse(result["qualification_conversation"])
        self.assertEqual(result["nature_mesure"], "estimation_maillons_separes")
        self.assertIn("Estimation par maillons séparés", rapport_latence(result))

    def test_simulation_is_not_conversation_proof(self):
        self.assertFalse(mesurer(simulation=True)["qualification_conversation"])

    def test_invalid_campaign_inputs_are_rejected(self):
        for kwargs in ({"budget_s": float("nan")}, {"budget_s": -1},
                       {"repetitions": True}, {"repetitions": 1.5},
                       {"composants": ["cerveau", "cerveau"]}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                mesurer(**kwargs)


if __name__ == "__main__":
    unittest.main()
