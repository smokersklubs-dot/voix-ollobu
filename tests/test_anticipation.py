"""Interruption, provisional text, learning and app boundaries on real WS frames."""

import asyncio
import os
import unittest
from unittest.mock import patch

from engine.anticipation import Draft
from engine.providers import Providers, Transcript
from tests import test_service as base


class LocalOnly(unittest.IsolatedAsyncioTestCase):
    def test_only_bundled_loopback(self):
        local = "http://127.0.0.1:8766"
        with patch.dict(
            os.environ, {"VOICE_STT_URL": local, "VOICE_LLM_URL": local}, clear=True
        ):
            self.assertFalse(Providers().low_latency)
            os.environ["VOICE_LOW_LATENCY"] = "1"
            self.assertTrue(Providers().low_latency)
            os.environ["VOICE_LLM_URL"] = "http://127.0.0.1:11434"
            self.assertFalse(Providers().low_latency)
            os.environ.update(VOICE_LLM_URL=local, VOICE_MODEL="qwen3:8b")
            self.assertFalse(Providers().low_latency)
            os.environ.update(
                VOICE_STT_URL="http://10.1.1.2:8778",
                VOICE_LLM_URL="http://10.1.1.2:8778",
                VOICE_MODEL="qwen3:0.6b",
            )
            self.assertFalse(Providers().low_latency)

    async def test_waiting_reader_never_restarts_after_cancel(self):
        async def stalled():
            await asyncio.Event().wait()
            yield "late"

        def disallowed():
            self.fail("cancel started a second inference")

        item = Draft(1, "ok", "fr", stalled())
        waiting = asyncio.create_task(anext(item.read(disallowed), None))
        await asyncio.sleep(0)
        item.cancel()
        self.assertIsNone(await asyncio.wait_for(waiting, 1))
        await asyncio.gather(item.task, return_exceptions=True)

    def test_prefix_echo_has_no_result_or_protected_operand(self):
        from engine.dialogue import spoken_prefix

        self.assertEqual(
            spoken_prefix("Quelle est la population du pays ?"),
            "La population du pays est",
        )
        self.assertEqual(
            spoken_prefix("Combien font 32 plus 11 ?"), "32 plus 11 est égal à"
        )
        for text in (
            "Quelle est la marge ?",
            "Quel est le prix ?",
            "Traduis un message.",
            "Combien font 1 plus 2 et 3 ?",
        ):
            self.assertEqual(spoken_prefix(text), "")

    async def test_only_first_clause_can_start_before_period(self):
        from engine.providers import sentences

        async def words():
            for part in [
                "Prépare une pâte légère",
                " puis ajoute les œufs",
                " avant de cuire.",
            ]:
                yield part

        self.assertEqual(
            [x async for x in sentences(words(), live=True)],
            ["Prépare une pâte légère", "puis ajoute les œufs avant de cuire."],
        )
        self.assertEqual(
            [x async for x in sentences(words())],
            ["Prépare une pâte légère puis ajoute les œufs avant de cuire."],
        )

        async def negative():
            yield "Ne publie rien demain avant de demander"
            yield " mon accord."

        self.assertEqual(
            [x async for x in sentences(negative(), live=True)],
            ["Ne publie rien demain avant de demander mon accord."],
        )

    async def test_close_releases_bounded_stream(self):
        ended = asyncio.Event()

        async def unbounded():
            try:
                while True:
                    yield "x"
            finally:
                ended.set()

        item = Draft(1, "ok", "fr", unbounded())
        await asyncio.sleep(0.002)
        self.assertTrue(item.queue.full())
        item.cancel()
        await asyncio.wait_for(ended.wait(), 1)
        self.assertEqual([x async for x in item.read(None)], [])

    async def test_fallback_only_before_first_token(self):
        async def broken(had_output):
            if had_output:
                yield "fragment"
            raise OSError("closed")

        async def fallback():
            yield "normal"

        item = Draft(1, "ok", "fr", broken(False))
        self.assertEqual([x async for x in item.read(fallback)], ["normal"])
        item = Draft(2, "ok", "fr", broken(True))
        answer = item.read(fallback)
        self.assertEqual(await anext(answer), "fragment")
        with self.assertRaises(RuntimeError):
            await anext(answer)


