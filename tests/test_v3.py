"""Short controls, account persistence and one audio path at a time."""

import asyncio
import json
import os
import unittest
from unittest.mock import patch, Mock

from engine.controls import match
from engine.device import policy, layers, speech_providers
from engine.session import settings
from scripts.backup import _preferences
from tests import test_service as base


class Decisions(unittest.TestCase):
    def test_control_requires_whole_sentence(self):
        for phrase, lang, intent in [
            ("Est-ce que tu m’entends ?", "fr", "contact"),
            ("Répète, s’il te plaît !", "fr", "repeat"),
            ("Attends, quelle est la capitale ?", "fr", None),
            ("Ne répète pas.", "fr", None),
            ("Repeat that after me.", "en", None),
            ("Qui es-tu ?", "fr", "identity"),
            ("Hold on!", "en", "stop"),
            ("你能听到我吗？", "zh", "contact"),
            ("等一下，我想问你。", "zh", None),
        ]:
            self.assertEqual(match(phrase, lang), intent)

    def test_backup_schema_with_and_without_profile(self):
        with patch("engine.session.voices", return_value=base.VOICES):
            old = settings({"lang": "en"}, {})
            self.assertNotIn("profile", old)
            current = settings({"profile": "bright"}, old)
            self.assertEqual(settings({}, current)["profile"], "bright")
            for x in (old, current):
                self.assertEqual(json.loads(_preferences(json.dumps(x))), x)
            for x in (
                {"profile": "unknown"},
                {"profile": None},
                {"profile": {}},
                {"audio": "bin"},
            ):
                with self.assertRaises(ValueError):
                    _preferences(json.dumps({**current, **x}))
            with self.assertRaises(ValueError):
                settings({"profile": "bad"}, current)

    def test_device_policy(self):
        fake = Mock()
        fake.get_available_providers.return_value = ["CPUExecutionProvider"]
        fake.llama_supports_gpu_offload.return_value = False
        with patch.dict(os.environ, VOICE_DEVICE="cpu"):
            self.assertEqual(layers(fake), 0)
            self.assertEqual(speech_providers(fake, None), ["CPUExecutionProvider"])
        with patch.dict(os.environ, VOICE_DEVICE="cuda"):
            with self.assertRaises(RuntimeError):
                layers(fake)
            with self.assertRaises(RuntimeError):
                speech_providers(fake, None)
        with patch.dict(os.environ, VOICE_DEVICE="auto"):
            with self.assertRaises(ValueError):
                policy()


class Controls(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = base.Network.asyncSetUp
    start = base.Network.start
    auth = base.Network.auth
    ticket = base.Network.ticket
    call = base.Network.call
    put = base.Network.put
    collect = base.Network.collect

    async def turn(self, ws, word, stop="drained"):
        if getattr(self, "previous_turn", False):
            await asyncio.sleep(
                1.02
            )  # Keep the synthetic PCM stream within the byte quota.
        self.previous_turn = True

        async def transcribe(pcm, lang, preview=False):
            return word, lang

        self.back.transcribe = transcribe
        await self.put(ws, base.AUDIO * 30 + base.QUIET * 35)
        return await self.collect(ws, stop)

    async def test_no_invented_answer_or_extra_history(self):
        ws = await self.call()
        events = await self.turn(ws, "Can you hear me?")
        self.assertIn("contact", [e.get("name") for e in events])
        self.assertFalse(any("firstTokenMs" in e for e in events))
        before = await self.turn(ws, "Repeat that!")
        self.assertIn(
            "I haven't finished a reply yet.", [e.get("text") for e in before]
        )
        await self.turn(ws, "What is a tree?")
        two = await self.turn(ws, "Say that again.")
        self.assertEqual(
            [e["text"] for e in two if e["type"] == "reply"], ["Hello.", "Goodbye!"]
        )
        await self.turn(ws, "And its leaves?")
        self.assertEqual(len(self.back.asked), 2)
        self.assertEqual(len(self.back.asked[-1][-1]), 2)

    async def test_stop_does_not_speak(self):
        ws = await self.call()
        events = await self.turn(ws, "Stop.", "silence")
        self.assertNotIn("reply", [e["type"] for e in events])
        self.assertFalse(self.called or self.back.asked)

    async def test_control_is_draft_in_dictation(self):
        ws = await self.call("dictation")
        events = await self.turn(ws, "Stop.", "draft")
        self.assertEqual(events[-1]["text"], "Stop.")
        self.assertFalse(self.back.asked or self.called)

    async def test_provider_outage_skips_large_catalogue(self):
        rows = [dict(base.VOICES[0], id=str(k)) for k in range(28)]
        attempts = []

        async def fail(text, voice, speed, style):
            attempts.append(voice)
            if voice != "two":
                raise RuntimeError("offline")
            yield base.PACK

        with (
            patch("engine.session.synthesize", fail),
            patch("engine.session.voices", return_value=base.VOICES + rows),
        ):
            ws = await self.call()
            events = await self.turn(ws, "Can you hear me?")
            self.assertTrue(events[-1]["renderConfirmed"])
            self.assertEqual(attempts, ["one", "0", "two"])

    async def direct(self, lang="en", mode="call", enabled=True):
        self.back.direct_url = "http://127.0.0.1:8766" if enabled else None
        ws = await self.http.ws_connect("/v1/voice/demo")
        await ws.send_json(
            dict(
                type="hello",
                ticket=await self.ticket(mode="call", direct=True),
                sampleRate=16000,
                lang=lang,
                mode=mode,
                direct=True,
            )
        )
        return ws

    async def test_direct_is_explicit_and_limited(self):
        for args in (
            {"lang": "fr"},
            {"mode": "dictation"},
            {"mode": "preview"},
            {"enabled": False},
        ):
            ws = await self.direct(**args)
            self.assertEqual(
                (await ws.receive()).data, 4403 if "mode" in args else 4400
            )

    async def test_direct_never_enters_text_pipeline(self):
        async def answer(pcm):
            yield base.PACK

        self.back.audio_answer = answer
        ws = await self.direct()
        self.assertTrue((await ws.receive_json())["direct"])
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 28)
        events = await self.collect(ws, "drained")
        self.assertTrue(events[-1]["renderConfirmed"])
        self.assertFalse(self.back.asked or self.called or self.back.entered.is_set())
        self.assertFalse(
            any(e["type"] in ("partial", "final", "reply", "draft") for e in events)
        )

    async def test_interrupted_direct_response_discarded(self):
        entered = asyncio.Event()

        async def late(pcm):
            entered.set()
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                yield base.PACK

        self.back.audio_answer = late
        ws = await self.direct()
        await ws.receive_json()
        await self.put(ws, base.AUDIO * 65 + base.QUIET * 28)
        await asyncio.wait_for(entered.wait(), 1)
        await ws.send_json(dict(type="interrupt", ack=4))
        events = await self.collect(ws, "barge_in")
        self.assertEqual(events[-1]["ack"], 4)
        await asyncio.sleep(0.02)
        await ws.send_json(dict(type="interrupt", ack=5))
        self.assertEqual((await ws.receive_json())["ack"], 5)
