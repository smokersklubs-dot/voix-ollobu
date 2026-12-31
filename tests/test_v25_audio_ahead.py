"""Behavioral tests only: no physical GPU or latency measurement."""
import asyncio
import contextlib
import os
import unittest
from collections import OrderedDict
from types import SimpleNamespace
from unittest.mock import patch

from engine.anticipation import Draft
from engine.audio_ahead import AudioAhead, prefer_ahead
from engine.providers import sentences
from engine.session import Session


def clauses(tokens):
    return sentences(tokens, live=True, quick_end=True,
                     question="Quelle est la capitale du Portugal ?")


async def values(*items):
    for item in items:
        if isinstance(item, Exception):
            raise item
        yield item


async def collect(stream):
    async with contextlib.aclosing(stream):
        return [v async for v in stream]


class Ahead(unittest.IsolatedAsyncioTestCase):
    async def create(self, source, key="Lisbonne."):
        prepared = asyncio.Event()
        async def audio():
            prepared.set()
            async with contextlib.aclosing(source) as stream:
                async for block in stream:
                    yield block
        ahead = AudioAhead(clauses, lambda part: (part, audio()))
        draft = Draft(1, "Quelle est la capitale du Portugal ?", "fr",
                      values("Lisbonne.", " Au Portugal."), audio=ahead)
        self.addAsyncCleanup(self.cleanup, draft, ahead)
        await asyncio.wait_for(prepared.wait(), 1)
        self.assertEqual(ahead.key, key)
        return draft, ahead

    async def cleanup(self, draft, ahead):
        draft.cancel()
        await asyncio.gather(draft.task, ahead.task, return_exceptions=True)

    async def test_prepared_before_final_consumer_and_reused_once(self):
        draft, ahead = await self.create(values(b"one", b"two"))
        self.assertGreater(ahead.audio.qsize(), 0)
        self.assertEqual(await collect(draft.read(lambda: values("fallback"))),
                         ["Lisbonne.", " Au Portugal."])
        used = []
        output = await collect(prefer_ahead(ahead.take("Lisbonne."),
                                            lambda: values(b"fallback"),
                                            on_use=lambda: used.append(True)))
        self.assertEqual(output, [b"one", b"two"])
        self.assertEqual(used, [True])
        self.assertIsNone(ahead.take("Lisbonne."))

    async def test_changed_request_discards_audio(self):
        _, ahead = await self.create(values(b"old"))
        self.assertIsNone(ahead.take("Paris."))
        self.assertTrue(ahead.closed)
        self.assertEqual(await collect(prefer_ahead(None, lambda: values(b"new"))),
                         [b"new"])

    async def test_cancel_on_resumed_speech(self):
        draft, ahead = await self.create(values(b"private"))
        draft.cancel()
        self.assertTrue(ahead.closed)
        self.assertIsNone(ahead.take("Lisbonne."))

    async def test_error_before_audio_retries_once(self):
        _, ahead = await self.create(values(RuntimeError("failure")))
        self.assertEqual(await collect(prefer_ahead(ahead.take("Lisbonne."),
                                                    lambda: values(b"fallback"))),
                         [b"fallback"])

    async def test_error_after_audio_does_not_replay(self):
        _, ahead = await self.create(values(b"first", RuntimeError("failure")))
        stream = prefer_ahead(ahead.take("Lisbonne."), lambda: values(b"fallback"))
        self.assertEqual(await anext(stream), b"first")
        with self.assertRaises(RuntimeError):
            await anext(stream)

    async def test_input_and_output_bounded(self):
        ahead = AudioAhead(clauses, lambda part: (part, values(*range(100))))
        ahead.offer("x" * 1801)
        self.assertTrue(ahead.closed)
        await asyncio.gather(ahead.task, return_exceptions=True)
        _, ahead = await self.create(values(*range(100)))
        await asyncio.sleep(0)
        self.assertLessEqual(ahead.audio.qsize(), 4)
        self.assertFalse(ahead.task.done())


