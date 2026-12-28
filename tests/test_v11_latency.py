"""Signal timing and public-prefix isolation, without model weights in CI."""

import os
import unittest
from unittest.mock import patch

from engine.audio import Endpoint
from engine.qwen import _WARM_PREFIXES, PublicPrefixes, memory_map, prompt_for
from tests.test_service import AUDIO, QUIET


class _Model:
    """A sequence of bytes makes the exact cached content observable."""

    def __init__(self):
        self._ctx = self
        self.ctx = self
        self.sequence = b""
        self.n_tokens = 0
        self.input_ids = [0] * 512
        self.read_ok = self.remove_ok = True
        self.cleared = 0

    @staticmethod
    def tokenize(data, add_bos, special):
        assert add_bos and special
        return list(data)

    def reset(self):
        self.n_tokens = 0

    def eval(self, tokens):
        self.sequence = self.sequence[: self.n_tokens] + bytes(tokens)
        self.n_tokens = len(self.sequence)

    def kv_cache_seq_rm(self, seq, first, last):
        assert (seq, first, last) == (-1, 0, -1)
        if self.remove_ok:
            self.sequence = b""
        return self.remove_ok

    def kv_cache_clear(self):
        self.sequence = b""
        self.cleared += 1

    def llama_state_seq_get_size(self, ctx, seq):
        assert ctx is self and seq == 0
        return len(self.sequence)

    def llama_state_seq_get_data(self, ctx, buffer, size, seq):
        assert ctx is self and seq == 0
        buffer[:size] = self.sequence
        return size

    def llama_state_seq_set_data(self, ctx, buffer, size, seq):
        assert ctx is self and seq == 0 and not self.sequence
        self.sequence = bytes(buffer)
        return size if self.read_ok else size - 1


