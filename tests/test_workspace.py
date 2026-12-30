"""Authenticated desk on real HTTP/WS sockets and SQLite, controlled TTS/STT."""

import asyncio
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from engine.server import app_for
from engine.workspace import HELP, REVIEW, Workspace
from tests.test_host import CHUNK, QUESTION, UTTERANCE

KEYS = {who: who * 32 for who in "abcd"}
BOT = "support"
DESK = "/v1/workspace/" + BOT
REMINDER = "Prépare une relance."


def member(tenant, status, role="operator"):
    # Same bot and order reference on purpose, even across tenants.
    return {
        "tenant": tenant,
        "bot": BOT,
        "role": role,
        "order": "same",
        "status": status,
        "daily_calls": 10,
    }


class Desk(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 20000 * 86400 + 100
        self.members = {
            "a": member("north", "packed"),
            "b": member("north", "shipped"),
            "c": member("south", "pending"),
            "d": member("south", "packed", "reader"),
        }
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.db = str(Path(temp) / "calls.db")
        self.heard = QUESTION

        async def transcribe(pcm, lang, preview=False):
            return self.heard, lang

        async def synthesize(text, voice, speed, style):
            # Two packets per phrase expose partial render acknowledgements.
            yield CHUNK
            yield CHUNK

        self.provider = SimpleNamespace(
            stt="fixture",
            llm="unused",
            transcribe=transcribe,
            answer=Mock(side_effect=AssertionError("unexpected fallback")),
        )
        self.addCleanup(self.provider.answer.assert_not_called)
        self.enterContext(
            patch.dict(os.environ, {"VOICE_PARTIALS": "0", "VOICE_EARLY_STT": "0"})
        )
        self.enterContext(patch("engine.session.synthesize", synthesize))
        self.enterContext(
            patch(
                "engine.session.voices",
                return_value=[
                    {
                        "id": "fixture",
                        "provider": "fixture",
                        "lang": "fr",
                        "gender": "female",
                        "available": True,
                    }
                ],
            )
        )
        await self.launch()

    async def launch(self):
        self.desk = Workspace(self.members, clock=lambda: self.now)
        app = app_for(KEYS, self.db, self.provider, host=self.desk)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def restart(self):
        await self.client.close()
        await self.launch()

    def auth(self, who):
        return {"Authorization": "Bearer " + KEYS[who]}

    async def request(self, who="a", body=None, *, path=DESK, status=200, method=None):
        verb = method or ("GET" if body is None else "POST")
        async with self.client.request(
            verb, path, json=body, headers=self.auth(who)
        ) as res:
            self.assertEqual(res.status, status, await res.text())
            if status == 200:
                return await res.json()

    async def ticket(self, who="a", *, status=200, **extra):
        data = await self.request(
            who,
            {"botId": BOT, "mode": "call", "consent": True, **extra},
            path="/v1/tickets",
            status=status,
        )
        if data:
            self.assertEqual(data["account"], who)
            return data["ticket"]

    async def connect(self, who="a", *, ticket=None, rejected=None, mode="call"):
        token = ticket or await self.ticket(
            who, mode=mode, account="c", tenant="south", role="operator"
        )
        ws = await self.client.ws_connect("/v1/voice/" + BOT)
        await ws.send_json(
            {
                "type": "hello",
                "ticket": token,
                "mode": mode,
                "lang": "fr",
                "sampleRate": 16000,
                "voice": "fixture",
                "account": "c",
                "tenant": "south",
                "role": "operator",
                "callId": "forged",
            }
        )
        if rejected:
            self.assertEqual((await ws.receive(timeout=2)).data, rejected)
            return
        ready = await ws.receive_json(timeout=2)
        self.assertEqual(ready["type"], "ready")
        self.assertNotEqual(ready["callId"], "forged")
        return ws

    async def send_audio(self, ws):
        for i in range(0, len(UTTERANCE), 6400):
            await ws.send_bytes(UTTERANCE[i : i + 6400])

    async def turn(self, who, text, *, proof="all", before_ack=None):
        self.heard = text
        ws = await self.connect(who)
        replies = []
        index = 0
        try:
            await self.send_audio(ws)
            async with asyncio.timeout(3):
                while True:
                    event = await ws.receive_json()
                    kind = event["type"]
                    if kind == "reply":
                        replies.append(event["text"])
                    if kind == "audio":
                        self.assertEqual(await ws.receive_bytes(), CHUNK)
                        index += 1
                        if index == 1 and before_ack:
                            before_ack()
                        if proof == "all" or (proof == "first" and index == 1):
                            await ws.send_json({"type": "rendered", "id": event["id"]})
                        if proof == "cancel":
                            await ws.send_json({"type": "interrupt", "ack": 42})
                            await ws.send_json({"type": "rendered", "id": event["id"]})
                        await ws.send_json({"type": "played", "id": event["id"]})
                    if kind == "barge_in":
                        self.assertEqual(proof, "cancel")
                        self.assertEqual(event["ack"], 42)
                        break
                    if kind == "drained":
                        self.assertNotEqual(proof, "cancel")
                        self.assertGreaterEqual(index, 2)
                        break
                    self.assertNotIn(kind, ("error", "notice"), event)
        finally:
            await ws.close()
        return " ".join(replies)

    async def propose(self, who="a"):
        self.assertEqual(await self.turn(who, REMINDER), REVIEW["fr"])
        missions = (await self.request(who))["missions"]
        self.assertEqual(len(missions), 1)
        self.assertEqual(missions[0]["state"], "review")
        return missions[0]["id"]

    async def test_configuration(self):
        with self.assertRaises(ValueError):
            Workspace(
                {"a": self.members["a"], "b": {**self.members["b"], "daily_calls": 11}}
            )
        for field, bad in (
            ("role", "admin"),
            ("daily_calls", True),
            ("tenant", "../x"),
        ):
            with self.assertRaises(ValueError):
                Workspace({"a": {**self.members["a"], field: bad}})
        with self.assertRaises(ValueError):
            app_for(
                KEYS,
                ":memory:",
                self.provider,
                host=Workspace({"a": self.members["a"]}),
            )

    async def test_ticket_identity_and_bot_acl(self):
        async with self.client.get(DESK) as response:
            self.assertEqual(response.status, 401)
        for route in ("workspace", "me", "learning"):
            await self.request(path=f"/v1/{route}/forged", status=403)
        for kwargs in ({"botId": "forged"}, {"direct": True}, {"consent": False}):
            await self.ticket(status=403, **kwargs)
        await self.request(body={"action": "remember", "account": "c"}, status=400)
        self.assertFalse((await self.request("c"))["memory"])
        self.assertEqual((await self.request())["callsRemaining"], 10)
        values = await asyncio.gather(*(self.turn(who, QUESTION) for who in "abc"))
        self.assertEqual(values, ["Prête.", "Expédiée.", "En préparation."])
        self.assertEqual((await self.request("a"))["callsRemaining"], 8)
        self.assertEqual((await self.request("c"))["callsRemaining"], 9)
        self.assertEqual(await self.turn("d", REMINDER), HELP["fr"])
        self.assertEqual((await self.request("d"))["missions"], [])

    async def test_scope_and_concurrent_approval(self):
        uid = await self.propose()
        accept = {"action": "approve", "id": uid}
        for who in "bcd":
            self.assertEqual((await self.request(who))["missions"], [])
            await self.request(who, accept, status=403 if who == "d" else 409)
        for invalid in (
            {**accept, "order": "other"},
            {**accept, "action": "pay"},
            {"action": "approve"},
        ):
            await self.request(body=invalid, status=400)
        await self.request(body={"action": "complete", "id": uid}, status=409)

        async def submit():
            async with self.client.post(DESK, headers=self.auth("a"), json=accept) as r:
                return r.status

        self.assertCountEqual(await asyncio.gather(submit(), submit()), [200, 409])
        await self.restart()
        task = (await self.request())["missions"][0]
        self.assertEqual(
            (task["id"], task["state"], task["expiresAt"]),
            (uid, "open", self.now + 604800),
        )
        done = {"action": "complete", "id": uid}
        self.assertEqual(
            (await self.request(body=done))["missions"][0]["state"], "done"
        )
        await self.request(body=done, status=409)
        self.now += 600
        await self.restart()
        self.assertEqual((await self.request())["missions"], [])

    async def test_declined_and_expired_requests_cannot_replay(self):
        uid = await self.propose()
        await self.request(body={"action": "decline", "id": uid})
        await self.turn("a", REMINDER)
        old = (await self.request())["missions"][0]
        self.assertEqual((old["id"], old["state"]), (uid, "declined"))
        await self.request(body={"action": "approve", "id": uid}, status=409)
        self.now += 600
        fresh = await self.propose()
        self.assertNotEqual(uid, fresh)
        await self.request(body={"action": "approve", "id": uid}, status=409)
        self.now += 600
        await self.request(body={"action": "approve", "id": fresh}, status=409)
        self.desk.purge()
        self.assertEqual(
            self.desk.db.execute("SELECT COUNT(*) FROM desk.missions").fetchone()[0], 0
        )

    async def test_restart_expiry_memory_is_opt_in(self):
        await self.turn("a", QUESTION)
        self.assertFalse((await self.request())["memory"])
        await self.request(body={"action": "remember"})
        await self.request("b", {"action": "remember"})
        await self.turn("a", QUESTION)
        await self.restart()
        self.assertTrue((await self.request())["canResume"])
        self.assertFalse((await self.request("b"))["canResume"])
        self.assertFalse((await self.request("c"))["memory"])
        self.now += 86399
        self.assertEqual(await self.turn("a", "Et maintenant ?"), "Prête.")
        self.assertEqual(await self.turn("b", "Et maintenant ?"), HELP["fr"])
        self.now += 1
        await self.restart()
        self.assertFalse((await self.request())["canResume"])
        self.assertEqual(await self.turn("a", "Et maintenant ?"), HELP["fr"])
        self.assertEqual(
            self.desk.db.execute("SELECT COUNT(ref) FROM desk.memory").fetchone()[0], 0
        )
        await self.request(body={"action": "forget"})
        self.assertFalse((await self.request())["memory"])

    async def test_no_receipt_for_unrendered_or_cancelled_speech(self):
        await self.request(body={"action": "remember"})
        for proof in ("none", "cancel", "first"):
            with self.subTest(proof=proof):
                await self.turn("a", QUESTION, proof=proof)
                await self.turn("a", REMINDER, proof=proof)
                state = await self.request()
                self.assertFalse(state["canResume"])
                self.assertEqual(state["missions"], [])

    async def test_role_revocation_during_render_and_before_approval(self):
        def revoke():
            self.desk.members["a"] = replace(self.desk.members["a"], role="reader")

        await self.turn("a", REMINDER, before_ack=revoke)
        self.desk.members["a"] = replace(self.desk.members["a"], role="operator")
        self.assertEqual((await self.request())["missions"], [])
        uid = await self.propose()
        self.members["a"]["role"] = "reader"
        await self.restart()
        self.assertEqual((await self.request())["missions"], [])
        await self.request(body={"action": "approve", "id": uid}, status=403)

    async def test_order_switch_while_speaking(self):
        def change_order():
            self.desk.members["a"] = replace(self.desk.members["a"], order="another")

        await self.turn("a", REMINDER, before_ack=change_order)
        self.assertEqual((await self.request())["missions"], [])

    async def test_quota_shared_atomic_durable_and_daily(self):
        for who in "ab":
            self.members[who]["daily_calls"] = 1
        await self.restart()
        await self.ticket(mode="dictation")
        await self.ticket(mode="preview")

        async def reserve(who):
            async with self.client.post(
                "/v1/tickets",
                headers=self.auth(who),
                json={"mode": "call", "consent": True, "botId": BOT},
            ) as res:
                return res.status

        self.assertCountEqual(
            await asyncio.gather(reserve("a"), reserve("b")), [200, 429]
        )
        await self.restart()
        for who in "ab":
            self.assertEqual((await self.request(who))["callsRemaining"], 0)
            await self.ticket(who, status=429)
        await self.ticket("c")
        self.now += 86400
        self.assertEqual((await self.request())["callsRemaining"], 1)
        await self.ticket("b")

    async def test_delete_is_scoped_revokes_tickets_and_preserves_totals(self):
        for who in "abc":
            await self.request(who, {"action": "remember"})
            await self.turn(who, QUESTION)
            await self.propose(who)
        token = await self.ticket()
        ws = await self.connect()
        remaining = (await self.request())["callsRemaining"]

        async def closed():
            msg = await ws.receive(timeout=2)
            self.assertEqual((msg.type, msg.data), (WSMsgType.CLOSE, 4403))
            await ws.close()

        await asyncio.gather(self.request(path="/v1/me", method="DELETE"), closed())
        await self.connect(ticket=token, rejected=4401)
        await self.restart()
        state = await self.request()
        self.assertFalse(state["memory"])
        self.assertEqual(state["missions"], [])
        self.assertEqual(state["callsRemaining"], remaining)
        for who in "bc":
            self.assertTrue((await self.request(who))["canResume"])
            self.assertEqual(len((await self.request(who))["missions"]), 1)

    async def test_tenant_reassignment_requires_deletion(self):
        await self.request(body={"action": "remember"})
        await self.turn("a", QUESTION)
        await self.client.close()
        self.members["a"]["tenant"] = "south"
        with self.assertRaises(ValueError):
            await self.launch()
        self.members["a"]["tenant"] = "north"
        await self.launch()
        await self.request(path="/v1/me", method="DELETE")
        self.members["a"]["tenant"] = "south"
        await self.restart()
        state = await self.request()
        self.assertFalse(state["memory"])
        self.assertEqual(state["missions"], [])

    async def test_dictation_cannot_submit_or_open_another_mode(self):
        self.heard = REMINDER
        ws = await self.connect("a", mode="dictation")
        try:
            await self.send_audio(ws)
            async with asyncio.timeout(3):
                while True:
                    event = await ws.receive_json()
                    self.assertNotIn(
                        event["type"], ("audio", "final", "reply", "error", "notice")
                    )
                    if event["type"] == "draft":
                        self.assertEqual(event["text"], REMINDER)
                        break
        finally:
            await ws.close()
        token = await self.ticket(mode="dictation")
        await self.connect(ticket=token, mode="call", rejected=4403)
        await self.connect(ticket=token, mode="dictation", rejected=4401)
        state = await self.request()
        self.assertEqual(state["missions"], [])
        self.assertEqual(state["callsRemaining"], 10)

    async def test_lowering_budget_does_not_issue_new_credits(self):
        await self.ticket("a")
        await self.ticket("b")
        for who in "ab":
            self.members[who]["daily_calls"] = 1
        await self.restart()
        self.assertEqual((await self.request())["callsRemaining"], 0)
        await self.ticket(status=429)
        self.assertEqual((await self.request("c"))["callsRemaining"], 10)

    async def test_open_mission_expires_on_restart(self):
        uid = await self.propose()
        await self.request(body={"action": "approve", "id": uid})
        self.now += 604799
        await self.restart()
        self.assertEqual((await self.request())["missions"][0]["id"], uid)
        self.now += 1
        await self.restart()
        self.assertEqual((await self.request())["missions"], [])
        await self.request(body={"action": "complete", "id": uid}, status=409)

    async def test_reauthentication_rebinds_after_erasure(self):
        await self.request(path="/v1/me", method="DELETE")
        await self.ticket()
        await self.client.close()
        self.members["a"]["tenant"] = "south"
        with self.assertRaises(ValueError):
            await self.launch()

    async def test_ticket_rechecks_bot_membership(self):
        token = await self.ticket()
        self.desk.members["a"] = replace(self.desk.members["a"], bot="other")
        await self.connect(ticket=token, rejected=4403)
        await self.request(status=403)

    async def test_delete_while_body_arrives(self):
        from aiohttp.web import Request

        enter, release = asyncio.Event(), asyncio.Event()
        original = Request.json

        async def hold(request):
            enter.set()
            await release.wait()
            return await original(request)

        with patch.object(Request, "json", hold):
            post = asyncio.create_task(
                self.request(body={"action": "remember"}, status=409)
            )
            await asyncio.wait_for(enter.wait(), timeout=3)
            try:
                await self.request(path="/v1/me", method="DELETE")
            finally:
                release.set()
            await post
        self.assertFalse((await self.request())["memory"])
