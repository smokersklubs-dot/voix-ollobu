"""French call timing, speculative work and short speech confidence."""

import asyncio
import os
import struct
import threading
import unittest
from unittest.mock import patch

from engine.audio import Endpoint
from engine.inference import Models
from tests.test_service import AUDIO, QUIET


def soft(rms):
    return struct.pack("<hh", rms, -rms) * 160


def listener(enabled=True, live=True):
    with patch.dict(os.environ, {"VOICE_V21_CALL": "1" if enabled else "0"}, clear=True):
        vad = Endpoint(early=True)
    vad.accelerate = live
    return vad


class Pause(unittest.TestCase):
    def test_intra_word_dip_does_not_consume_a_native_attempt(self):
        # The two low frames used to start a non-preemptible decode.
        signal = AUDIO * 65 + soft(120) + soft(80) + soft(70) + AUDIO * 7
        old = listener(enabled=False)
        self.assertEqual(
            [event for event, _ in old.feed(signal)], ["start", "prepare", "resume"]
        )
        vad = listener()
        self.assertEqual(list(vad.feed(signal)), [("start", None)])
        self.assertEqual(vad.attempts, 0)
        self.assertEqual(list(vad.feed(QUIET * 2)), [("prepare", signal + QUIET * 25)])
        self.assertEqual(list(vad.feed(QUIET * 23)), [("end", signal + QUIET * 25)])
        self.assertEqual(vad.last_pause, 500)

    def test_noise_fallback_and_no_preview_in_a_pause(self):
        vad = listener()
        self.assertEqual(list(vad.feed(AUDIO * 129 + soft(110) * 7)), [("start", None)])
        self.assertEqual(
            list(vad.feed(soft(110))), [("prepare", AUDIO * 129 + soft(110) * 8 + QUIET * 17)]
        )
        self.assertEqual(
            [e for e, _ in listener().feed(AUDIO * 130)], ["start", "partial"]
        )
        self.assertEqual(
            [e for e, _ in listener(live=False).feed(AUDIO * 54)], ["start", "partial"]
        )

    def test_late_consonant_revokes_all_tentative_text(self):
        vad = listener()
        prefix = AUDIO * 70 + soft(80) * 2 + soft(12)
        self.assertEqual([e for e, _ in vad.feed(prefix)], ["start", "prepare"])
        vad.read_ready = vad.question_ready = True
        self.assertEqual(list(vad.feed(soft(175))), [("resume", None)])
        self.assertFalse(vad.read_ready or vad.question_ready)
        events = list(vad.feed(AUDIO * 5 + QUIET * 25))
        self.assertEqual(events[-1], ("end", prefix + soft(175) + AUDIO * 5 + QUIET * 25))


