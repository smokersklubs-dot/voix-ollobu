"""Loopback HTTP+WS tests. Fake providers deliberately control network races."""

import asyncio
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import struct
from aiohttp.test_utils import TestClient, TestServer
from engine.server import app_for
from engine.audio import Endpoint, wav
from engine.local import local_url
from engine.providers import sentences, tidy
from scripts.qualify import distance, units

AUDIO = struct.pack(
    "<320h", *(int(4300 * math.sin(2 * math.pi * i / 32)) for i in range(320))
)
QUIET = bytes(640)
PACK = wav(AUDIO * 3)
KEYS = {"a": "a" * 32, "b": "b" * 32}
VOICES = [
    dict(id=k, provider=p, lang="en", gender="female", available=True)
    for k, p in (("one", "kokoro"), ("two", "flite"))
]


class Stub:
    stt = "fake"
    llm = "fake"

    def __init__(self):
        self.asked = []
        self.gate = None
        self.entered = asyncio.Event()

    async def transcribe(self, pcm, lang, preview=False):
        if preview:
            return "Interim", lang
        self.entered.set()
        if self.gate:
            try:
                await self.gate.wait()
            except asyncio.CancelledError:
                # A misbehaving service doesn't stop. The epoch still must block its result.
                await self.gate.wait()
        return "Final.", lang

    async def answer(self, text, lang, history):
        self.asked.append((text, lang, list(history)))
        yield "Hello."
        yield " Goodbye!"


class Audio(unittest.TestCase):
    def test_jitter_and_noise(self):
        vad = Endpoint()
        signal = QUIET * 5 + AUDIO * 17 + QUIET * 14 + AUDIO * 15 + QUIET * 38
        events = [
            k
            for i in range(0, len(signal), 254)
            for k, _ in vad.feed(signal[i : i + 254])
        ]
        self.assertEqual(events, ["start", "partial", "end"])
        self.assertFalse(list(vad.feed(bytes([255, 0, 10, 0]) * 160 * 50)))
        self.assertFalse(list(vad.feed(AUDIO * 2 + QUIET * 8)))

    def test_provider_restrictions(self):
        self.assertEqual(local_url("http://models:8766/"), "http://models:8766")
        for value in [
            "https://example.org",
            "http://example.org:8080",
            "http://127.0.0.1:8000/x",
            "http://name@127.0.0.1:8000",
            "http://169.254.169.254:80",
        ]:
            with self.assertRaises(ValueError):
                local_url(value)

    def test_metrics_and_punctuation(self):
        self.assertEqual(distance(units("Bonjour !", "fr"), units("bonsoir.", "fr")), 1)
        self.assertEqual(units(tidy("你好", "zh"), "zh"), list("你好"))
        self.assertEqual(tidy("[Music]", "en"), "")
        self.assertEqual(tidy("Hello", "en"), "Hello.")

    def test_duplicate_tokens_rejected(self):
        with self.assertRaises(ValueError):
            app_for({"a": "a" * 32, "b": "a" * 32}, ":memory:")


