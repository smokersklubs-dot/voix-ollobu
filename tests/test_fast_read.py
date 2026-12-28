"""Small-context ASR can shorten only one bounded class of read-only turns."""

import asyncio
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import numpy as np

from engine.audio import Endpoint
from engine.host import FinalTurn
from engine.kitten import _pcm
from engine.service_intents import consultation
from engine.session import Session
from engine.workspace import Workspace
from tests.test_service import AUDIO, QUIET


class FastReads(unittest.IsolatedAsyncioTestCase):
    def test_exact_queries_only(self):
        for text in [
            "Où est ma commande ?",
            "Ou est ma commande.",
            "Quel est le statut de ma commande ?",
        ]:
            self.assertTrue(consultation(text, "fr"))
        for text in [
            "Où est ma commande 25 ?",
            "Annule ma commande.",
            "Où est ma commande et expédie-la.",
            "Prépare un rappel",
        ]:
            self.assertFalse(consultation(text, "fr"))

    def test_resumption_invalidates_readiness(self):
        vad = Endpoint(True, short_reads=True)
        a = [e for e, _ in vad.feed(AUDIO * 50 + QUIET * 5)]
        self.assertIn("prepare", a)
        vad.read_ready = True
        b = [e for e, _ in vad.feed(AUDIO + QUIET * 19)]
        self.assertIn("resume", b)
        self.assertNotIn("end", b)
        self.assertFalse(vad.read_ready)
        self.assertEqual(list(vad.feed(QUIET * 15))[-1][0], "end")
        self.assertEqual(vad.last_pause, 680)

    def test_detect_boundary_artifacts_without_cutting_consonants(self):
        signal = np.zeros(27000, dtype=np.float32)
        signal[0] = signal[-1] = 0.002
        signal[9900:10500] = 0.01
        signal[10500:15500] = 0.3
        signal[15500:16800] = 0.01
        trimmed = np.frombuffer(_pcm(signal), "<i2")
        self.assertLess(len(trimmed), 11200)
        self.assertEqual(np.count_nonzero(trimmed), 6900)
        self.assertGreaterEqual(np.flatnonzero(trimmed)[0], 1200)
        signal[0] = signal[-1] = 0.06
        self.assertEqual(len(_pcm(signal)), len(signal) * 2)

    async def test_shortcut_rechecks_unrecognized_or_write_requests(self):
        call = object.__new__(Session)
        call.short_reads = True
        call.quick_facts = False
        call.book = None
        call.turn = 9
        call.vad = Endpoint(True, short_reads=True)
        call.vad.speaking = True
        call.prepared = asyncio.current_task()
        call.providers = SimpleNamespace(
            transcribe=AsyncMock(
                side_effect=[
                    ("Prépare un rappel", "fr"),
                    ("Prépare une relance.", "fr"),
                    ("Où est ma commande ?", "fr"),
                ]
            )
        )
        result = await call.prepare(9, bytes(64000), "fr")
        self.assertEqual(result[0][0], "Prépare une relance.")
        self.assertFalse(call.vad.read_ready)
        self.assertFalse(call.providers.transcribe.call_args.kwargs)
        result = await call.prepare(9, bytes(64000), "fr")
        self.assertTrue(call.vad.read_ready)
        self.assertTrue(call.providers.transcribe.call_args.kwargs["short_read"])
        with patch.object(call, "_glossary", return_value={"glossary": "catalogue"}):
            call.providers.transcribe = AsyncMock(return_value=("Test", "fr"))
            await call.prepare(9, bytes(64000), "fr")
            self.assertEqual(
                call.providers.transcribe.call_args.kwargs, {"glossary": "catalogue"}
            )

    async def test_lookup_gets_authorized_reference_only_and_rechecks_after_await(self):
        members = {
            "a": {
                "tenant": "t",
                "order": "f1",
                "bot": "support",
                "status": "packed",
                "role": "reader",
            }
        }
        request = FinalTurn("a", "support", "x", 1, "fr", "Où est ma commande ?")
        desk = Workspace(members, lookup=AsyncMock(return_value="shipped"))
        self.assertEqual(await desk.read(request), "Expédiée.")
        desk.lookup.assert_awaited_once_with("t", "a", "f1")
        desk.lookup = AsyncMock(return_value="Untrusted content")
        with self.assertRaises(LookupError):
            await desk.read(request)

        async def change(*_):
            desk.members["a"] = replace(desk.members["a"], order="f2")
            return "shipped"

        desk.lookup = change
        with self.assertRaises(LookupError):
            await desk.read(request)

    def test_exact_echo_only(self):
        from engine.dialogue import lead_with_result, short_fact

        question = "Quelle est la capitale du Japon ?"
        self.assertTrue(short_fact(question, "fr"))
        self.assertEqual(
            lead_with_result(question, "La capitale du Japon est Tokyo."), "Tokyo."
        )
        self.assertFalse(short_fact("Quel est le prix de ma commande ?", "fr"))
        self.assertFalse(short_fact("Quelle est la capitale de ?", "fr"))
        self.assertFalse(short_fact(question, "en"))
        self.assertFalse(short_fact("Combien font 11 fois 7 et 3 ?", "fr"))
        self.assertEqual(
            lead_with_result("Combien font 11 fois 7 ?", "11 fois 7 est égal à 77."),
            "77.",
        )
        for phrase in (
            "La capitale du Japon est peut-être Tokyo.",
            "La capitale du monde est Tokyo.",
            "La capitale du Japon est Tokyo depuis longtemps.",
        ):
            self.assertEqual(lead_with_result(question, phrase), phrase)
