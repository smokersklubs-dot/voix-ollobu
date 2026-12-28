"""VOIX-13: short-lived transcriptions, queue accounting and early telemetry."""

import asyncio
import unittest
from unittest.mock import patch

from engine.inference import Models
from engine.providers import Transcript
from tests import test_service as base


class Scheduling(unittest.IsolatedAsyncioTestCase):
    async def test_skip_obsolete_preview_and_keep_finals(self):
        worker = Models()
        self.addCleanup(lambda: [p.shutdown() for p in worker.pools.values()])
        busy, release = asyncio.Event(), asyncio.Event()

        async def submit(lane, callback):
            self.assertEqual(lane, "stt")
            busy.set()
            await release.wait()
            return callback()

        def recognize(raw, lang, with_language, preview):
            return {"text": raw.decode(), "language": lang}

        with (
            patch.object(worker, "run", submit),
            patch.object(worker, "decode", recognize),
        ):
            first = asyncio.create_task(worker.recognize(b"alpha", "fr", False))
            await asyncio.wait_for(busy.wait(), 1)
            preview = await worker.recognize(b"noise", "en", True)
            self.assertTrue(preview["partialSkipped"])
            self.assertEqual(preview["text"], "")
            second = asyncio.create_task(worker.recognize(b"beta", "fr", False))
            release.set()
            a, b = await asyncio.gather(first, second)
            self.assertEqual((a["text"], b["text"]), ("alpha", "beta"))
            self.assertGreaterEqual(a["computeMs"], 0)
            self.assertGreaterEqual(a["queueMs"], 0)
            self.assertEqual(worker.recognitions, 0)
            self.assertEqual((await worker.recognize(b"ok", "fr", True))["text"], "ok")

    async def test_cancellation_releases_the_next_preview(self):
        worker = Models()
        gate = asyncio.Event()

        async def wait(*args):
            gate.set()
            await asyncio.Future()

        with patch.object(worker, "run", wait):
            job = asyncio.create_task(worker.recognize(b"", "en", False))
            await asyncio.wait_for(gate.wait(), 1)
            job.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await job
        self.assertEqual(worker.recognitions, 0)

    def test_only_bounded_numeric_times_are_accepted(self):
        t = Transcript(
            "Bonjour",
            "fr",
            {"queueMs": 1.5, "computeMs": True, "text": "private", "account": "other"},
        )
        self.assertEqual(t, ("Bonjour", "fr"))
        self.assertEqual(t.timings, {"sttQueueMs": 1.5})
        for v in [float("nan"), -1, float("inf"), "123", 999999, None]:
            self.assertEqual(Transcript("", "en", {"computeMs": v}).timings, {})


class FirstResponse(unittest.IsolatedAsyncioTestCase):
    start = base.Network.start
    auth = base.Network.auth
    ticket = base.Network.ticket
    call = base.Network.call
    put = base.Network.put
    collect = base.Network.collect

    async def asyncSetUp(self):
        await base.Network.asyncSetUp(self)
        self.back.stt = "whisper.cpp"
        self.back.live_timings = True

    async def test_no_interim_evidence_and_no_late_reply(self):
        gate = asyncio.Event()

        async def answer(*args):
            yield "The"
            await gate.wait()
            yield " wrong answer."

        self.back.answer = answer
        ws = await self.call()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 30)
        events = await self.collect(ws, "metrics")
        self.assertIn("firstTokenMs", events[-1])
        self.assertNotIn("firstAudioMs", events[-1])
        self.assertNotIn("reply", [e["type"] for e in events])
        await ws.send_json({"type": "interrupt", "ack": 8})
        await self.collect(ws, "barge_in")
        gate.set()
        await ws.send_json({"type": "configure", "voice": "two"})
        self.assertEqual(
            [e["type"] for e in await self.collect(ws, "configured")], ["configured"]
        )
        self.assertFalse(self.called)

    async def test_metrics_across_real_websocket(self):
        async def transcribe(data, lang, preview=False):
            return Transcript("Question.", lang, {"queueMs": 2, "computeMs": 3})

        self.back.transcribe = transcribe
        ws = await self.call()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 30)
        events = await self.collect(ws, "drained")
        metrics = [ev for ev in events if ev["type"] == "metrics"]
        self.assertNotIn("replyToAudioMs", metrics[0])
        last = metrics[-1]
        self.assertEqual((last["sttQueueMs"], last["sttComputeMs"]), (2, 3))
        self.assertAlmostEqual(
            last["replyToAudioMs"],
            last["firstAudioMs"] - last["firstReplyMs"],
            places=1,
        )
        self.assertTrue(events[-1]["renderConfirmed"])
