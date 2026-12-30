"""V2 conversational controls with explicit proof boundaries and malicious late results."""

import asyncio
import os
import unittest
from unittest.mock import patch
from aiohttp.test_utils import TestClient, TestServer

from engine.audio import Endpoint
from engine.dialogue import Delivery, unfinished, instruction
from engine.inference import create, Models
from engine.providers import sentences
from engine.tts import voices
from tests import test_service as base


class Policies(unittest.IsolatedAsyncioTestCase):
    def test_tail_pause_hints(self):
        for phrase, lang in [
            ("Euh…", "fr"),
            ("J’aimerais.", "fr"),
            ("Je voulais dire parce que", "fr"),
            ("I need a", "en"),
            ("Could you", "en"),
            ("我想", "zh"),
            ("我需要。", "zh"),
        ]:
            self.assertTrue(unfinished(phrase, lang), phrase)
        for phrase, lang in [
            ("Pourquoi ?", "fr"),
            ("Tu préfères le rouge ou le bleu ?", "fr"),
            ("How are you?", "en"),
            ("谢谢你。", "zh"),
            ("boutique", "fr"),
        ]:
            self.assertFalse(unfinished(phrase, lang), phrase)

    def test_personalities(self):
        for l in ["fr", "en", "zh"]:
            self.assertEqual(
                len({instruction(l, s) for s in ["neutral", "lively", "warm", "calm"]}),
                4,
            )
            with self.assertRaises(KeyError):
                instruction(l, "system override")

    def test_history_is_prefix_of_confirmed_playback(self):
        d = Delivery("Question")
        d.begin(7)
        d.finish(7)
        d.seal("Lu.", 7)
        d.finish(8)  # no beginning, and deliberately incomplete
        d.begin(9)
        d.finish(9)
        d.seal("Pas lu.", 9)
        saved = []
        d.remember(saved)
        self.assertEqual([x["content"] for x in saved], ["Question", "Lu."])

    def test_resumption_discards_estimate_even_with_quiet_tail(self):
        vad = Endpoint(early=True)
        soft = bytes([175, 0, 81, 255]) * 160
        data = base.AUDIO * 65 + base.QUIET * 8 + soft * 2 + base.QUIET * 20
        events = [k for k, _ in vad.feed(data)]
        self.assertEqual(events, ["start", "partial", "prepare", "resume", "end"])

    def test_very_short_speech_not_duplicated(self):
        vad = Endpoint(early=True)
        self.assertEqual(
            [k for k, _ in vad.feed(base.AUDIO * 20 + base.QUIET * 34)],
            ["start", "end"],
        )
        self.assertEqual(vad.last_pause, 680)

    async def test_skip_nonspoken_tail(self):
        async def tokenized():
            for tok in ["Bonjour !", " 😊"]:
                yield tok

        self.assertEqual([x async for x in sentences(tokenized())], ["Bonjour !"])

    async def test_original_client_receives_normalized_french(self):
        with patch.dict(os.environ, {"MODEL_WARMUP": "0", "VOICE_QWEN": "0"}):
            async with TestClient(TestServer(create())) as client:
                body = dict(
                    voice="fr-nacre", input="RDV à 14h05.", response_format="wav"
                )
                with patch.object(Models, "speak", return_value=bytes(2400)) as speak:
                    r = await client.post("/v1/audio/speech", json=body)
                    self.assertEqual(r.status, 200)
                    self.assertEqual(
                        speak.call_args.args[0], "rendez-vous à quatorze heures cinq."
                    )
                    self.assertEqual(speak.call_args.args[1], "fr-nacre")

    def test_variant_opt_in(self):
        for flag, expected in [("1", True), ("0", False)]:
            with patch.dict(
                os.environ,
                {"VOICE_KOKORO_URL": "http://127.0.0.1:8766", "VOICE_FR_NACRE": flag},
            ):
                self.assertEqual(
                    next(v["available"] for v in voices() if v["id"] == "fr-nacre"),
                    expected,
                )