class NativeLane(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.model = Models()
        self.addCleanup(lambda: [p.shutdown() for p in self.model.pools.values()])

    def test_short_direct_requests_need_a_clear_subject(self):
        self.model.asr = object()
        pcm = bytes(64000)
        with patch.dict(os.environ, {"VOICE_V21_CALL": "1"}, clear=True), \
                patch("engine.inference.whisper_text") as read, \
                patch("engine.inference.whisper_probabilities", return_value=[0.76] * 5) as scores:

            def run():
                return self.model.decode(pcm, "fr", with_language=True, conversational=True)

            read.return_value = "Propose une activité ?"
            self.assertTrue(run()["refine"])
            with patch.dict(os.environ, VOICE_V21_CALL="0"):
                self.assertIn("draft", run())
            scores.return_value = [0.82] * 5
            self.assertIn("draft", run())
            scores.return_value = [0.76] * 5
            for phrase in ("Propose une activité originale.", "Supprime ma commande.",
                           "Combien font 2+3 ?"):
                read.return_value = phrase
                self.assertIn("draft", run())

    def test_v22_small_first_is_opt_in_and_keeps_confidence_gate(self):
        self.model.asr = object()
        self.model.fr_asr = object()
        pcm = bytes(64000)
        with patch.dict(os.environ, {"VOICE_V21_CALL": "1", "WHISPER_FR_SMALL": "1"}, clear=True), \
                patch("engine.inference.whisper_text", return_value="Quelle est la question ?") as read, \
                patch("engine.inference.whisper_probabilities", return_value=[0.9] * 5) as scores:
            self.assertIn("draft", self.model.decode(pcm, "fr", True, conversational=True))
            self.assertIs(read.call_args.args[0], self.model.asr)
            with patch.dict(os.environ, VOICE_V22_ASR_SMALL_FIRST="1"):
                self.assertIn("draft", self.model.decode(pcm, "fr", True, conversational=True))
                self.assertIs(read.call_args.args[0], self.model.fr_asr)
                self.assertEqual(read.call_args.args[3], 192)
                scores.return_value = [0.2] * 5
                self.assertTrue(self.model.decode(pcm, "fr", True, conversational=True)["refine"])
                self.model.decode(pcm, "fr", True, preview=True, conversational=True)
                self.assertIs(read.call_args.args[0], self.model.asr)
                self.model.decode(pcm, "en", True, conversational=True)
                self.assertIs(read.call_args.args[0], self.model.asr)
                with patch.dict(os.environ, WHISPER_FR_SMALL="0"):
                    self.model.decode(pcm, "fr", True, conversational=True)
                    self.assertIs(read.call_args.args[0], self.model.asr)

    async def test_v22_reuses_only_an_identical_small_refinement(self):
        from aiohttp.test_utils import TestServer
        from engine.inference import create
        from engine.providers import Providers

        self.enterContext(patch.dict(os.environ, {
            "VOICE_QWEN": "1", "VOICE_LOW_LATENCY": "1", "VOICE_V21_CALL": "1",
            "VOICE_V22_ASR_SMALL_FIRST": "1", "WHISPER_FR_SMALL": "1",
        }, clear=True))
        self.model.asr, self.model.fr_asr = object(), object()
        read = self.enterContext(patch(
            "engine.inference.whisper_text", return_value="Ouvre le nouveau dossier."
        ))
        scores = self.enterContext(patch("engine.inference.whisper_probabilities"))

        async with TestServer(create(models=self.model)) as server:
            url = str(server.make_url("/")).rstrip("/")
            os.environ.update(VOICE_STT_URL=url, VOICE_LLM_URL=url)
            provider = Providers()

            async def transcribe(samples, contexts, **options):
                read.reset_mock()
                result = await provider.transcribe(
                    bytes(2 * samples), "fr", conversational=True, **options
                )
                self.assertEqual([c.args[3] for c in read.call_args_list], contexts)
                self.assertEqual(result, ("Ouvre le nouveau dossier.", "fr"))
                return result

            for probs, uncertain in (([], True), ([0.1] * 5, True), ([0.7] * 5, False)):
                scores.return_value = probs
                for length, context in ((40961, 192), (54401, 256), (76800, 512)):
                    result = await transcribe(length, [context])
                    self.assertIs(read.call_args.args[0], self.model.fr_asr)
                    self.assertFalse(result.local_draft)
                    self.assertEqual(result.uncertain, uncertain)
                    self.assertEqual(result.refined, not uncertain)

            scores.return_value = [0.9] * 5
            self.assertTrue((await transcribe(48000, [192])).local_draft)
            scores.return_value = [0.1] * 5
            self.assertTrue((await transcribe(40960, [192, 160])).uncertain)
            reference = await transcribe(48000, [192, 192], reference=True)
            self.assertFalse(reference.uncertain or reference.refined or reference.local_draft)
            with patch.dict(os.environ, VOICE_V22_ASR_SMALL_FIRST="0"):
                self.assertTrue((await transcribe(48000, [224, 192])).uncertain)
                self.assertIs(read.call_args_list[0].args[0], self.model.asr)

    async def test_cancelled_native_decode_still_blocks_disposable_previews(self):
        entered, release = asyncio.Event(), threading.Event()
        loop = asyncio.get_running_loop()

        def run(*args, **kwargs):
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(3):
                raise TimeoutError("test failed to release native worker")
            return {"text": "bonjour", "language": "fr"}

        with patch.object(self.model, "decode", side_effect=run):
            first = asyncio.create_task(self.model.recognize(b"", "fr", False))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                self.assertTrue((await self.model.recognize(b"", "fr", True))["partialSkipped"])
            finally:
                release.set()
            result = await self.model.recognize(b"", "fr", False)
            self.assertEqual(result["text"], "bonjour")
            self.assertFalse(self.model.stt_active.is_set())
            self.assertEqual((await self.model.recognize(b"", "fr", True))["text"], "bonjour")
