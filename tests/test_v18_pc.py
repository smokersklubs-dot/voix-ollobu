"""Loopback HTTP and agent WebSocket. Both decoding backends are test doubles."""

import asyncio
import os
import unittest
from contextlib import aclosing
from unittest.mock import patch

from engine import pc
from tests import test_pc_pool as fixture


class ClauseRace(unittest.IsolatedAsyncioTestCase):
    # Reuse account, ticket and real socket infrastructure, not its test methods.
    restart = fixture.PcPool.restart
    api = fixture.PcPool.api
    claim = fixture.PcPool.claim
    code = fixture.PcPool.code
    pair = fixture.PcPool.pair
    connect = fixture.PcPool.connect
    binding = fixture.PcPool.binding
    ticket = fixture.PcPool.ticket
    hello = fixture.PcPool.hello
    sound_setup = fixture.PcPool.sound_setup

    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, VOICE_V18_PC_CLAUSE="1"))
        await fixture.PcPool.asyncSetUp(self)
        self.link = await self.pair()
        self.bound = await self.binding(self.link)
        self.parts = [" ", "Une", " réponse", " du", " serveur"]
        self.entered, self.closed, self.resume = (asyncio.Event() for _ in range(3))
        self.calls = 0

        async def local(payload, draft):
            self.calls += 1
            try:
                for part in self.parts:
                    yield part
                self.entered.set()
                await self.resume.wait()
                yield " et la suite."
            finally:
                self.closed.set()

        self.enterContext(
            patch.object(self.pool.state.providers, "_local_answer", local)
        )

    def stream(self, question="Bonjour", draft=False):
        return self.pool.state.providers.answer(
            question, "fr", [], draft=draft, pc=self.bound
        )

    async def start(self, question="Bonjour", draft=False):
        ws = await self.connect(self.link)
        stream = await self.enterAsyncContext(aclosing(self.stream(question, draft)))
        first = asyncio.create_task(anext(stream))

        async def stop():
            first.cancel()
            await asyncio.gather(first, return_exceptions=True)

        self.addAsyncCleanup(stop)
        job = await ws.receive_json(timeout=1)
        self.assertEqual(set(job), {"type", "messages", "id", "draft"})
        self.assertEqual((job["type"], job["draft"]), ("generate", draft))
        return ws, job, first, stream

    async def check_cancel(self, ws, job):
        self.assertEqual(
            await ws.receive_json(timeout=1), {"type": "cancel", "id": job["id"]}
        )
        self.assertIsNone(self.pool.peers["one"].work)

    async def test_complete_pc_can_win_after_several_cpu_tokens(self):
        # Even with a long configured head start, the CPU must begin immediately.
        self.enterContext(patch.object(pc, "HEDGE", 4))
        ws, job, first, stream = await self.start(draft=True)
        await asyncio.wait_for(self.entered.wait(), 1)
        self.assertFalse(first.done())
        await fixture.reply(ws, job, "Depuis le PC.")
        self.assertEqual(await asyncio.wait_for(first, 1), "Depuis le PC.")
        self.assertEqual([x async for x in stream], [])
        self.assertTrue(self.closed.is_set())
        self.assertEqual((self.bound.reason, self.bound.model), ("answer", pc.MODEL))

    async def test_first_spoken_clause_replays_exact_fragments_and_cancels(self):
        self.parts = [" ", "Prépare une pâte", " légère", " puis ", "mélange"]
        ws, job, first, stream = await self.start("Comment faire ?")
        head = await asyncio.wait_for(first, 1)
        self.assertEqual(self.bound.reason, "cpu_first")
        await self.check_cancel(ws, job)
        await fixture.reply(ws, job, "Réponse tardive.")
        self.resume.set()
        self.assertEqual(
            [head] + [x async for x in stream], self.parts + [" et la suite."]
        )
        self.assertEqual(self.calls, 1)

    async def test_incomplete_negative_clause_cannot_beat_pc(self):
        self.parts = ["Ne publie rien demain", " avant de demander "]
        ws, job, first, _ = await self.start()
        await asyncio.wait_for(self.entered.wait(), 1)
        await fixture.reply(ws, job, "OK.")
        self.assertEqual(await asyncio.wait_for(first, 1), "OK.")

    async def test_failed_pc_flushes_partial_without_waiting_for_more_tokens(self):
        ws, job, first, stream = await self.start()
        await asyncio.wait_for(self.entered.wait(), 1)
        await ws.send_json({"type": "failed", "id": job["id"]})
        head = await asyncio.wait_for(first, 1)
        self.assertEqual(self.bound.reason, "unavailable")
        self.resume.set()
        self.assertEqual(
            [head] + [x async for x in stream], self.parts + [" et la suite."]
        )
        self.assertEqual(self.calls, 1)

    async def test_deadline_flushes_then_cpu_continues_without_restart(self):
        self.enterContext(patch.object(pc, "DEADLINE", 0.15))
        ws, job, first, stream = await self.start()
        await asyncio.wait_for(self.entered.wait(), 1)
        head = await asyncio.wait_for(first, 1)
        self.assertEqual(self.bound.reason, "timeout")
        await self.check_cancel(ws, job)
        self.resume.set()
        self.assertEqual(
            [head] + [x async for x in stream], self.parts + [" et la suite."]
        )
        self.assertEqual(self.calls, 1)

    async def test_offline_never_buffers(self):
        async with aclosing(self.stream()) as stream:
            self.assertEqual(await asyncio.wait_for(anext(stream), 1), " ")
            self.assertFalse(self.entered.is_set())
            self.assertEqual(self.bound.reason, "offline")

    async def test_barge_in_discards_both_streams(self):
        ws, job, first, _ = await self.start()
        await asyncio.wait_for(self.entered.wait(), 1)
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        await self.check_cancel(ws, job)
        self.assertTrue(self.closed.is_set())

    async def test_eof_can_win_without_punctuation(self):
        async def local(*args):
            yield "Par"
            yield "is"

        with patch.object(self.pool.state.providers, "_local_answer", local):
            ws, job, first, stream = await self.start()
            self.assertEqual(await asyncio.wait_for(first, 1), "Par")
            await self.check_cancel(ws, job)
            self.assertEqual([x async for x in stream], ["is"])

    async def test_explicit_bounds_never_truncate_or_split_a_token(self):
        ws = await self.connect(self.link)
        for parts in (["x"] * 24, ["ab", "y" * 255], ["z" * 900]):
            self.parts = parts
            self.resume.clear()
            async with aclosing(self.stream()) as stream:
                head = await asyncio.wait_for(anext(stream), 1)
                job = await ws.receive_json(timeout=1)
                await self.check_cancel(ws, job)
                self.resume.set()
                self.assertEqual(
                    [head] + [x async for x in stream], parts + [" et la suite."]
                )

    async def test_cpu_error_then_invalid_pc_never_leaks_partial(self):
        async def broken(*args):
            yield "Incomplet"
            self.entered.set()
            raise RuntimeError("CPU error")

        with patch.object(self.pool.state.providers, "_local_answer", broken):
            ws, job, first, _ = await self.start()
            await asyncio.wait_for(self.entered.wait(), 1)
            await fixture.reply(ws, job, "<think>invalid</think>")
            with self.assertRaisesRegex(RuntimeError, "CPU error"):
                await first

    async def test_opt_out_keeps_the_first_token_policy(self):
        with patch.dict(os.environ, VOICE_V18_PC_CLAUSE="0"):
            self.bound = pc.Binding(self.pool, "one", self.link["pcId"])
        ws, job, first, _ = await self.start()
        self.assertEqual(await asyncio.wait_for(first, 1), "Une")
        self.assertFalse(self.entered.is_set())
        await self.check_cancel(ws, job)

    async def test_disconnect_releases_cpu_prefix_immediately(self):
        ws, _, first, stream = await self.start()
        await asyncio.wait_for(self.entered.wait(), 1)
        await ws.close()
        head = await asyncio.wait_for(first, 1)
        self.resume.set()
        self.assertEqual(self.bound.reason, "unavailable")
        self.assertEqual(
            [head] + [x async for x in stream], self.parts + [" et la suite."]
        )
        self.assertEqual(self.calls, 1)

    async def test_audio_routes_are_not_probed_or_started_early(self):
        await self.api("DELETE", "pc")
        ws, call = await self.sound_setup(gpu=True)
        self.assertTrue(call.pc.clause)
        pcm = b"\x1c\x05" * 8000

        async def cpu():
            self.fail("Audio hedge unexpectedly bypassed")
            yield b"unexpected"

        async def consume(job, trace):
            return [x async for x in call.pc.dispatch(job, cpu, trace)]

        for kind in ("stt", "tts"):
            request = {"type": kind, "lang": "fr"}
            result = {"type": "result", "task": kind}
            if kind == "stt":
                request.update(pcm=pc.pc_wire.encode(pcm))
                result.update(uncertain=False, text="Bonjour", lang="fr")
            else:
                request.update(text="Bonjour.", voice="ff_siwis", speed=1)
                result.update(pcm=pc.pc_wire.encode(pcm))
            trace = {}
            task = asyncio.create_task(consume(request, trace))
            packet = await ws.receive_json(timeout=1)
            await ws.send_json({**result, "id": packet["id"]})
            self.assertEqual(await task, ["Bonjour." if kind == "stt" else pcm])
            self.assertEqual(trace, {"pc" + kind.upper(): "answer"})
