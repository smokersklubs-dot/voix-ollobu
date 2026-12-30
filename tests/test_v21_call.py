"""Contract for the optional French conversation path."""

import os
import unittest
from unittest.mock import patch

from engine.audio import Endpoint
from engine.dialogue import CALL_FR
from engine.inference import Models
from engine.local_answers import contextual_request
from engine.providers import Providers
from engine.qwen import _CALL_HEADER, direct_header
from tests.test_v11_latency import _Model
from tests.test_v20_direct import request


def pair(user, answer):
    return [{"role": "user", "content": user}, {"role": "assistant", "content": answer}]


class Context(unittest.TestCase):
    def test_only_heard_pairs_and_public_names(self):
        history = pair("Quelle est la capitale de la Grèce ?", "Athènes.")
        prompt = "Suggère une recette locale."
        self.assertIn("Grèce", contextual_request(prompt, history))
        history += pair("Et celle du Pérou ?", "Lima.")
        history += pair("Quelle langue parle-t-on là-bas ?", "Pourquoi pas la Chine ?")
        self.assertEqual(contextual_request(prompt, history), "Suggère une recette locale (Pérou) ?")
        self.assertFalse(contextual_request(prompt, history[:-1]))
        self.assertFalse(contextual_request(prompt, history + pair("Il pleut ?", "Oui.")))
        self.assertFalse(contextual_request(prompt, history + pair("Il pleut ?", "")))
        self.assertFalse(contextual_request(prompt, pair("Quelle est la capitale du Test ?", "Canada.")))
        self.assertFalse(contextual_request("Propose un plat local sans lait.", history))
        self.assertFalse(contextual_request("Compare deux plats locaux.", history))

    def test_prefix_stops_before_first_user_token(self):
        model = _Model()
        secret = request("Discussion privée", CALL_FR).encode()
        model.input_ids[:len(secret)] = list(secret)
        model.n_tokens = len(secret)
        direct_header(model, request("Autre compte", CALL_FR))
        self.assertEqual(bytes(model.input_ids[:model.n_tokens]), _CALL_HEADER.encode())
        direct_header(model, request("Autre compte"))
        self.assertEqual(model.n_tokens, 0)

    def test_confidence_guard(self):
        m = Models()
        self.addCleanup(lambda: [p.shutdown() for p in m.pools.values()])
        m.asr = m.fr_asr = object()

        def run():
            return m.decode(bytes(64000), "fr", with_language=True, conversational=True)

        with patch.dict(os.environ, {"VOICE_V21_CALL": "1"}, clear=True), \
                patch("engine.inference.whisper_text") as read, \
                patch("engine.inference.whisper_probabilities", return_value=[0.7] * 6) as scores:
            self.assertTrue(Endpoint().fast_turns)
            for phrase in ("Supprime mon compte immédiatement.", "Donne le prix de la boîte.",
                           "Explique la TVA de 3 euros.", "Donne la clé et"):
                read.return_value = phrase
                self.assertTrue(run()["refine"])
            read.return_value = "Donne une idée de décoration."
            self.assertEqual(run()["text"], read.return_value)
            scores.return_value = [0.71] * 5 + [0.15]
            self.assertTrue(run()["refine"])
            with patch.dict(os.environ, VOICE_V21_CALL="0"):
                scores.return_value = [0.7] * 6
                self.assertTrue(run()["refine"])
                self.assertFalse(Endpoint().fast_turns)


