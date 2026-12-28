"""Real WS/HTTP and SQLite, with a controlled transcript for each dictation."""

import asyncio
import unittest
from dataclasses import replace
from unittest.mock import patch

from aiohttp import web

from tests import test_workspace as fixtures
from tests.test_learning_v5 import CMD, FIXED, by_kind

PATH = "/v1/learning/" + fixtures.BOT


class Decisions(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = fixtures.Desk.asyncSetUp
    launch = fixtures.Desk.launch
    restart = fixtures.Desk.restart
    request = fixtures.Desk.request
    auth = fixtures.Desk.auth
    ticket = fixtures.Desk.ticket
    connect = fixtures.Desk.connect
    send_audio = fixtures.Desk.send_audio

    async def api(self, who, action=None, *, expected=200, **fields):
        data = {"action": action, **fields} if action else None
        return await self.request(who, data, path=PATH, status=expected)

    async def dictate(self, who):
        self.heard = CMD
        ws = await self.connect(who, mode="dictation")
        try:
            await self.send_audio(ws)
            async with asyncio.timeout(2):
                while True:
                    event = await ws.receive_json()
                    if event["type"] == "draft":
                        return event
                    self.assertNotIn(event["type"], ("audio", "reply", "error"))
        finally:
            await ws.close()

    async def propose(self, who):
        await self.api(who, "enable")
        for _ in range(3):
            draft = await self.dictate(who)
            self.assertEqual(draft["text"], CMD)
            report = await self.api(
                who, "feedback", id=draft["learningId"], correction="dupont"
            )
        return by_kind(report, "correction")["id"]

    async def test_reader_can_refuse_give_feedback_and_delete(self):
        self.assertNotIn("learningId", await self.dictate("d"))
        pid = await self.propose("d")
        report = await self.api("d")
        self.assertFalse(report["canDecide"])
        for action in ("accept", "apply", "keep"):
            await self.api("d", action, id=pid, expected=403)
        await self.api("d", "accept", id=pid, role="operator", expected=403)
        self.assertEqual(await self.api("d"), report)
        changed = await self.api("d", "reject", id=pid)
        self.assertEqual(by_kind(changed, "correction")["status"], "rejected")
        self.assertFalse(changed["canDecide"])
        await self.api("d", "erase")
        self.assertFalse((await self.api("d"))["enabled"])

    async def test_operators_are_never_granted_access_to_other_notebooks(self):
        own, other = await asyncio.gather(self.propose("a"), self.propose("c"))
        self.assertNotEqual(own, other)
        await self.api("b", "enable")
        for who in ("b", "c"):  # same organization, then another one
            await self.api(who, "accept", id=own, expected=409)
        self.assertFalse((await self.api("b"))["proposals"])
        self.assertEqual(by_kind(await self.api("c"), "correction")["id"], other)
        await self.request("a", path="/v1/learning/other", status=403)
        await self.api("a", "accept", id=own)
        await self.api("a", "apply", id=own)
        for _ in range(5):
            self.assertEqual((await self.dictate("a"))["text"], FIXED)
        kept = await self.api("a", "keep", id=own)
        self.assertEqual(by_kind(kept, "correction")["status"], "kept")
        await self.restart()
        self.assertEqual((await self.dictate("a"))["text"], FIXED)
        self.assertEqual((await self.dictate("c"))["text"], CMD)
        await self.request("a", method="DELETE", path="/v1/me")
        self.assertFalse((await self.api("a"))["enabled"])
        self.assertEqual(by_kind(await self.api("c"), "correction")["id"], other)

    def reassignment(self, who, **changes):
        original = web.Request.json

        async def change_member(request, *args, **kwargs):
            body = await original(request, *args, **kwargs)
            member = self.desk.members[who]
            self.desk.members[who] = replace(member, **changes)
            return body

        return patch.object(web.Request, "json", change_member)

    async def test_downgrade_while_receiving_body_cannot_apply(self):
        pid = await self.propose("a")
        approved = await self.api("a", "accept", id=pid)
        self.assertTrue(by_kind(approved, "correction")["canApply"])
        with self.reassignment("a", role="reader"):
            await self.api("a", "apply", id=pid, expected=403)
        blocked = await self.api("a")
        self.assertFalse(blocked["canDecide"])
        proposal = by_kind(blocked, "correction")
        self.assertFalse(proposal["canApply"])
        self.assertEqual(proposal["status"], "accepted")
        self.assertEqual((await self.dictate("a"))["text"], CMD)

    async def test_request_cannot_gain_another_tenant_or_a_newly_granted_role(self):
        for who, change in (("a", {"tenant": "south"}), ("d", {"role": "operator"})):
            pid = await self.propose(who)
            member = self.desk.members[who]

            with self.reassignment(who, **change):
                await self.api(who, "accept", id=pid, expected=403)
            self.desk.members[who] = member
            proposal = by_kind(await self.api(who), "correction")
            self.assertEqual(proposal["status"], "pending")

    async def test_role_reloaded_after_restart_keep_denied_rollback_allowed(self):
        pid = await self.propose("c")
        await self.api("c", "accept", id=pid)
        await self.api("c", "apply", id=pid)
        for _ in range(5):
            await self.dictate("c")
        self.assertTrue(by_kind(await self.api("c"), "correction")["canKeep"])
        self.members["c"]["role"] = "reader"
        await self.restart()
        proposal = by_kind(await self.api("c"), "correction")
        self.assertFalse(proposal["canKeep"])
        self.assertTrue(proposal["canRollback"])
        await self.api("c", "keep", id=pid, expected=403)
        result = await self.api("c", "rollback", id=pid)
        self.assertEqual(by_kind(result, "correction")["status"], "rolled_back")
        self.assertEqual((await self.dictate("c"))["text"], CMD)
