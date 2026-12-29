"""French decoder projections are turn-local and never authorize host calls."""

import unittest

from engine.local_answers import contextual_request, place_turn, resolve, translation_followup
from engine.qwen import PublicPrefixes, _CALL_HEADER, _EXPLAIN_HEADER, snapshot_enabled
from engine.service_intents import consultation, tracking_question
from tests.test_v11_latency import _Model
from tests.test_v21_call import pair


class SpokenFollowups(unittest.TestCase):
    def test_explicit_correction_is_carried_into_the_next_turn_only_as_a_public_topic(self):
        history = pair("Quelle est la monnaie de la Suisse ?", "Le franc suisse.")
        history += pair("Non, je voulais dire le Canada.", "Le dollar canadien.")
        original = [row.copy() for row in history]
        text, view = place_turn("Quelle langue parle-t-on là-bas ?", history)
        self.assertEqual(view[2]["content"], "Quelle est la monnaie du Canada ?")
        self.assertIn("anglais", resolve(text, view)[1])
        self.assertEqual(history, original)
        follow, _ = place_turn("Et pour l’Autriche ?", history)
        self.assertEqual(follow, "Quelle est la monnaie de l’Autriche ?")

    def test_no_guess_on_stale_ambiguous_or_incomplete_context(self):
        history = pair("Quelle est la superficie du Maroc ?", "Une superficie.")
        q = "Et pour la Pologne ?"
        for context in ([], history[:1], history + pair("Autre chose ?", "Oui."),
                        history + pair("Supprime la demande du Japon.", "OK")):
            self.assertEqual(place_turn(q, context)[0], q)
        for text in ("Et pour le client ?", "Et pour le Pérou et le Canada ?",
                     "Non, je voulais dire la France, envoie le devis."):
            self.assertEqual(place_turn(text, history)[0], text)

    def test_adjacent_words_only_after_known_place(self):
        h = pair("Quelle est la capitale du Maroc ?", "Rabat.")
        for raw, clean in (("festivalocal", "festival local"), ("v ille", None),
                           ("desserttypique", "dessert typique"), ("villelocale", "ville locale")):
            q = f"Cite un {raw}."
            result = contextual_request(q, h)
            if clean:
                self.assertIn(clean + " (Maroc)", result)
            else:
                self.assertIsNone(result)
            self.assertIsNone(contextual_request(q, []))
            self.assertIsNone(contextual_request(q + " Et partage.", h))

    def test_translate_again_keeps_original_phrase_never_assistant_prose(self):
        h = pair("Traduis Bonne journée en anglais ?", "Secret")
        h += pair("Et en allemand ?", "Autre réponse")
        self.assertEqual(translation_followup("Et en espagnol ?", h),
                         "Traduis « Bonne journée » en espagnol.")
        for context in ([], h[:-1], h + pair("Change de sujet.", "Oui."),
                        pair("Traduis ensuite, puis confirme en anglais.", "Oui.")):
            self.assertIsNone(translation_followup("Et en japonais ?", context))
        self.assertIsNone(translation_followup("Et en France ?", h))
        self.assertIsNone(translation_followup("Et en chinois puis envoie ?", h))

    def test_tracking_fallback_does_not_authorize_host(self):
        for text in ("Quand va arriver mon colis ?", "Tu sais où est ma commande n° 123 ?",
                     "Mon envoi est-il en retard ?", "Ma livraison arrive quand ?"):
            self.assertTrue(tracking_question(text), text)
            self.assertFalse(consultation(text, "fr"))
        for text in ("Annule ma livraison.", "Mon colis est où et combien coûte-t-il ?",
                     "Mon envoi est-il parti ? Confirme le paiement."):
            self.assertFalse(tracking_question(text))

    def test_header_switch_never_includes_call_history_and_respects_opt_out(self):
        self.assertTrue(snapshot_enabled("stock", True))
        self.assertFalse(snapshot_enabled("stock", False))
        self.assertFalse(snapshot_enabled("0", True))
        model = _Model()
        cache = PublicPrefixes(model, model, conversation=True)
        for header in (_CALL_HEADER, _EXPLAIN_HEADER, _CALL_HEADER):
            model.eval(b"prior private turn")
            self.assertTrue(cache.restore(model, header + "other caller"))
            self.assertEqual(model.sequence, header.encode())


class LocalPromptRouting(unittest.IsolatedAsyncioTestCase):
    async def test_real_router_matches_draft_preserves_persona_and_uses_one_place(self):
        import os
        from unittest.mock import patch
        from engine.dialogue import CALL_FR, EXPLAIN_FR
        from engine.providers import Providers

        url = "http://127.0.0.1:8766"
        self.enterContext(patch.dict(os.environ, {
            "VOICE_LLM_URL": url, "VOICE_STT_URL": url, "VOICE_LOW_LATENCY": "1",
            "VOICE_QWEN_PROFILE": "qwen3:1.7b", "VOICE_V21_CALL": "1",
        }, clear=True))
        service = Providers()

        async def capture(payload, draft):
            yield payload["messages"]

        service._local_answer = capture

        async def request(text, history, **options):
            return [x async for x in service.answer(text, "fr", history, **options)][0]

        history = pair("Quelle est la capitale du Maroc ?", "Rabat.")
        q = "Et pour la Pologne ?"
        result = await request(q, history)
        self.assertEqual(result, await request(q, history, draft=True))
        self.assertEqual(result, [{"role": "system", "content": EXPLAIN_FR},
                                  {"role": "user", "content": "Quelle est la capitale de la Pologne ?"}])
        self.assertEqual((await request(q, history, style="calm"))[1:-1], history)
        self.assertEqual((await request("Donne une idée de décoration.", []))[0]["content"], CALL_FR)
        history = pair("Traduis Bonne année en italien.", "Buon anno.")
        result = await request("Et en allemand ?", history)
        self.assertEqual(result[1:], [{"role": "user", "content": "Traduis « Bonne année » en allemand."}])