class Overlap(unittest.IsolatedAsyncioTestCase):
    start = base.Network.start
    auth = base.Network.auth
    ticket = base.Network.ticket
    put = base.Network.put
    collect = base.Network.collect

    async def asyncSetUp(self):
        await base.Network.asyncSetUp(self)
        self.back.stt = "whisper.cpp"
        self.back.llm = "local"
        self.back.low_latency = True
        self.back.supports_style = True
        self.entered = asyncio.Event()
        self.stt = asyncio.Event()
        self.input = "Quelle saison préfères-tu ?"
        self.drafts = []
        self.full = []
        self.stopped = asyncio.Event()
        self.wait = False

        async def transcribe(pcm, lang, preview=False, *, conversational=False):
            if preview:
                return "brouillon", lang
            self.stt.set()
            return Transcript(
                self.input, lang, {"draft": "qwen-local-v1"} if conversational else {}
            )

        async def answer(text, lang, history, *, style, draft=False):
            if not draft:
                self.full.append(text)
                yield "Normal."
                return
            self.drafts.append((text, style, history))
            self.entered.set()
            try:
                yield "L’automne."
                if self.wait:
                    await asyncio.sleep(10)
            finally:
                self.stopped.set()

        self.back.transcribe = transcribe
        self.back.answer = answer
        self.enterContext(
            patch(
                "engine.session.voices",
                return_value=[{**v, "lang": "fr"} for v in base.VOICES],
            )
        )

    async def open(self, mode="call"):
        ws = await self.http.ws_connect("/v1/voice/demo")
        ticket = await self.ticket(mode=mode)
        await ws.send_json(
            {
                "type": "hello",
                "mode": mode,
                "lang": "fr",
                "style": "warm",
                "sampleRate": 16000,
                "voice": "one",
                "ticket": ticket,
            }
        )
        self.assertEqual((await ws.receive_json(timeout=1))["type"], "ready")
        return ws

    async def test_no_synthesis_or_client_reply_before_final(self):
        ws = await self.open()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 5)
        await asyncio.wait_for(self.entered.wait(), 1)
        self.assertEqual(self.drafts, [(self.input, "warm", [])])
        self.assertFalse(self.called)
        await self.put(ws, base.QUIET * 30)
        events = await self.collect(ws, "drained")
        names = [m["type"] for m in events]
        self.assertLess(names.index("final"), names.index("reply"))
        self.assertEqual(
            [e["text"] for e in events if e["type"] == "reply"], ["L’automne."]
        )
        self.assertFalse(self.full)
        await ws.close()

    async def test_resumption_discards_draft_before_new_speech(self):
        self.wait = True
        ws = await self.open()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 4)
        await asyncio.wait_for(self.entered.wait(), 1)
        self.input = "Attends."
        await self.put(ws, base.AUDIO * 10 + base.QUIET * 35)
        await asyncio.wait_for(self.stopped.wait(), 1)
        events = await self.collect(ws, "listening")
        if not any(e["type"] == "control" for e in events):
            events += await self.collect(ws, "listening")
        self.assertFalse(any(e["type"] in ("reply", "audio") for e in events))
        self.assertEqual(
            [e["text"] for e in events if e["type"] == "final"], [self.input]
        )
        self.assertFalse(self.called)
        await ws.close()

    async def test_interrupt_cancels_even_without_vad_end(self):
        self.wait = True
        ws = await self.open()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 3)
        await asyncio.wait_for(self.entered.wait(), 1)
        await ws.send_json({"type": "interrupt", "ack": 17})
        events = await self.collect(ws, "barge_in")
        await asyncio.wait_for(self.stopped.wait(), 1)
        self.assertFalse(any(e["type"] in ("reply", "audio", "final") for e in events))
        self.assertFalse(self.called)
        await ws.close()

    async def test_learning_and_dictation_never_anticipate(self):
        ws = await self.open("dictation")
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 35)
        await self.collect(ws, "draft")
        await ws.close()
        async with self.http.post(
            "/v1/learning/demo", json={"action": "enable"}, headers=self.auth("a")
        ) as r:
            self.assertEqual(r.status, 200)
        ws = await self.open()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 35)
        await self.collect(ws, "drained")
        await ws.close()
        self.assertFalse(self.drafts)
        self.assertEqual(self.full, [self.input])


class Validation(unittest.TestCase):
    def test_follow_up_only_when_previous_subject_matches(self):
        from engine.dialogue import follow_up

        history = [
            {"role": "user", "content": "Quelle est la population du Canada ?"},
            {"role": "assistant", "content": "Environ quarante millions."},
        ]
        self.assertEqual(
            follow_up("Et celle de la Suède ?", history),
            "Quelle est la population de la Suède ?",
        )
        for text in (
            "Et celui de la Suède ?",
            "Et celle de ma commande ?",
            "Transmets le message.",
            "Et celle du Nord et du Sud ?",
        ):
            self.assertIsNone(follow_up(text, history))
        self.assertIsNone(follow_up("Et celle de la Suède ?", history[:-1]))
        self.assertIsNone(follow_up("Et celle de la Suède ?", []))

    def test_last_expanded_subject_survives_two_follow_ups(self):
        from engine.dialogue import model_turn

        history = [
            {"role": "user", "content": "Quelle est la population du Canada ?"},
            {"role": "assistant", "content": "Environ quarante millions."},
            {"role": "user", "content": "Et celle de la Suède ?"},
            {"role": "assistant", "content": "Dix millions environ."},
        ]
        text, messages = model_turn("Quelle langue y parle-t-on ?", history)
        self.assertEqual(len(messages), 2)
        self.assertEqual(
            messages[0]["content"], "Quelle est la population de la Suède ?"
        )
        self.assertEqual(history[2]["content"], "Et celle de la Suède ?")
        self.assertEqual(model_turn("Compare les deux.", history)[1][0], history[0])
        self.assertEqual(
            model_turn("Et celle du Japon ?", history),
            ("Quelle est la population du Japon ?", []),
        )

    def test_failed_calls_and_strict_threshold(self):
        from scripts.score_free import summarize

        sample = summarize([{"onsetMs": 799}, {"onsetMs": 800}, {"failed": True}])
        self.assertEqual(
            (sample["below800"], sample["attempts"], sample["p50Ms"]), (1, 3, 799.5)
        )
        self.assertEqual(summarize([{"failed": True}])["confirmed"], 0)

    def test_comparison_requires_same_voice_and_audio_hash(self):
        from copy import deepcopy
        from scripts.score_free import compare

        src = {
            "input": "synthetic",
            "lowLatency": False,
            "threads": {},
            "model": "local",
            "quickFacts": False,
            "browser": "test",
            "runs": [
                {
                    "call": i,
                    "turn": t,
                    "question": "a",
                    "voice": "v",
                    "sha256": "abc",
                    "onsetMs": 777,
                }
                for i, t in [(1, 1), (2, 1), (2, 2)]
            ],
        }
        dst = deepcopy(src)
        dst["lowLatency"] = True
        self.assertEqual(compare(src, dst)["candidate"]["continuous"]["confirmed"], 2)
        for k in ("voice", "sha256"):
            broken = deepcopy(dst)
            broken["runs"][0][k] = "wrong"
            with self.assertRaises(ValueError):
                compare(src, broken)
