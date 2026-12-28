"""Reprise de parole et limites du profil conversationnel français."""

import asyncio
import os
import unittest
from unittest.mock import patch

from engine.anticipation import clear_question
from engine.audio import Endpoint
from engine.dialogue import VOICE_BRIEF, brief_request
from engine.providers import Providers
from tests import test_anticipation as calls
from tests.test_service import AUDIO, QUIET


class ShortTurns(unittest.TestCase):
    def test_only_a_complete_unambiguous_question(self):
        self.assertTrue(clear_question("Quelle est ta saison préférée ?", [], short=False))
        for text in (
            "Quelle saison ?", "Quel est le ?", "Quel est le prix de 200 boîtes ?",
            "Quel est le choix ou alors ?", "Euh quelle saison préfères-tu ?",
            "Quelle saison préfères-tu, en France ?", "Quelle saison préfères-tu.",
            "Et maintenant ?", "Où sont-elles ? Pourquoi ?",
        ):
            self.assertFalse(clear_question(text, [], short=False), text)

    def test_short_turn_needs_a_matching_heard_subject(self):
        context = [
            {"role": "user", "content": "Quelle est la capitale du Portugal ?"},
            {"role": "assistant", "content": "Lisbonne."},
        ]
        text = "Et celle de la Suède ?"
        self.assertTrue(clear_question(text, context, short=True))
        self.assertFalse(clear_question(text, [], short=True))
        self.assertFalse(clear_question("Et celui du Japon ?", context, short=True))
        self.assertFalse(clear_question("Quelle est ta saison préférée ?", context, short=True))

    def test_guardrails_for_open_questions(self):
        for text in ("Propose une sortie en famille.", "Que signifie le mot rainure ?",
                     "Quel est le pluriel de cheval ?", "Nomme une plante vivace."):
            self.assertTrue(brief_request(text), text)
        for text in ("Explique-moi la gravité.", "Donne une traduction de bonjour.",
                     "Je souhaite une commande de carton.", "Je voudrais un devis.",
                     "Quel est le prix de ce livre ?", "Propose " + "x" * 180):
            self.assertFalse(brief_request(text), text)

    @staticmethod
    def events(vad, block):
        return [event for event, _ in vad.feed(block)]

    @patch.dict(os.environ, {"VOICE_V19_TURN": "1"}, clear=True)
    def test_silence_is_bounded_and_only_after_private_check(self):
        for ready, live, frames, last in (
            (True, True, 70, 18), (True, True, 50, 26),
            (False, True, 70, 25), (True, False, 70, 25),
        ):
            vad = Endpoint(early=True)
            vad.accelerate = live
            self.assertIn("prepare", self.events(vad, AUDIO * frames + QUIET * 8))
            vad.question_ready = ready
            self.assertNotIn("end", self.events(vad, QUIET * (last - 9)))
            self.assertEqual(self.events(vad, QUIET), ["end"])
            self.events(vad, AUDIO * 6)
            self.assertFalse(vad.question_ready)

    @patch.dict(os.environ, {"VOICE_V19_TURN": "1"})
    def test_soft_tail_revokes_early_end(self):
        vad = Endpoint(early=True)
        vad.accelerate = True
        self.events(vad, AUDIO * 64 + QUIET * 4)
        vad.question_ready = True
        self.assertIn("resume", self.events(vad, bytes([175, 0, 81, 255]) * 160))
        self.assertFalse(vad.question_ready)
        self.assertNotIn("end", self.events(vad, QUIET * 14))


class LocalDialogue(unittest.IsolatedAsyncioTestCase):
    async def test_only_french_neutral_standalone_local_model_is_changed(self):
        worker = "http://127.0.0.1:8766"
        self.enterContext(patch.dict(os.environ, {
            "VOICE_LLM_URL": worker, "VOICE_STT_URL": worker, "VOICE_LOW_LATENCY": "1",
            "VOICE_QWEN_PROFILE": "qwen3:1.7b", "VOICE_V19_DIALOGUE": "1",
        }, clear=True))

        async def instruction(lang="fr", style="neutral", history=None):
            service = Providers()
            async def local(payload, draft):
                yield payload["messages"][0]["content"]
            service._local_answer = local
            stream = service.answer("Propose un titre.", lang, history or [], style=style)
            return "".join([piece async for piece in stream])

        self.assertEqual(await instruction(), VOICE_BRIEF)
        self.assertNotEqual(await instruction("en"), VOICE_BRIEF)
        self.assertNotEqual(await instruction(style="warm"), VOICE_BRIEF)
        self.assertNotEqual(await instruction(history=[{"role":"user","content":"Parlons."}]), VOICE_BRIEF)
        for key, value in (("VOICE_LOW_LATENCY", "0"), ("VOICE_V19_DIALOGUE", "0"),
                           ("VOICE_QWEN_PROFILE", "qwen3:0.6b"), ("VOICE_MODEL", "custom"),
                           ("VOICE_LLM_URL", "http://127.0.0.1:9999")):
            with patch.dict(os.environ, {key: value}):
                self.assertNotEqual(await instruction(), VOICE_BRIEF)


class CancelBeforeDeadline(unittest.IsolatedAsyncioTestCase):
    start = calls.Overlap.start
    auth = calls.Overlap.auth
    ticket = calls.Overlap.ticket
    put = calls.Overlap.put
    collect = calls.Overlap.collect
    open = calls.Overlap.open

    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, VOICE_V19_TURN="1"))
        await calls.Overlap.asyncSetUp(self)
        self.input = "Quelle est ta saison préférée ?"

    async def test_cancel_during_tentative_silence_drops_old_text(self):
        self.wait = True
        ws = await self.open()
        await self.put(ws, AUDIO * 65 + QUIET * 5)
        await asyncio.wait_for(self.entered.wait(), 1)
        await self.put(ws, QUIET * 12)
        self.assertFalse(self.called)
        self.input = "Attends."
        await self.put(ws, AUDIO * 10 + QUIET * 28)
        await asyncio.wait_for(self.stopped.wait(), 1)
        events = await self.collect(ws, "control")
        self.assertEqual([e["text"] for e in events if e["type"] == "final"], [self.input])
        self.assertFalse(any(e["type"] in ("reply", "audio") for e in events))
        await ws.close()

    async def test_long_clear_question_asserts_360_ms_deadline(self):
        ws = await self.open()
        await self.put(ws, AUDIO * 65 + QUIET * 5)
        await asyncio.wait_for(self.entered.wait(), 1)
        await self.put(ws, QUIET * 13)
        events = await self.collect(ws, "drained")
        end = next(e for e in events if e["type"] == "vad" and not e["speaking"])
        self.assertEqual(end["pauseMs"], 360)
        self.assertEqual(len([e for e in events if e["type"] == "reply"]), 1)
        await ws.close()