class PublicCache(unittest.TestCase):
    def test_prefix_reuse_can_be_fully_disabled(self):
        from engine.qwen import warm_prefix_mode

        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(warm_prefix_mode(), "stock")
            os.environ["VOICE_WARM_PREFIXES"] = "1"
            self.assertEqual(warm_prefix_mode(), "1")
            os.environ["VOICE_WARM_PREFIXES"] = "0"
            self.assertEqual(warm_prefix_mode(), "0")
            os.environ["VOICE_WARM_PREFIXES"] = "unknown"
            self.assertEqual(warm_prefix_mode(), "0")

    def test_only_stock_prefixes_are_restored(self):
        model = _Model()
        cache = PublicPrefixes(model, model)
        self.assertEqual(len(cache.cache), 3)
        for prefix in (*_WARM_PREFIXES, _WARM_PREFIXES[0]):
            model.eval(b"prior private turn")
            self.assertTrue(cache.restore(model, prefix + "new private turn"))
            self.assertEqual(model.sequence, prefix.encode())
            self.assertEqual(bytes(model.input_ids[: model.n_tokens]), prefix.encode())
            self.assertEqual(model.cleared, 0)
        private = prompt_for(
            [
                {"role": "system", "content": "custom"},
                {"role": "user", "content": "new private turn"},
            ]
        )
        self.assertFalse(cache.restore(model, private))
        for key, (tokens, blob) in cache.cache.items():
            self.assertEqual(key.encode(), bytes(tokens))
            self.assertEqual(key.encode(), bytes(blob))
            self.assertNotIn("private", key)

    def test_incomplete_copy_discards_cache_and_partial_state(self):
        model = _Model()
        cache = PublicPrefixes(model, model)
        model.read_ok = False
        self.assertFalse(cache.restore(model, _WARM_PREFIXES[0] + "first"))
        self.assertFalse(cache.cache)
        self.assertEqual((model.sequence, model.n_tokens), (b"", 0))
        self.assertFalse(cache.restore(model, _WARM_PREFIXES[0] + "other"))

    def test_failure_to_remove_old_sequence_has_no_reuse(self):
        model = _Model()
        cache = PublicPrefixes(model, model)
        model.eval(b"private")
        model.remove_ok = False
        self.assertFalse(cache.restore(model, _WARM_PREFIXES[0] + "first"))
        self.assertEqual((model.sequence, model.n_tokens, model.cleared), (b"", 0, 1))

    def test_only_low_latency_cpu_opts_into_resident_weights(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertTrue(memory_map())
            os.environ["VOICE_LOW_LATENCY"] = "1"
            self.assertTrue(memory_map())
            os.environ["VOICE_QWEN_MMAP"] = "0"
            self.assertFalse(memory_map())
            os.environ["VOICE_DEVICE"] = "cuda-llm"
            self.assertTrue(memory_map())
            os.environ.update(VOICE_DEVICE="cpu", VOICE_QWEN_MMAP="1")
            self.assertTrue(memory_map())


@patch.dict(os.environ, {"VOICE_V11_ENDPOINT": "1"})
class Checkpoint(unittest.TestCase):
    def test_default_preserves_v8_preview_and_pause(self):
        with patch.dict(os.environ, {}, clear=True):
            vad = Endpoint(early=True)
            vad.accelerate = True
            self.assertIn("partial", self.events(vad, AUDIO * 100))
            self.assertIn("prepare", self.events(vad, QUIET * 8))
            vad.read_ready = True
            self.assertNotIn("end", self.events(vad, QUIET * 12))
            self.assertEqual(self.events(vad, QUIET), ["end"])
            self.assertEqual(vad.last_pause, 420)

    @staticmethod
    def events(vad, signal):
        return [event for event, _ in vad.feed(signal)]

    def test_only_ready_live_audio_can_finish_early(self):
        for live, ready, frames in [
            (True, True, 19),
            (True, False, 25),
            (False, True, 25),
        ]:
            vad = Endpoint(early=True)
            vad.accelerate = live
            self.assertIn("prepare", self.events(vad, AUDIO * 65 + QUIET * 8))
            vad.read_ready = ready
            self.assertNotIn("end", self.events(vad, QUIET * (frames - 9)))
            self.assertEqual(self.events(vad, QUIET), ["end"])
            self.assertEqual(vad.last_pause, frames * 20)

    def test_late_consonant_revokes_earlier_deadline(self):
        vad = Endpoint(early=True)
        vad.accelerate = True
        self.assertIn("prepare", self.events(vad, AUDIO * 65 + QUIET * 5))
        vad.read_ready = True
        tail = bytes([175, 0, 81, 255]) * 160
        self.assertIn("resume", self.events(vad, tail))
        self.assertFalse(vad.read_ready)
        self.assertNotIn("end", self.events(vad, QUIET * 13))

    def test_provisional_decode_takes_priority_over_simultaneous_preview(self):
        vad = Endpoint(early=True)
        vad.accelerate = True
        events = self.events(vad, AUDIO * 128 + QUIET * 2)
        self.assertIn("prepare", events)
        self.assertNotIn("partial", events)

    def test_preview_kept_on_longer_turns(self):
        vad = Endpoint(early=True)
        vad.accelerate = True
        self.assertEqual(self.events(vad, AUDIO * 129), ["start"])
        self.assertEqual(self.events(vad, AUDIO), ["partial"])
        self.assertEqual(self.events(vad, AUDIO * 65), ["partial"])


class LatencyBudget(unittest.TestCase):
    def setUp(self):
        import json
        from copy import deepcopy
        from pathlib import Path

        self.ref = json.loads(
            (
                Path(__file__).parents[1] / "docs/consolidation/conversation.json"
            ).read_text(encoding="utf-8")
        )
        self.sample = deepcopy(self.ref)

    def test_archived_v11_report_can_be_recomputed(self):
        import json
        from pathlib import Path

        from scripts.score_v11 import compare

        docs = Path(__file__).parents[1] / "docs/v11"
        series = json.loads((docs / "conversation.json").read_text(encoding="utf-8"))
        report = json.loads((docs / "bilan.json").read_text(encoding="utf-8"))
        self.assertEqual(compare(self.ref, series), report)

    def test_partition_and_failed_calls(self):
        from scripts.score_v11 import compare

        self.sample["runs"][-1]["failed"] = True
        data = compare(self.ref, self.sample)
        self.assertFalse(data["require800Met"])
        c = data["candidate"]
        self.assertEqual(c["all"]["attempts"], 16)
        self.assertEqual(c["all"]["confirmed"], 15)
        self.assertEqual(
            c["all"]["below800"]
            + c["missedBeforeFinal"]
            + c["missedWhileGenerating"]
            + c["missedWhileRendering"],
            15,
        )
        self.assertEqual(c["under800ExcludingClarifications"], 2)
        self.assertNotIn(16, data["changedTextOrSourceOnCompletePairs"])

    def test_no_shortcut_at_800_or_on_clarification(self):
        from scripts.score_v11 import compare

        for row in self.sample["runs"]:
            row.update(
                sttMs=320,
                replyMs=480,
                onsetMs=799,
                lastActiveMs=920,
                drainedMs=1020,
                source="llm",
            )
        data = compare(self.ref, self.sample)
        self.assertTrue(data["require800Met"])
        self.assertEqual(
            data["candidate"]["llmMedianIntervals"]["firstClauseToOutputMs"], 319
        )
        self.ref["runs"][0]["failed"] = True
        self.assertFalse(compare(self.ref, self.sample)["require800Met"])
        self.ref["runs"][0].pop("failed")
        self.sample["runs"][0]["onsetMs"] = 800
        self.assertFalse(compare(self.ref, self.sample)["require800Met"])
        self.sample["runs"][0].update(onsetMs=455, replyMs=390, source="clarification")
        self.assertFalse(compare(self.ref, self.sample)["require800Met"])

    def test_stimulus_integrity(self):
        from scripts.score_v11 import compare

        self.sample["runs"][0]["voice"] = "unpaired"
        with self.assertRaises(ValueError):
            compare(self.ref, self.sample)


class InternationalPrompts(unittest.IsolatedAsyncioTestCase):
    async def test_real_transport_keeps_other_languages_outside_french_cache(self):
        from aiohttp import web
        from aiohttp.test_utils import TestServer

        from engine import world
        from engine.providers import Providers

        received = []

        async def handler(request):
            body = await request.json()
            received.append(prompt_for(body["messages"]))
            return web.Response(
                content_type="text/event-stream",
                text='data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n',
            )

        app = web.Application()
        app.router.add_post("/v1/chat/completions", handler)
        server = TestServer(app)
        self.addAsyncCleanup(server.close)
        await server.start_server()
        url = str(server.make_url("/")).rstrip("/")
        items = [code for code in world.LANGS if code not in world.BASE_LANGS]
        model = _Model()
        cache = PublicPrefixes(model, model)
        with patch.dict(
            os.environ,
            {
                "VOICE_WORLD": "all",
                "VOICE_LLM_URL": url,
                "VOICE_STT_URL": url,
                "VOICE_LOW_LATENCY": "1",
            },
            clear=True,
        ):
            service = Providers()
            for code in items:
                with self.subTest(lang=code):
                    title = world.LANGS[code][1]
                    response = [
                        part
                        async for part in service.answer("Test", code, [], style="calm")
                    ]
                    self.assertEqual(response, ["ok"])
                    self.assertIn(title, received[-1])
                    self.assertIn("calm", received[-1])
                    self.assertFalse(cache.restore(model, received[-1]))
            os.environ["VOICE_WORLD"] = ""
            with self.assertRaises(ValueError):
                await anext(service.answer("Test", items[0], []))
            self.assertEqual(len(received), len(items))
