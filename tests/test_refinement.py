"""Model-free coverage of local second-pass ASR and cancellation boundaries."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from engine.dialogue import Delivery, input_echo
from engine.glossary import PACKAGING
from engine.inference import Models, create
from engine.providers import Providers, sentences
from engine.session import Session


class Refinement(unittest.IsolatedAsyncioTestCase):
    def test_an_unclear_turn_cannot_reuse_a_stale_territory(self):
        session = Session.__new__(Session)
        session.history = [
            {"role": "user", "content": "Quelle est la capitale du Japon ?"},
            {"role": "assistant", "content": "Tokyo."},
        ]
        session.mode = "call"
        session.providers = SimpleNamespace(local_tools=True)
        session.vad = SimpleNamespace(accelerate=True)
        session.host = session.snapshot = None
        session.unclear_topic = True
        question = "Quelle langue parle-t-on dans ce pays ?"
        self.assertEqual(session.read_only(question, "fr")[0], "clarification")
        session.delivery = Delivery("Quelle est la capitale de la Chine ?")
        session.delivery.seal("Pékin.", 1)
        session.commit_heard()
        self.assertTrue(session.unclear_topic)
        session.delivery = Delivery("Quelle est la capitale de la France ?")
        session.delivery.seal("Paris.", 1)
        session.delivery.begin(1)
        session.delivery.finish(1)
        session.commit_heard()
        self.assertFalse(session.unclear_topic)
        self.assertIn("français", session.read_only(question, "fr")[1])
        session.host = object()
        self.assertIsNone(session.read_only(question, "fr"))

    def test_only_short_french_second_pass_reduces_the_window(self):
        seen = []

        def decode(_data, **kwargs):
            seen.append(kwargs["audio_ctx"])
            return [SimpleNamespace(text="ok")]

        model = Models()
        self.addCleanup(lambda: [p.shutdown() for p in model.pools.values()])
        model.fr_asr = SimpleNamespace(transcribe=decode, _params=SimpleNamespace())
        with patch.dict(os.environ, WHISPER_FR_SMALL="1"):
            for length in (25600, 33600, 33601, 40960, 40961, 54000):
                model.decode(bytes(2 * length), "fr", refine=True)
            model.decode(bytes(64000), "fr", glossary=PACKAGING, refine=True)
            model.decode(bytes(64000), "fr")
        self.assertEqual(seen, [128, 128, 160, 160, 192, 192, 192, 192])

    def test_a_loop_restores_the_original_window_only_once(self):
        seen = []

        def decode(_data, **opts):
            seen.append(opts["audio_ctx"])
            return [SimpleNamespace(text="aide " * 12 if len(seen) == 1 else "Mars")]

        model = Models()
        self.addCleanup(lambda: [p.shutdown() for p in model.pools.values()])
        model.fr_asr = SimpleNamespace(transcribe=decode)
        with patch.dict(os.environ, WHISPER_FR_SMALL="1"):
            self.assertEqual(model.decode(bytes(64000), "fr", refine=True), "Mars")
        self.assertEqual(seen, [128, 192])

    async def test_cause_starts_with_new_content_across_tokens(self):
        async def chunks():
            for chunk in (
                "Les routes sont fermées ca",
                "r la neige tombe",
                " depuis hier.",
            ):
                yield chunk

        enabled = sentences(
            chunks(), live=True, question="Pourquoi les routes sont fermées ?"
        )
        self.assertEqual(
            [x async for x in enabled], ["Car la neige tombe depuis hier."]
        )
        disabled = sentences(
            chunks(), live=True, question="Pourquoi les routes sont bloquées ?"
        )
        self.assertEqual(
            " ".join([x async for x in disabled]),
            "Les routes sont fermées car la neige tombe depuis hier.",
        )

    def test_repeated_input_is_not_a_useful_answer(self):
        self.assertTrue(input_echo("C'est un exemple.", "C’est un exemple !"))
        for text in (
            "Bonjour",
            "Répète la dernière phrase.",
            "Dis la même phrase.",
            "Épelle ce terme.",
        ):
            self.assertFalse(input_echo(text, text))

    async def test_retry_uses_the_same_signal_and_perf_includes_both_passes(self):
        self.enterContext(
            patch.dict(
                os.environ, MODEL_WARMUP="0", VOICE_QWEN="0", VOICE_LOW_LATENCY="1"
            )
        )
        client = TestClient(TestServer(create()))
        self.addAsyncCleanup(client.close)
        await client.start_server()
        url = str(client.make_url("/")).rstrip("/")
        os.environ.update(VOICE_STT_URL=url, VOICE_LLM_URL=url, VOICE_QWEN="1")
        provider = Providers()
        self.assertTrue(provider.low_latency)
        calls = []

        def decode(raw, lang, detect, preview, **kw):
            calls.append((raw, kw))
            if kw.get("conversational"):
                return {"refine": True, "text": "", "language": lang}
            return {"text": "Autre chose", "language": lang, "uncertain": True}

        with patch.object(Models, "decode", side_effect=decode):
            pcm = bytes(64000)
            result = await provider.transcribe(pcm, "fr", conversational=True)
            self.assertTrue(result.uncertain)
            self.assertFalse(result.local_draft)
            self.assertEqual(result, ("Autre chose.", "fr"))
            self.assertEqual(
                calls, [(pcm, {"conversational": True}), (pcm, {"refine": True})]
            )
            await provider.transcribe(pcm, "fr", glossary=PACKAGING, refine=True)
            self.assertEqual(calls[-1][1], {"glossary": PACKAGING})
            await provider.transcribe(pcm, "fr", preview=True, refine=True)
            self.assertEqual(calls[-1][1], {})