class Turns(unittest.IsolatedAsyncioTestCase):
    # Reuse the identical sandbox WebSocket fixture without rerunning its suite.
    start = base.Network.start
    auth = base.Network.auth
    ticket = base.Network.ticket
    call = base.Network.call
    put = base.Network.put
    collect = base.Network.collect

    async def asyncSetUp(self):
        await base.Network.asyncSetUp(self)
        self.back.stt = "whisper.cpp"

    async def test_starts_stt_while_paused_but_cannot_answer_yet(self):
        ws = await self.call()
        self.back.gate = asyncio.Event()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 8)
        await asyncio.wait_for(self.back.entered.wait(), 1)
        self.back.gate.set()
        await asyncio.sleep(0.01)
        self.assertFalse(self.back.asked)
        self.assertFalse(self.called)
        await self.put(ws, base.QUIET * 17)
        arr = await self.collect(ws, "drained")
        seq = [e["type"] for e in arr]
        self.assertEqual(seq.count("final"), 1)
        self.assertLess(seq.index("vad", seq.index("vad") + 1), seq.index("final"))
        self.assertEqual(next(e["pauseMs"] for e in arr if e["type"] == "metrics"), 500)
        self.assertTrue(any("sttOverlapMs" in e for e in arr))

    async def test_continuation_drops_old_stt_even_when_decoder_ignores_cancel(self):
        ws = await self.call()
        calls = []
        gate = asyncio.Event()

        async def transcribe(data, lang, preview=False):
            if preview:
                return "Interim", lang
            calls.append(len(data))
            if len(calls) == 1:
                self.back.entered.set()
                try:
                    await gate.wait()
                except asyncio.CancelledError:
                    await gate.wait()
                return "Obsolete", lang
            return "Completed.", lang

        self.back.transcribe = transcribe
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 9)
        await asyncio.wait_for(self.back.entered.wait(), 1)
        await self.put(ws, base.AUDIO * 20 + base.QUIET * 28)
        try:
            arr = await self.collect(ws, "drained")
            self.assertEqual(
                [e["text"] for e in arr if e["type"] == "final"], ["Completed."]
            )
            self.assertEqual(self.back.asked[0][0], "Completed.")
            self.assertEqual(len(calls), 2)
        finally:
            gate.set()

    async def test_automatic_pause_if_phrase_incomplete(self):
        async def unfinished_reply(data, lang, preview=False):
            if not preview:
                self.back.entered.set()
            return "I need a", lang

        self.back.transcribe = unfinished_reply
        ws = await self.call()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 8)
        await asyncio.wait_for(self.back.entered.wait(), 1)
        await self.put(ws, base.QUIET * 18)
        await asyncio.sleep(0.01)
        self.assertFalse(self.back.asked)
        await self.put(ws, base.QUIET * 17)
        arr = await self.collect(ws, "drained")
        self.assertIn(860, [e.get("pauseMs") for e in arr])

    async def test_never_predecode_dictation(self):
        ws = await self.call("dictation")
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 20)
        await self.collect(ws, "partial")
        self.assertFalse(self.back.entered.is_set())
        await self.put(ws, base.QUIET * 5)
        await self.collect(ws, "draft")
        self.assertFalse(self.back.asked)

    async def test_only_completed_sentence_recalled_after_interruption(self):
        ws = await self.call()
        await self.put(ws, base.AUDIO * 20 + base.QUIET * 35)
        for i in range(3):
            block = (await self.collect(ws, "audio", ack=False))[-1]
            await ws.send_json(dict(type="rendered", id=block["id"]))
            if i < 2:
                await ws.send_json(dict(type="played", id=block["id"]))
        await ws.send_json(dict(type="interrupt", ack=5))
        await self.collect(ws, "barge_in", False)
        await self.put(ws, base.AUDIO * 20 + base.QUIET * 35)
        await self.collect(ws, "drained")
        self.assertEqual(
            [x["content"] for x in self.back.asked[-1][-1]], ["Final.", "Hello."]
        )
