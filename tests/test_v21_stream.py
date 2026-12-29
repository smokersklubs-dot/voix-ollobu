"""First complete answer and topic continuity on an interrupted call."""

import asyncio
from types import SimpleNamespace
import unittest

from engine.dialogue import Delivery
from engine.providers import sentences, short_answer_end
from engine.session import Session


class Stream(unittest.IsolatedAsyncioTestCase):
    async def test_complete_word_need_not_wait_for_decoder_eof(self):
        resume = asyncio.Event()

        async def chunks():
            yield "  Lis"
            yield "bonne."
            await resume.wait()
            yield " Au Portugal."

        stream = sentences(chunks(), live=True, quick_end=True,
                           question="Quelle est la capitale du Portugal ?")
        self.assertEqual(await asyncio.wait_for(anext(stream), 1), "Lisbonne.")
        resume.set()
        self.assertEqual([s async for s in stream], ["Au Portugal."])

    async def test_preserve_unfinished_stream_failure(self):
        async def chunks():
            yield "Bruxelles."
            raise RuntimeError("interrupted")

        stream = sentences(chunks(), live=True, quick_end=True,
                           question="Et celle de la Belgique ?")
        self.assertEqual(await anext(stream), "Bruxelles.")
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            await anext(stream)

    def test_no_premature_cut(self):
        question = "Quelle est la valeur approximative ?"
        for fragment in ("", "4.", "12.5.", "U.S.", "Mme.", "Voir www.", "« Lyon.",
                         "Voici https://exemple.", "M. Dupont.", "Texte sans point",
                         "MÉTÉO.", "Prof.", "Environ 65.", "Non, merci.", "...."):
            self.assertFalse(short_answer_end(question, fragment), fragment)
        for query in ("Quelle est son adresse ?", "Quel est le prix ?", "Envoie un texte.",
                      "Quel est le site du musée ?", "Quelle est la version actuelle ?"):
            self.assertFalse(short_answer_end(query, "Exemple."), query)


class Topic(unittest.TestCase):
    def setUp(self):
        call = self.call = Session.__new__(Session)
        call.providers = SimpleNamespace(conversation=True, local_tools=True)
        call.mode, call.host, call.snapshot = "call", None, None
        call.vad = SimpleNamespace(accelerate=True)
        call.history = [{"role": "user", "content": "Quelle est la monnaie du Japon ?"},
                        {"role": "assistant", "content": "Le yen."}]
        call.unclear_topic = True

    def test_topic_restored_only_by_audible_answer(self):
        call = self.call
        self.assertEqual(call.dialogue_history(), [])
        self.assertEqual(call.read_only("Et celle du Pérou ?", "fr")[0], "clarification")
        self.assertEqual(call.read_only("Combien font 2 fois 9 ?", "fr"), ("arithmetic", "18."))
        for played in (False, True):
            call.delivery = Delivery("Quelle est la capitale de la Chine ?")
            call.delivery.seal("Pékin.", 1)
            if played:
                call.delivery.begin(1)
                call.delivery.finish(1)
            call.commit_heard()
            if not played:
                self.assertEqual(call.dialogue_history(), [])
                self.assertEqual(call.history[-1]["content"], "Le yen.")
        self.assertEqual(len(call.dialogue_history()), 2)
        self.assertIn("Pékin", call.dialogue_history()[-1]["content"])
        self.assertFalse(call.unclear_topic)

    def test_legacy_history_unchanged(self):
        self.call.providers.conversation = False
        self.assertEqual(self.call.dialogue_history(), self.call.history)
        self.assertIsNot(self.call.dialogue_history(), self.call.history)