class SessionAhead(unittest.IsolatedAsyncioTestCase):
    def make_call(self):
        call = Session.__new__(Session)
        call.host = call.pc = call.snapshot = call.book = None
        call.mode = "call"
        call.capture_opts = dict(voice="test", lang="fr", style="neutral", speed=1.0)
        call.providers = SimpleNamespace(conversation=True)
        call.times = {}
        call.cache = OrderedDict()
        call.turn = 1
        call._glossary = lambda lang: {}
        return call

    async def test_only_opt_in_strict_dual_cuda(self):
        call = self.make_call()
        for env in ({}, {"VOICE_V25_AUDIO_AHEAD": "1", "VOICE_DEVICE": "cpu"},
                    {"VOICE_V25_AUDIO_AHEAD": "1", "VOICE_DEVICE": "cuda-llm"}):
            with patch.dict(os.environ, env, clear=True):
                self.assertIsNone(call.private_audio("Question ?", "fr"))

    async def test_session_uses_exact_voice_request_only_after_acceptance(self):
        call = self.make_call()
        prepared = asyncio.Event()
        calls = []
        delivered = []
        def synth(text, voice, speed, style, **hints):
            calls.append((text, voice, speed, style))
            async def audio():
                prepared.set()
                yield b"private"
            return audio()
        async def block(epoch, wav, voice, text):
            delivered.append((epoch, wav, voice, text))
        call.block = block
        env = {"VOICE_V25_AUDIO_AHEAD": "1", "VOICE_DEVICE": "cuda-llm",
               "VOICE_WHISPER_DEVICE": "cuda"}
        voice = {"test": {"lang": "fr", "provider": "kitten", "gender": "f"}}
        with patch.dict(os.environ, env, clear=True), \
             patch("engine.session.catalog", return_value=voice), \
             patch("engine.session.synthesize", side_effect=synth), \
             patch("engine.session.call_style", return_value="neutral"):
            question = "Quelle est la capitale du Portugal ?"
            ahead = call.private_audio(question, "fr")
            draft = Draft(1, question, "fr", values("Lisbonne."), audio=ahead)
            call.draft = draft
            try:
                await asyncio.wait_for(prepared.wait(), 1)
                self.assertEqual(delivered, [])
                self.assertFalse(draft.accepted)
                self.assertEqual(await collect(draft.read(lambda: values("fallback"))), ["Lisbonne."])
                self.assertTrue(draft.accepted)
                await call.speak(1, "Lisbonne.", "fr", call.capture_opts)
                self.assertEqual(len(calls), 1)
                self.assertEqual(delivered, [(1, b"private", "test", "Lisbonne.")])
                self.assertEqual(call.times["audioAheadUsed"], 1)
            finally:
                draft.cancel()
                await asyncio.gather(draft.task, ahead.task, return_exceptions=True)


class BenchAhead(unittest.TestCase):
    def test_flag_is_explicit_and_requires_dual_cuda(self):
        from scripts.bench_v21 import environment
        name = "VOICE_V25_AUDIO_AHEAD"
        with patch.dict(os.environ, {name: "1"}):
            self.assertNotIn(name, environment("cpu", "candidat"))
            self.assertNotIn(name, environment("cuda-llm", "candidat", cuda_stt=True))
        before = environment("cuda-llm", "candidat", cuda_stt=True)
        after = environment("cuda-llm", "candidat", cuda_stt=True, audio_ahead=True)
        self.assertEqual(after, dict(before, VOICE_V25_AUDIO_AHEAD="1"))
        with self.assertRaises(ValueError):
            environment("cpu", "candidat", audio_ahead=True)
        with self.assertRaises(ValueError):
            environment("cuda-llm", "candidat", audio_ahead=True)

    def test_scorer_refuses_unproven_gpu_or_usage(self):
        import json
        from pathlib import Path
        from scripts.score_v21 import _split
        doc = json.loads((Path(__file__).resolve().parents[1]
                          / "docs/v21/mesures/candidat.json").read_text())
        doc["optimizations"]["VOICE_V25_AUDIO_AHEAD"] = "1"
        with self.assertRaisesRegex(ValueError, "CUDA strict"):
            _split(doc)
        del doc["optimizations"]["VOICE_V25_AUDIO_AHEAD"]
        doc["runs"][0]["audioAheadUsed"] = 1
        with self.assertRaisesRegex(ValueError, "Provenance audio"):
            _split(doc)
