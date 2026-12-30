"""V14 local usage integration. Real SQLite, HTTP and WS. Synthetic PCM only."""

import asyncio
import calendar
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from engine.server import app_for
from engine.workspace import Workspace
from tests.test_service import PACK, QUIET, VOICES, Stub
from tests.test_workspace import BOT, KEYS, member

REPORT = "/v1/usage/" + BOT
START = calendar.timegm((2026, 12, 1, 0, 0, 0))
NEXT = calendar.timegm((2027, 1, 1, 0, 0, 0))
EXPIRY = calendar.timegm((2028, 1, 1, 0, 0, 0))


def plan(**pairs):
    return {
        "modes": ["call", "preview", "dictation"],
        "expires_at": EXPIRY,
        "max_parallel": 3,
        "monthly_sessions": 12,
        "monthly_input_seconds": 10,
        "monthly_preview_chars": 6,
        **pairs,
    }


class Allowances(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = START + 12
        self.path = str(Path(self.enterContext(tempfile.TemporaryDirectory())) / "db")
        self.members = {
            "a": member("north", "packed"),
            "b": member("north", "shipped", "reader"),
            "c": member("south", "packed"),
            "d": member("legacy", "packed"),
        }
        self.synthesized = []

        async def synthesize(text, voice, speed, style):
            self.synthesized.append(text)
            yield PACK

        self.enterContext(patch("engine.session.voices", return_value=VOICES))
        self.enterContext(patch("engine.session.synthesize", synthesize))
        self.enterContext(
            patch.dict(os.environ, VOICE_EARLY_STT="0", VOICE_PARTIALS="0")
        )

    async def launch(self, **overrides):
        for who in "ab":
            self.members[who]["plan"] = plan(**overrides)
        self.members["c"]["plan"] = plan()
        self.desk = Workspace(self.members, clock=lambda: self.now)
        app = app_for(KEYS, self.path, Stub(), host=self.desk)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    def auth(self, who):
        return {"Authorization": "Bearer " + KEYS[who]}

    async def report(self, who="a", *, status=200, path=REPORT):
        async with self.client.get(path, headers=self.auth(who)) as response:
            self.assertEqual(response.status, status)
            self.assertEqual(response.headers.get("Cache-Control"), "no-store")
            if status == 200:
                return await response.json()

    async def ticket(self, who="a", mode="call", status=200, **extra):
        data = {"mode": mode, "botId": BOT, "consent": True, **extra}
        async with self.client.post(
            "/v1/tickets", headers=self.auth(who), json=data
        ) as response:
            self.assertEqual(response.status, status)
            if status == 200:
                return (await response.json())["ticket"]

    async def connect(self, token, mode="call", voice="one"):
        ws = await self.client.ws_connect("/v1/voice/" + BOT)
        await ws.send_json(
            {
                "type": "hello",
                "mode": mode,
                "ticket": token,
                "voice": voice,
                "sampleRate": 16000,
                "lang": "en",
            }
        )
        msg = await ws.receive(timeout=2)
        if msg.type == WSMsgType.CLOSE:
            return msg.data
        self.assertEqual(msg.json()["type"], "ready")
        self.addAsyncCleanup(ws.close)
        return ws

    async def expect_close(self, ws, code):
        msg = await ws.receive(timeout=2)
        self.assertEqual((msg.type, msg.data), (WSMsgType.CLOSE, code))

    async def test_report_and_legacy(self):
        await self.launch(modes=["call"])
        async with self.client.get(REPORT) as r:
            self.assertEqual(r.status, 401)
        await self.report("b", status=403)
        await self.report(status=403, path="/v1/usage/other")
        await self.report(status=400, path=REPORT + "?tenant=south")
        await self.report("d", status=404)
        await self.ticket("d", mode="dictation")
        await self.ticket(
            "b", mode="dictation", status=403, tenant="south", plan=plan()
        )
        value = await self.report()
        self.assertEqual(value["modes"], ["call"])
        self.assertEqual((value["periodStart"], value["periodEnd"]), (START, NEXT))
        self.assertEqual(value["sessions"], {"limit": 12, "remaining": 12, "used": 0})
        self.assertNotIn("tenant", value)
        self.assertNotIn("account", value)

    async def test_disabled_or_mixed_plan_fails_closed(self):
        for bad in [
            None,
            {},
            plan(modes=["call", "call"]),
            plan(modes=["user"]),
            plan(modes=[{}]),
            plan(modes=[]),
            plan(expires_at="never"),
            plan(max_parallel=True),
            plan(monthly_sessions=1.5),
            plan(monthly_input_seconds=-1),
            plan(monthly_preview_chars=True),
            plan(extra=1),
        ]:
            with self.subTest(bad=bad), self.assertRaises((ValueError, TypeError)):
                Workspace({"a": {**self.members["a"], "plan": bad}})
        self.members["a"]["plan"] = plan()
        with self.assertRaises(ValueError):
            Workspace(self.members)

    async def test_pending_tickets_recheck_monthly_limit_at_admission(self):
        await self.launch(monthly_sessions=1)
        token1, token2 = await asyncio.gather(self.ticket(), self.ticket("b"))
        self.assertEqual((await self.report())["sessions"]["used"], 0)
        first, second, other = await asyncio.gather(
            self.connect(token1),
            self.connect(token2),
            self.connect(await self.ticket("c")),
        )
        self.assertIn(4429, (first, second))
        self.assertEqual(sum(not isinstance(x, int) for x in (first, second)), 1)
        self.assertFalse(other.closed)
        self.assertEqual((await self.report())["sessions"]["used"], 1)
        self.assertEqual((await self.report("c"))["sessions"]["used"], 1)
        await self.ticket("b", mode="preview", status=429)
        self.assertEqual(await self.connect(token1), 4401)
        await self.client.close()
        await self.launch(monthly_sessions=1)
        self.assertEqual((await self.report())["concurrent"]["used"], 0)
        self.assertEqual((await self.report())["sessions"]["remaining"], 0)
        await self.ticket(status=429)

    async def test_live_cap_release_and_malformed_settings(self):
        await self.launch(max_parallel=1)
        self.assertEqual(await self.connect(await self.ticket(), voice="absent"), 4400)
        token = await self.ticket("b")
        first = await self.connect(await self.ticket())
        self.assertEqual(await self.connect(token), 4429)
        self.assertEqual((await self.report())["concurrent"]["remaining"], 0)
        await self.ticket("b", status=429)
        await first.close()
        await self.connect(await self.ticket("b"))
        self.assertEqual((await self.report())["sessions"]["used"], 2)

    async def test_input_shared_per_second_and_muted_frames_ignored(self):
        await self.launch(monthly_input_seconds=1)
        first = await self.connect(await self.ticket())
        second = await self.connect(await self.ticket("b", "dictation"), "dictation")
        await first.send_json({"type": "mute", "on": True})
        self.assertEqual((await first.receive_json(timeout=2))["type"], "barge_in")
        await first.send_bytes(QUIET)
        await first.send_json({"type": "mute", "on": False})
        for i in range(5):
            await first.send_bytes(QUIET * 10)
        self.assertEqual((await first.receive_json(timeout=2))["type"], "capture_ready")
        self.assertEqual((await first.receive_json(timeout=2))["type"], "listening")
        await second.send_bytes(QUIET)
        await self.expect_close(second, 4429)
        # Exactly 16 000 unmuted samples were admitted. Even one more is refused.
        await first.send_bytes(b"\0\0")
        await self.expect_close(first, 4429)
        self.assertEqual((await self.report())["inputSecondsStarted"]["used"], 1)
        self.assertEqual((await self.report("c"))["inputSecondsStarted"]["used"], 0)
        await self.ticket("b", status=429)
        await self.ticket("b", mode="preview")

    async def test_preview_count_on_validated_request_only(self):
        await self.launch()
        invalid = await self.connect(
            await self.ticket("a", "preview", text="Bonjour"), "preview"
        )
        await invalid.send_json({"type": "preview", "text": "Autre"})
        await self.expect_close(invalid, 4403)
        stream = await self.connect(await self.ticket("b", "preview"), "preview")
        await stream.send_json({"type": "preview", "text": "  你好🍍  "})
        while True:
            msg = await stream.receive_json(timeout=2)
            if msg["type"] == "audio":
                self.assertEqual(await stream.receive_bytes(timeout=2), PACK)
                await stream.send_json({"type": "played", "id": msg["id"]})
            if msg["type"] == "drained":
                break
        await stream.send_json({"type": "preview", "text": "trop"})
        await self.expect_close(stream, 4429)
        self.assertEqual(self.synthesized, ["你好🍍"])
        self.assertEqual(
            (await self.report())["previewCharacters"],
            {"used": 3, "remaining": 3, "limit": 6},
        )
        self.assertEqual((await self.report("c"))["previewCharacters"]["used"], 0)
        self.assertNotIn(
            "你好", str(list(self.desk.db.execute("SELECT * FROM desk.traffic")))
        )

    async def test_previous_month_only_reports_verified_rows_to_operators(self):
        await self.launch()
        previous = REPORT + "/previous"
        await self.report(path=previous, status=404)
        ws = await self.connect(await self.ticket("b", "dictation"), "dictation")
        await ws.send_bytes(QUIET)
        await ws.receive_json(timeout=2)
        await ws.close()
        self.now = NEXT
        await self.client.close()
        await self.launch()
        await self.report("b", path=previous, status=403)
        await self.report("c", path=previous, status=404)
        self.assertEqual(
            await self.report(path=previous),
            {
                "periodStart": START,
                "periodEnd": NEXT,
                "sessions": 1,
                "inputSecondsStarted": 1,
                "previewCharacters": 0,
            },
        )

    async def test_invalid_pcm_and_overrun_before_first_sample(self):
        await self.launch(monthly_input_seconds=0)
        await self.ticket(mode="call", status=429)
        await self.ticket(mode="dictation", status=429)
        await self.ticket(mode="preview")
        await self.client.close()
        await self.launch()
        invalid = await self.connect(await self.ticket())
        await invalid.send_bytes(b"x")
        await self.expect_close(invalid, 4400)
        self.assertEqual((await self.report())["inputSecondsStarted"]["used"], 0)

    async def test_month_change_deletion_and_purge(self):
        await self.launch()
        stream = await self.connect(await self.ticket())
        await stream.send_bytes(QUIET)
        await stream.receive_json(timeout=2)
        await stream.receive_json(timeout=2)
        self.now = NEXT
        self.assertEqual((await self.report())["inputSecondsStarted"]["used"], 0)
        await stream.send_bytes(QUIET)
        await stream.send_json({"type": "interrupt"})
        self.assertEqual((await stream.receive_json(timeout=2))["type"], "barge_in")
        self.assertEqual((await self.report())["inputSecondsStarted"]["used"], 1)
        self.assertEqual((await self.report())["sessions"]["used"], 0)

        async def erase():
            async with self.client.delete("/v1/me", headers=self.auth("a")) as r:
                self.assertEqual(r.status, 200)

        await asyncio.gather(erase(), self.expect_close(stream, 4403))
        self.assertEqual((await self.report())["inputSecondsStarted"]["used"], 1)
        self.assertEqual((await self.report())["concurrent"]["used"], 0)
        self.now = calendar.timegm((2027, 2, 1, 0, 0, 0))
        self.desk.purge()
        self.assertEqual(
            self.desk.db.execute("SELECT COUNT(*) FROM desk.traffic").fetchone()[0], 1
        )
        self.now = calendar.timegm((2027, 3, 1, 0, 0, 0))
        self.desk.purge()
        self.assertEqual(
            self.desk.db.execute("SELECT COUNT(*) FROM desk.traffic").fetchone()[0], 0
        )

    async def test_unavailable_counters_fail_closed_without_debit(self):
        await self.launch()
        token = await self.ticket()
        current = await self.connect(await self.ticket())

        # Restrict only the temporary meter table, simulating a storage error.
        def unavailable(_action, name, _field, _db, _trigger):
            return sqlite3.SQLITE_DENY if name == "traffic" else sqlite3.SQLITE_OK

        self.desk.db.set_authorizer(unavailable)
        try:
            await self.report(status=503)
            await self.ticket(status=503)
            self.assertEqual(await self.connect(token), 4409)
            await current.send_bytes(QUIET)
            await self.expect_close(current, 4409)
        finally:
            self.desk.db.set_authorizer(None)
        report = await self.report()
        self.assertEqual(report["concurrent"]["used"], 0)
        self.assertEqual(report["sessions"]["used"], 1)
        self.assertEqual(report["inputSecondsStarted"]["used"], 0)

    async def test_expiration_blocks_pending_and_live_sessions(self):
        await self.launch()
        pending = await self.ticket()
        stream = await self.connect(await self.ticket())
        self.now = EXPIRY
        await self.ticket("b", status=403)
        self.assertEqual(await self.connect(pending), 4403)
        await stream.send_bytes(QUIET)
        await self.expect_close(stream, 4403)
        self.assertTrue((await self.report())["expired"])