class Network(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "test.db")
        self.back = Stub()
        self.called = []
        self.fail = ""

        async def synth(text, voice, speed, style):
            self.called.append(voice)
            if voice == "one" and self.fail == "before":
                raise RuntimeError("before")
            yield PACK
            if voice == "one" and self.fail == "after":
                raise RuntimeError("after")
            await asyncio.sleep(0.003)
            yield PACK

        for p in (
            patch("engine.session.synthesize", synth),
            patch("engine.session.voices", return_value=VOICES),
            patch.dict(os.environ, {"VOICE_PARTIALS": "1"}),
        ):
            p.start()
            self.addCleanup(p.stop)
        await self.start()

    async def start(self):
        self.http = TestClient(TestServer(app_for(KEYS, self.db, self.back)))
        await self.http.start_server()
        self.addAsyncCleanup(self.http.close)

    def auth(self, a):
        return {"Authorization": "Bearer " + KEYS[a]}

    async def ticket(self, a="a", bot="demo", mode="call", **scope):
        r = await self.http.post(
            "/v1/tickets",
            json=dict(botId=bot, consent=True, mode=mode, **scope),
            headers=self.auth(a),
        )
        self.assertEqual(r.status, 200)
        return (await r.json())["ticket"]

    async def call(
        self, mode="call", a="a", ticket=None, bot="demo", voice="one", expect=None
    ):
        ws = await self.http.ws_connect("/v1/voice/" + bot)
        await ws.send_json(
            dict(
                type="hello",
                mode=mode,
                lang="en",
                voice=voice,
                sampleRate=16000,
                ticket=ticket or await self.ticket(a, bot, mode=mode),
            )
        )
        if expect:
            msg = await ws.receive(timeout=2)
            self.assertEqual(msg.data, expect)
            return
        ready = await ws.receive_json(timeout=1)
        self.assertEqual(ready["type"], "ready")
        self.assertTrue(ready["captureAck"])
        self.assertEqual(ready["captureEpoch"], 0)
        return ws

    async def put(self, ws, audio):
        for i in range(0, len(audio), 6400):
            await ws.send_bytes(audio[i : i + 6400])

    async def collect(self, ws, stop, ack=True):
        arr = []
        async with asyncio.timeout(3):
            while True:
                data = await ws.receive_json()
                arr.append(data)
                if data["type"] == "audio":
                    self.assertEqual(await ws.receive_bytes(), PACK)
                    if ack:
                        for k in ["rendered", "played"]:
                            await ws.send_json(dict(type=k, id=data["id"]))
                if data["type"] == stop:
                    return arr

    async def test_scoped_ticket_cannot_change_modes_or_replay(self):
        for issued in ("dictation", "preview", "call"):
            for requested in ("dictation", "preview", "call"):
                if requested != issued:
                    token = await self.ticket(mode=issued)
                    await self.call(requested, ticket=token, expect=4403)
                    await self.call(issued, ticket=token, expect=4401)
        ws = await self.http.ws_connect("/v1/voice/demo")
        await ws.send_json(
            dict(
                type="hello",
                ticket=await self.ticket(mode="call"),
                sampleRate=16000,
                mode="call",
                direct=True,
            )
        )
        self.assertEqual((await ws.receive(timeout=2)).data, 4403)
        self.assertFalse(self.called)

    async def test_scoped_preview_exactly_once(self):
        text = "Bonjour, comment ça va ?"
        token = await self.ticket(mode="preview", text=text)
        ws = await self.call("preview", ticket=token)
        await ws.send_json(dict(type="preview", text=text))
        await self.collect(ws, "drained")
        await ws.send_json(dict(type="preview", text=text))
        self.assertEqual((await ws.receive(timeout=2)).data, 4403)
        self.assertEqual(len(self.called), 1)

    async def test_scoped_preview_rejects_substitution(self):
        token = await self.ticket(mode="preview", text="你好")
        ws = await self.call("preview", ticket=token)
        await ws.send_json(dict(type="preview", text="你好！"))
        self.assertEqual((await ws.receive(timeout=2)).data, 4403)
        self.assertFalse(self.called)

    async def test_malformed_and_legacy_scopes_in_strict_mode(self):
        with patch.dict(os.environ, {"VOICE_REQUIRE_SCOPE": "1"}):
            for bad in (
                {},
                {"mode": None},
                {"mode": "bad"},
                {"text": "Hi"},
                {"mode": "call", "text": "Hi"},
                {"mode": "preview", "text": 1},
                {"mode": "preview", "text": " "},
                {"mode": "preview", "text": "a" * 361},
                {"mode": "dictation", "direct": True},
                {"mode": "call", "direct": 1},
            ):
                r = await self.http.post(
                    "/v1/tickets",
                    json=dict(botId="demo", consent=True, **bad),
                    headers=self.auth("a"),
                )
                self.assertEqual(r.status, 400, bad)
            token = await self.ticket(mode="dictation")
            ws = await self.call("dictation", ticket=token)
            await ws.close()

    async def test_legacy_requires_explicit_opt_in(self):
        async def old():
            return await self.http.post(
                "/v1/tickets",
                headers=self.auth("a"),
                json={"botId": "demo", "consent": True},
            )

        with patch.dict(os.environ):
            os.environ.pop("VOICE_REQUIRE_SCOPE", None)
            self.assertEqual((await old()).status, 400)
            os.environ["VOICE_REQUIRE_SCOPE"] = "0"
            response = await old()
            self.assertEqual(response.status, 200)
            ws = await self.call("preview", ticket=(await response.json())["ticket"])
            await ws.close()

    async def test_ticket_origin_consent_quota(self):
        self.assertEqual((await self.http.post("/v1/tickets", json={})).status, 401)
        self.assertEqual(
            (
                await self.http.post("/v1/tickets", headers=self.auth("a"), json={})
            ).status,
            403,
        )
        self.assertEqual(
            (
                await self.http.get(
                    "/v1/voices", headers={"Origin": "https://unknown.example"}
                )
            ).status,
            403,
        )
        ticket = await self.ticket()
        await self.call(ticket=ticket, bot="x", expect=4401)
        ticket = await self.ticket()
        await self.call(ticket=ticket)
        await self.call(ticket=ticket, expect=4401)
        await self.call()
        await self.call(expect=4429)
        for i in range(26):
            await self.ticket()
        r = await self.http.post(
            "/v1/tickets",
            headers=self.auth("a"),
            json=dict(consent=True, botId="x", mode="call"),
        )
        self.assertEqual(r.status, 429)
        await self.ticket("b")

    async def test_concurrent_accounts_delete_and_restart(self):
        x, y = await asyncio.gather(self.call(), self.call(a="b", voice="two"))
        await x.send_json(dict(type="configure", style="calm", speed=0.9))
        await self.collect(x, "configured")
        await y.send_json(dict(type="interrupt", ack=8))
        self.assertEqual((await self.collect(y, "barge_in"))[-1]["ack"], 8)

        async def get(a, path="/v1/me/demo"):
            return await (await self.http.get(path, headers=self.auth(a))).json()

        self.assertEqual((await get("a"))["style"], "calm")
        self.assertEqual((await get("b"))["voice"], "two")
        self.assertNotIn("interruptions", (await get("a", "/v1/metrics"))["totals"])
        self.assertEqual((await get("b", "/v1/metrics"))["totals"]["interruptions"], 1)
        ticket = await self.ticket()

        async def drain_close():
            self.assertEqual((await x.receive(timeout=2)).data, 4403)

        await asyncio.gather(
            self.http.delete("/v1/me", headers=self.auth("a")), drain_close()
        )
        self.assertEqual(await get("a"), {})
        await self.call(ticket=ticket, expect=4401)
        await y.close()
        await self.http.close()
        await self.start()
        self.assertEqual(await get("a"), {})
        self.assertEqual((await get("b"))["voice"], "two")

    async def test_dictation_preview_then_draft_only(self):
        ws = await self.call("dictation")
        await self.put(ws, AUDIO * 56)
        result = await self.collect(ws, "partial")
        self.assertEqual(
            [x["type"] for x in result],
            ["capture_ready", "listening", "vad", "partial"],
        )
        await self.put(ws, QUIET * 32)
        result = await self.collect(ws, "metrics")
        self.assertEqual([x["type"] for x in result], ["vad", "draft", "metrics"])
        self.assertFalse(self.back.asked)
        self.assertFalse(self.called)
        self.assertNotIn(b"Final", Path(self.db).read_bytes())

    async def test_late_final_after_manual_stop(self):
        ws = await self.call()
        self.back.gate = asyncio.Event()
        await self.put(ws, AUDIO * 20 + QUIET * 35)
        await asyncio.wait_for(self.back.entered.wait(), 1)
        await ws.send_json(dict(type="interrupt", ack=4))
        result = await self.collect(ws, "barge_in")
        self.assertEqual(result[-1]["ack"], 4)
        self.back.gate.set()
        await asyncio.sleep(0.02)
        await self.put(ws, QUIET)
        self.assertEqual(
            (await self.collect(ws, "listening"))[0]["type"], "capture_ready"
        )
        self.assertFalse(self.back.asked)

    async def test_voice_interruption_with_old_credit_in_flight(self):
        ws = await self.call()
        await self.put(ws, AUDIO * 25 + QUIET * 36)
        first = (await self.collect(ws, "audio", False))[-1]
        await self.put(ws, AUDIO * 8)
        arr = await self.collect(ws, "barge_in", False)
        self.assertNotIn("drained", [e["type"] for e in arr])
        await ws.send_json(dict(type="played", id=first["id"]))
        await self.put(ws, AUDIO * 14 + QUIET * 36)
        arr = await self.collect(ws, "drained")
        self.assertTrue(arr[-1]["renderConfirmed"])
        self.assertTrue(all(x["turn"] > first["turn"] for x in arr))
        self.assertEqual(self.back.asked[-1][-1], [])

    async def test_relay_before_audio_and_cache(self):
        self.fail = "before"
        ws = await self.call("preview")
        await ws.send_json(dict(type="preview", text="Hello"))
        arr = await self.collect(ws, "drained")
        self.assertEqual(arr[0]["key"], "call.fallback")
        self.assertEqual(arr[1]["voice"], "two")
        await ws.send_json(dict(type="configure", voice="two"))
        await self.collect(ws, "configured")
        await ws.send_json(dict(type="preview", text="Hello"))
        await self.collect(ws, "drained")
        self.assertEqual(self.called, ["one", "two"])

    async def test_partial_tts_failure_does_not_repeat(self):
        self.fail = "after"
        ws = await self.call("preview")
        await ws.send_json(dict(type="preview", text="Hello"))
        result = await self.collect(ws, "barge_in", False)
        self.assertEqual(self.called, ["one"])
        self.assertEqual(result[-2]["key"], "call.ttsFailed")

    async def test_credit_proof_and_mute(self):
        ws = await self.call()
        await self.put(ws, AUDIO * 24 + QUIET * 36)
        arr = await self.collect(ws, "metrics", False)
        ids = [e["id"] for e in arr if e["type"] == "audio"]
        self.assertEqual(len(ids), 4)
        self.assertNotIn("renderAckMs", arr[-1])
        await ws.send_json(dict(type="played", id=ids[-1]))
        await asyncio.sleep(0.05)
        for n in ids[:-1]:
            await ws.send_json(dict(type="played", id=n))
        await ws.send_json(dict(type="mute", on=True, ack=1))
        self.assertEqual((await ws.receive_json(timeout=1))["type"], "barge_in")
        await self.put(ws, AUDIO * 12)
        await ws.send_json(dict(type="mute", on=False))
        await self.put(ws, QUIET)
        self.assertEqual(
            (await self.collect(ws, "listening"))[0]["type"], "capture_ready"
        )

    async def test_receipt_requires_fresh_unmuted_pcm_per_capture_epoch(self):
        ws = await self.call()

        async def confirm(epoch):
            # A config round trip is an ordering barrier. No pending capture
            # evidence may precede it, even after PCM sent while muted.
            await ws.send_json(dict(type="configure", voice="one"))
            self.assertEqual((await ws.receive_json(timeout=1))["type"], "configured")
            await self.put(ws, QUIET * 2)
            events = await self.collect(ws, "listening")
            self.assertEqual(
                [(e["type"], e["captureEpoch"]) for e in events],
                [("capture_ready", epoch), ("listening", epoch)],
            )
            await self.put(ws, QUIET)

        await confirm(0)
        await ws.send_json(dict(type="mute", on=True, captureEpoch=1, ack=5))
        self.assertEqual((await ws.receive_json(timeout=1))["ack"], 5)
        await self.put(ws, AUDIO * 5)
        await ws.send_json(dict(type="mute", on=False, captureEpoch=2))
        await confirm(2)
        await ws.send_json(dict(type="interrupt", captureEpoch=3, ack=6))
        self.assertEqual((await ws.receive_json(timeout=1))["ack"], 6)
        await confirm(3)
        await ws.close()
        ws = await self.call()
        await confirm(0)

    async def test_reject_invalid_or_stale_capture_epoch(self):
        for epoch in (True, "2", 2**53, -1, 0, 1):
            with self.subTest(epoch=epoch):
                ws = await self.call()
                await ws.send_json(dict(type="mute", on=True, captureEpoch=1))
                self.assertEqual((await ws.receive_json(timeout=1))["type"], "barge_in")
                await ws.send_json(dict(type="mute", on=False, captureEpoch=epoch))
                self.assertEqual((await ws.receive(timeout=1)).data, 4400)

    async def test_sse_sentences(self):
        async def tokens():
            for x in [
                "<think>",
                "hidden.",
                "</think>Ça va ?",
                " Très bien.",
                " 下一句。",
            ]:
                yield x

        self.assertEqual(
            [x async for x in sentences(tokens())],
            ["Ça va ?", "Très bien.", "下一句。"],
        )

    async def test_invalid_frame(self):
        ws = await self.call()
        await ws.send_bytes(b"x")
        self.assertEqual((await ws.receive(timeout=1)).data, 4400)