class Routing(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {
            "VOICE_LLM_URL": "http://127.0.0.1:8766",
            "VOICE_STT_URL": "http://127.0.0.1:8766",
            "VOICE_LOW_LATENCY": "1", "VOICE_QWEN_PROFILE": "qwen3:1.7b",
            "VOICE_V21_CALL": "1",
        }, clear=True))

    async def route(self, text="Donne une idée de décoration.", lang="fr", history=None, **kw):
        engine = Providers()

        async def local(payload, draft):
            yield payload["messages"]

        engine._local_answer = local
        return [message async for message in engine.answer(text, lang, history or [], **kw)][0]

    async def test_keep_full_instructions_for_practical_advice(self):
        from engine.dialogue import instruction

        for text in ("Comment protéger une bouteille ?", "Comment choisir une enveloppe ?",
                     "Comment envoyer un message ?", "Comment payer ma facture ?",
                     "Comment calculer le prix ?", "Comment choisir et fixer une boîte ?"):
            self.assertEqual((await self.route(text))[0]["content"], instruction("fr", "neutral"))
            self.assertEqual(await self.route(text), await self.route(text, draft=True))

    async def test_safe_turn_only_and_no_memory_mutation(self):
        topic = pair("Quelle est la capitale du Canada ?", "Ottawa.")
        before = [m.copy() for m in topic]
        example = await self.route("Propose une ville de ce pays.", history=topic)
        self.assertEqual(example[0]["content"], CALL_FR)
        self.assertIn("Canada", example[-1]["content"])
        self.assertEqual(len(example), 2)
        self.assertEqual(topic, before)
        self.assertEqual(await self.route(), await self.route(draft=True))
        self.assertEqual((await self.route())[0]["content"], CALL_FR)
        for kwargs in ({"history": topic}, {"style": "calm"}, {"lang": "en"},
                       {"text": "Donne le prix actualisé."}, {"text": "Envoie un message."}):
            self.assertNotEqual((await self.route(**kwargs))[0]["content"], CALL_FR)
        for kwargs in ({"VOICE_V21_CALL": "0"}, {"VOICE_LOW_LATENCY": "0"},
                       {"VOICE_QWEN_PROFILE": "qwen3:0.6b"}):
            with patch.dict(os.environ, **kwargs):
                self.assertNotEqual((await self.route())[0]["content"], CALL_FR)


class OrderTracking(unittest.TestCase):
    def test_not_connected(self):
        from types import SimpleNamespace
        from engine.session import Session
        from engine.service_intents import tracking_question

        stub = SimpleNamespace(
            vad=SimpleNamespace(accelerate=True), mode="call", host=None, snapshot=None,
            providers=SimpleNamespace(local_tools=True, conversation=True),
            unclear_topic=False, history=[],
        )
        for phrase in ("Où en est ma commande ?", "Ma commande est-elle partie ?",
                       "Mon colis a-t-il été expédié ?", "Où est ma livraison ?"):
            self.assertTrue(tracking_question(phrase))
            self.assertEqual(Session.read_only(stub, phrase, "fr")[0], "clarification")
        for phrase in ("Supprime ma commande.", "Explique le suivi.", "Ma commande est urgente."):
            self.assertFalse(tracking_question(phrase))
        for field in ("host", "snapshot"):
            with patch.object(stub, field, object()):
                self.assertIsNone(Session.read_only(stub, "Où est ma commande ?", "fr"))
        stub.providers.conversation = False
        self.assertIsNone(Session.read_only(stub, "Où est ma commande ?", "fr"))


class PlaceContext(unittest.TestCase):
    def test_silent_final_e_requires_public_country_and_preserves_input(self):
        from engine.local_answers import place_turn, resolve

        h = pair("Quelle est la capital du Brésil ?", "Brasilia.")
        h += pair("Et celle de la Suède ?", "Stockholm.")
        s, history = place_turn("Quelle langue parle-t-on dans ce pays ?", h)
        self.assertIn("suédois", resolve(s, history)[1])
        self.assertIn("capital du", h[0]["content"])
        self.assertIn("capitale du", history[0]["content"])
        for request_ in ("Quel est le capital du Brésil ?", "Quelle est la capital de mon entreprise ?",
                         "Quelle est la capital du Brésil et du Canada ?"):
            self.assertEqual(place_turn(request_, [])[0], request_)


class Warmup(unittest.TestCase):
    def test_optional_snapshot_has_no_turns(self):
        from engine.qwen import PublicPrefixes

        model = _Model()
        cache = PublicPrefixes(model, model, conversation=True)
        self.assertIn(_CALL_HEADER, cache.cache)
        for previous in ("Premier appel", "Second appel"):
            model.eval(previous.encode())
            self.assertTrue(cache.restore(model, request("Suivant", CALL_FR)))
            self.assertEqual(model.sequence, _CALL_HEADER.encode())
        self.assertFalse(cache.restore(model, request("Suivant", "Instruction privée")))
