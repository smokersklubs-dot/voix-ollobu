"""Loopback HTTP/WS contract of the optional read-only application host."""

import asyncio
import os
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from engine.audio import wav
from engine.host import FinalTurn
from engine.server import app_for
from examples.orders import OrderDesk

KEYS = {"alpha": "a" * 32, "beta": "b" * 32}
QUESTION = "Où est ma commande ?"
ANSWERS = {"alpha": "Votre commande est prête.", "beta": "Votre commande est en route."}
TONE = struct.pack("<16h", *([2200] * 8 + [-2200] * 8)) * 20
QUIET = bytes(640)
UTTERANCE = TONE * 20 + QUIET * 40
CHUNK = wav(TONE * 4)


class HostNetwork(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.desk = OrderDesk()
        self.addCleanup(self.desk.close)
        self.read = self.enterContext(
            patch.object(self.desk, "read", wraps=self.desk.read)
        )
        self.recognized = QUESTION
        self.transcribed = asyncio.Event()
        self.spoken = []

        async def transcribe(pcm, lang, preview=False):
            if preview:
                return "Hypothèse provisoire", lang
            self.transcribed.set()
            return self.recognized, lang

        async def synthesize(text, voice, speed, style):
            self.spoken.append(text)
            yield CHUNK

        self.provider = SimpleNamespace(
            stt="whisper.cpp",
            llm="forbidden",
            transcribe=transcribe,
            answer=Mock(side_effect=AssertionError("unexpected LLM fallback")),
        )
        self.enterContext(
            patch.dict(os.environ, {"VOICE_EARLY_STT": "1", "VOICE_PARTIALS": "1"})
        )
        self.enterContext(patch("engine.session.synthesize", synthesize))
        self.enterContext(
            patch(
                "engine.session.voices",
                return_value=[
                    {
                        "id": "test-fr",
                        "provider": "fixture",
                        "lang": "fr",
                        "gender": "female",
                        "available": True,
                    }
                ],
            )
        )
        app = app_for(KEYS, ":memory:", self.provider, host=self.desk)
        self.http = TestClient(TestServer(app))
        await self.http.start_server()
        self.addAsyncCleanup(self.http.close)
        self.addCleanup(self.provider.answer.assert_not_called)

    def auth(self, account="alpha"):
        return {"Authorization": "Bearer " + KEYS[account]}

    async def ticket(
        self, account="alpha", mode="call", bot="support", expect=200, **extra
    ):
        body = dict(consent=True, botId=bot, **extra)
        if mode is not None:
            body["mode"] = mode
        async with self.http.post(
            "/v1/tickets", headers=self.auth(account), json=body
        ) as response:
            self.assertEqual(response.status, expect)
            if expect == 200:
                data = await response.json()
                self.assertEqual(data["account"], account)
                return data["ticket"]

    async def connect(
        self, account="alpha", mode="call", ticket=None, bot="support", expect=None
    ):
        token = ticket or await self.ticket(account, mode, bot)
        ws = await self.http.ws_connect("/v1/voice/" + bot)
        # Client-supplied identity hints must not change the ticket's principal.
        await ws.send_json(
            {
                "type": "hello",
                "ticket": token,
                "sampleRate": 16000,
                "mode": mode,
                "lang": "fr",
                "voice": "test-fr",
                "account": "beta",
                "callId": "client",
            }
        )
        if expect:
            await self.closed(ws, expect)
            return
        ready = await ws.receive_json(timeout=2)
        self.assertEqual(ready["type"], "ready")
        self.assertEqual(ready["mode"], mode)
        self.assertNotEqual(ready["callId"], "client")
        if mode == "call":
            self.assertEqual(ready["llm"], "host")
        return ws, ready["callId"]

    async def closed(self, ws, code):
        event = await ws.receive(timeout=2)
        self.assertEqual(event.type, WSMsgType.CLOSE, event)
        self.assertEqual(event.data, code)

    async def send(self, ws, pcm=UTTERANCE):
        for start in range(0, len(pcm), 6400):
            await ws.send_bytes(pcm[start : start + 6400])

    async def through(self, ws, until):
        events = []
        async with asyncio.timeout(3):
            while True:
                event = await ws.receive_json()
                events.append(event)
                if event["type"] == "audio":
                    self.assertEqual(await ws.receive_bytes(), CHUNK)
                    # Only return flow-control credit. This is not a render.
                    await ws.send_json({"type": "played", "id": event["id"]})
                if event["type"] == until:
                    return events

    async def test_same_bot_concurrent_accounts_server_identity(self):
        async def run(account):
            ws, call_id = await self.connect(account)
            await self.send(ws)
            events = await self.through(ws, "drained")
            self.assertFalse(events[-1]["renderConfirmed"])
            for kind, expected in (
                ("final", QUESTION),
                ("reply", ANSWERS[account]),
                ("audio", ANSWERS[account]),
            ):
                self.assertEqual(
                    [e["text"] for e in events if e["type"] == kind], [expected]
                )
            self.assertTrue(
                any("hostMs" in e for e in events if e["type"] == "metrics")
            )
            return FinalTurn(
                account, "support", call_id, events[-1]["turn"], "fr", QUESTION
            )

        expected = await asyncio.gather(run("alpha"), run("beta"))
        self.assertNotEqual(expected[0].call_id, expected[1].call_id)
        self.assertCountEqual([c.args[0] for c in self.read.await_args_list], expected)
        self.assertCountEqual(self.spoken, ANSWERS.values())

    async def test_no_bot_or_transport_substitution(self):
        await self.ticket(bot="admin", expect=403)
        await self.ticket(mode=None, expect=403)
        await self.ticket(direct=True, expect=403)
        await self.connect(ticket=await self.ticket(), bot="admin", expect=4401)
        await self.connect(ticket=await self.ticket(mode="dictation"), expect=4403)
        token = await self.ticket()
        self.desk.permissions.remove(("alpha", "support"))
        await self.connect(ticket=token, expect=4403)
        await self.ticket(expect=403)
        self.read.assert_not_awaited()

    async def test_no_host_access_for_dictation_preview_and_local_control(self):
        ws, _ = await self.connect(mode="dictation")
        await self.send(ws)
        events = await self.through(ws, "metrics")
        self.assertEqual([e["text"] for e in events if "text" in e], [QUESTION])
        self.assertIn("draft", {e["type"] for e in events})
        self.assertNotIn("final", {e["type"] for e in events})
        self.assertEqual(self.spoken, [])
        await ws.close()

        preview, _ = await self.connect(mode="preview")
        await preview.send_json({"type": "preview", "text": QUESTION})
        await self.through(preview, "drained")
        self.assertEqual(self.spoken, [QUESTION])
        await preview.close()

        self.recognized = "Tu m’entends ?"
        call, _ = await self.connect()
        await self.send(call)
        events = await self.through(call, "drained")
        self.assertEqual(
            [e["name"] for e in events if e["type"] == "control"], ["contact"]
        )
        self.read.assert_not_awaited()

    async def test_partial_and_discarded_early_recognition_stay_local(self):
        ws, call_id = await self.connect()
        await self.send(ws, TONE * 60)
        events = await self.through(ws, "partial")
        self.assertEqual(events[-1]["text"], "Hypothèse provisoire")
        self.read.assert_not_awaited()
        self.recognized = "Préparation abandonnée"
        await self.send(ws, QUIET * 8)
        await asyncio.wait_for(self.transcribed.wait(), 2)
        self.read.assert_not_awaited()
        self.recognized = QUESTION
        await self.send(ws, TONE * 15 + QUIET * 40)
        events = await self.through(ws, "drained")
        self.read.assert_awaited_once_with(
            FinalTurn("alpha", "support", call_id, events[-1]["turn"], "fr", QUESTION)
        )
        self.assertEqual(self.spoken, [ANSWERS["alpha"]])

    async def hold_first_read(self, ws):
        entered, cancelled, release, returned = (asyncio.Event() for _ in range(4))
        self.addCleanup(release.set)

        async def delayed(request):
            if entered.is_set():
                return ANSWERS[request.account]
            entered.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                # A non-cooperative dependency may still deliver an old answer.
                cancelled.set()
                await release.wait()
            returned.set()
            return "Ancienne réponse confidentielle."

        self.read.side_effect = delayed
        await self.send(ws)
        await self.through(ws, "final")
        await asyncio.wait_for(entered.wait(), 2)
        return cancelled, release, returned

    async def test_interrupt_discards_late_host_result_and_next_turn_works(self):
        ws, _ = await self.connect()
        cancelled, release, returned = await self.hold_first_read(ws)
        await ws.send_json({"type": "interrupt", "ack": 17})
        events = await self.through(ws, "barge_in")
        self.assertEqual(events[-1]["ack"], 17)
        await asyncio.wait_for(cancelled.wait(), 2)
        release.set()
        await asyncio.wait_for(returned.wait(), 2)
        await self.send(ws)
        events = await self.through(ws, "drained")
        self.assertEqual(
            [e["text"] for e in events if e["type"] == "reply"], [ANSWERS["alpha"]]
        )
        self.assertEqual(self.spoken, [ANSWERS["alpha"]])
        self.assertEqual(self.read.await_count, 2)

    async def test_revoke_during_read_closes_before_any_reply(self):
        ws, _ = await self.connect()
        _, release, returned = await self.hold_first_read(ws)
        self.desk.permissions.remove(("alpha", "support"))
        release.set()
        await asyncio.wait_for(returned.wait(), 2)
        await self.closed(ws, 4403)
        self.assertEqual(self.spoken, [])
        other, _ = await self.connect("beta")
        await self.send(other)
        await self.through(other, "drained")
        self.assertEqual(self.spoken, [ANSWERS["beta"]])

    async def test_disconnect_while_reading_never_synthesizes_late_text(self):
        ws, _ = await self.connect()
        cancelled, release, returned = await self.hold_first_read(ws)
        async with asyncio.timeout(3):
            closing = asyncio.create_task(ws.close())
            try:
                await cancelled.wait()
            finally:
                release.set()
                await closing
            await returned.wait()
        self.assertEqual(self.spoken, [])
        self.read.assert_awaited_once()

    async def test_host_failure_never_reaches_llm_tts_or_client_details(self):
        self.read.side_effect = [
            RuntimeError("confidential detail"),
            None,
            "  ",
            "x" * 501,
        ]
        for _ in range(4):
            ws, _ = await self.connect()
            await self.send(ws)
            events = await self.through(ws, "notice")
            self.assertEqual(events[-1]["key"], "call.hostFailed")
            self.assertNotIn("confidential detail", str(events))
            self.assertFalse(
                {"reply", "audio", "drained"} & {e["type"] for e in events}
            )
            await ws.close()
        self.assertEqual(self.read.await_count, 4)
        self.assertEqual(self.spoken, [])

    async def test_revoked_bot_preferences_and_session_are_inaccessible(self):
        ws, _ = await self.connect()
        path = "/v1/me/support"
        async with self.http.get(path, headers=self.auth()) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual((await response.json())["voice"], "test-fr")
        self.desk.permissions.remove(("alpha", "support"))
        async with self.http.get(path, headers=self.auth()) as response:
            self.assertEqual(response.status, 403)
            self.assertNotIn("test-fr", await response.text())
        await ws.send_bytes(TONE)
        await self.closed(ws, 4403)
        self.read.assert_not_awaited()
