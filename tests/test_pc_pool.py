"""Loopback HTTP, WebSocket and SQLite. Neither model nor GPU is required."""

import asyncio
import json
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import WSMsgType, WSServerHandshakeError, web
from aiohttp.test_utils import TestClient, TestServer

from engine import pc
from engine.server import app_for


def auth(secret):
    return {"Authorization": "Bearer " + secret}


async def reply(ws, job, text, model=pc.MODEL):
    await ws.send_json(
        {"type": "result", "id": job["id"], "text": text, "model": model}
    )


class PcPool(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.keys = {a: secrets.token_urlsafe(32) for a in ("one", "two")}
        self.db = Path(self.enterContext(tempfile.TemporaryDirectory())) / "voice.db"
        self.cpu_started = asyncio.Event()
        self.cpu_cancelled = asyncio.Event()
        self.cpu_gate = asyncio.Event()
        self.cpu_gate.set()
        self.cpu_requests = []

        async def cpu(request):
            self.cpu_requests.append((request.path, await request.json()))
            self.cpu_started.set()
            try:
                await self.cpu_gate.wait()
            except asyncio.CancelledError:
                self.cpu_cancelled.set()
                raise
            body = "".join(
                "data: "
                + json.dumps({"choices": [{"delta": {"content": part}}]})
                + "\n\n"
                for part in ("Sur le", " VPS.")
            )
            return web.Response(
                text=body + "data: [DONE]\n\n", content_type="text/event-stream"
            )

        backend = web.Application()
        for path in ("/v1/chat/completions", "/internal/draft"):
            backend.router.add_post(path, cpu)
        endpoint = await self.enterAsyncContext(
            TestServer(backend, handler_cancellation=True)
        )
        self.addCleanup(self.cpu_gate.set)
        base = str(endpoint.make_url("/"))
        self.enterContext(
            patch.dict(
                os.environ,
                VOICE_PC_AGENT="1",
                VOICE_STT_URL=base,
                VOICE_LLM_URL=base,
                VOICE_MODEL=pc.MODEL,
                VOICE_LOW_LATENCY="1",
            )
        )
        # Make the order deterministic via events, not scheduler speed on CI.
        self.enterContext(patch.multiple(pc, HEDGE=0.01, DEADLINE=2))
        self.client = None
        await self.restart()

    async def restart(self, host=None):
        if self.client:
            await self.client.close()
        app = app_for(self.keys.copy(), self.db, host=host)
        self.client = await self.enterAsyncContext(TestClient(TestServer(app)))
        self.pool = app.get(pc.POOL_KEY)

    async def api(self, method, path, account="one", status=200, **kwargs):
        headers = kwargs.pop("headers", None)
        if headers is None:
            headers = auth(self.keys[account])
        async with self.client.request(
            method, "/v1/" + path, headers=headers, **kwargs
        ) as r:
            self.assertEqual(r.status, status, path)
            if status == 200:
                return await r.json()

    async def code(self, account="one"):
        return (await self.api("POST", "pc/pair", account))["code"]

    async def claim(self, code, status=200, **headers):
        return await self.api(
            "POST",
            "pc/link",
            status=status,
            json={"name": "Test PC"},
            headers={**auth(code), **headers},
        )

    async def pair(self, account="one"):
        return await self.claim(await self.code(account))

    async def denied_socket(self, secret, status=401):
        with self.assertRaises(WSServerHandshakeError) as error:
            await self.client.ws_connect("/v1/pc/ws", headers=auth(secret))
        self.assertEqual(error.exception.status, status)

    async def connect(self, link, account="one"):
        ws = await self.client.ws_connect("/v1/pc/ws", headers=auth(link["token"]))
        await ws.send_json({"type": "state", "model": pc.MODEL, "ready": True})
        async with asyncio.timeout(2):
            while not self.pool.peers[account].available():
                await asyncio.sleep(0.005)
        return ws

    async def ticket(self, account="one", status=200, **changes):
        body = {"consent": True, "mode": "call", "botId": "local", **changes}
        data = await self.api("POST", "tickets", account, status, json=body)
        if data:
            return data["ticket"]

    async def hello(self, ticket, **changes):
        ws = await self.client.ws_connect("/v1/voice/local")
        await ws.send_json(
            dict(type="hello", ticket=ticket, sampleRate=16000, mode="call", **changes)
        )
        return ws

    async def binding(self, link, account="one"):
        ws = await self.hello(await self.ticket(account, pcId=link["pcId"]))
        self.assertEqual((await ws.receive_json(timeout=2))["type"], "ready")
        (call,) = self.pool.state.clients[account]
        self.assertEqual(call.pc.identity, link["pcId"])
        return call.pc

    async def ask(self, binding, text="Bonjour", draft=False):
        async with asyncio.timeout(4):
            return [
                part
                async for part in self.pool.state.providers.answer(
                    text, "fr", [], draft=draft, pc=binding
                )
            ]

    def start_turn(self, binding, *args, **kwargs):
        task = asyncio.create_task(self.ask(binding, *args, **kwargs))

        async def finish():
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        self.addAsyncCleanup(finish)
        return task

    async def test_codes_expire_rotate_and_are_single_use(self):
        await self.api("POST", "pc/pair", status=401, headers={})
        with patch.object(pc, "PAIR_TTL", 0):
            expired = await self.code()
        await self.claim(expired, 401)
        old = await self.code()
        current = await self.code()
        await self.claim(old, 401)
        await self.claim(current, 403, Origin="http://localhost:8765")
        await self.claim(current, 403, Cookie="browser=true")
        await self.api(
            "POST",
            "pc/link",
            status=400,
            headers=auth(current),
            json={"name": "Test PC", "account": "two"},
        )
        link = await self.claim(current)
        await self.claim(current, 401)
        await self.api("POST", "pc/pair", status=409)
        await self.api("GET", "pc", status=401, headers=auth(link["token"]))
        await self.denied_socket(current)
        await self.denied_socket(self.keys["one"])
        self.assertEqual(await self.api("GET", "pc", "two"), {"paired": False})
        self.assertNotIn(link["token"], str(await self.api("GET", "pc")))
        raw = Path(str(self.db) + ".pc.db").read_bytes()
        for secret in (self.keys["one"], current, link["token"]):
            self.assertNotIn(secret.encode(), raw)

    async def test_concurrent_claim_and_expired_association(self):
        code = await self.code()

        async def submit():
            async with self.client.post(
                "/v1/pc/link", headers=auth(code), json={"name": "PC"}
            ) as response:
                return response.status

        self.assertEqual(sorted(await asyncio.gather(submit(), submit())), [200, 401])
        await self.api("DELETE", "pc")
        with patch.object(pc, "LINK_TTL", 0):
            stale = await self.pair()
        await self.denied_socket(stale["token"])
        await self.ticket(status=403, pcId=stale["pcId"])
        self.assertEqual(await self.api("GET", "pc"), {"paired": False})

    async def test_pc_available_for_configured_local_profiles(self):
        for profile in ("qwen3:1.7b", "qwen3:4b-instruct"):
            with patch.dict(os.environ, VOICE_MODEL=profile, VOICE_QWEN_PROFILE=profile):
                await self.restart()
                await self.api("GET", "pc")
                self.assertEqual(self.pool.state.providers.model, profile)

    async def test_no_pc_for_host_or_custom_model(self):
        link = await self.pair()
        await self.restart(host=SimpleNamespace(allows=lambda *_: True))
        await self.api("GET", "pc", status=404)
        await self.ticket(status=403, pcId=link["pcId"])
        with patch.dict(os.environ, VOICE_MODEL="custom"):
            await self.restart()
            await self.api("GET", "pc", status=404)
            await self.ticket(status=403, pcId=link["pcId"])

    async def test_ticket_requires_account_consent_and_call_scope(self):
        link = await self.pair()
        for changes in (
            {"mode": "dictation"},
            {"mode": "preview"},
            {"direct": True},
            {"consent": False},
        ):
            await self.ticket(status=403, pcId=link["pcId"], **changes)
        await self.ticket("two", 403, pcId=link["pcId"])
        await self.ticket(status=403, pcId="0" * 32)
        # A browser cannot grant itself access by adding the ID during hello.
        ticket = await self.ticket()
        ws = await self.hello(ticket, pcId=link["pcId"])
        self.assertEqual((await ws.receive_json(timeout=2))["type"], "ready")
        self.assertIsNone(next(iter(self.pool.state.clients["one"])).pc)
        reused = await self.hello(ticket)
        self.assertEqual((await reused.receive(timeout=2)).data, 4401)

    async def test_two_accounts_do_not_exchange_jobs_or_answers(self):
        one, two = await self.pair(), await self.pair("two")
        a, b = await self.connect(one), await self.connect(two, "two")
        await self.denied_socket(one["token"], 409)
        alice, bob = await self.binding(one), await self.binding(two, "two")
        self.cpu_gate.clear()
        x, y = (
            self.start_turn(alice, "Alpha", draft=True),
            self.start_turn(bob, "Bravo"),
        )
        left, right = await a.receive_json(timeout=2), await b.receive_json(timeout=2)
        self.assertEqual(set(left), {"type", "id", "messages", "draft"})
        self.assertTrue(left["draft"])
        self.assertFalse(right["draft"])
        self.assertNotEqual(left["id"], right["id"])
        self.assertIn("Alpha", str(left))
        self.assertNotIn("Bravo", str(left))
        self.assertIn("Bravo", str(right))
        self.assertNotIn("Alpha", str(right))
        await reply(b, left, "Wrong account")
        await reply(a, right, "Other account")
        await reply(a, left, "First.")
        await reply(b, right, "Second.")
        self.assertEqual(await asyncio.gather(x, y), [["First."], ["Second."]])
        for account in self.keys:
            state = await self.api("GET", "pc", account)
            self.assertFalse(state["busy"])
            self.assertEqual(state["counts"]["pc_answer"], 1)

    async def test_offline_stale_or_busy_pc_uses_cpu(self):
        link = await self.pair()
        bound = await self.binding(link)
        self.assertEqual(await self.ask(bound), ["Sur le", " VPS."])
        self.assertEqual(bound.reason, "offline")
        ws = await self.connect(link)
        peer = self.pool.peers["one"]
        for field, value in [("last", -10), ("expires", 0), ("ready", False)]:
            with patch.object(peer, field, value):
                self.assertEqual(await self.ask(bound), ["Sur le", " VPS."])
                self.assertEqual(bound.reason, "offline")
        self.cpu_started.clear()
        self.cpu_gate.clear()
        first = self.start_turn(bound, "First")
        job = await ws.receive_json(timeout=2)
        self.assertEqual(job["messages"][-1]["content"], "First")
        await asyncio.wait_for(self.cpu_started.wait(), 2)
        self.assertTrue((await self.api("GET", "pc"))["busy"])
        # A parallel call for the same account has its own CPU fallback.
        parallel = pc.Binding(self.pool, "one", link["pcId"])
        second = self.start_turn(parallel, "Second")
        await reply(ws, job, "On PC.")
        self.assertEqual(await first, ["On PC."])
        self.cpu_gate.set()
        self.assertEqual(await second, ["Sur le", " VPS."])
        self.assertEqual(parallel.reason, "busy")
        self.assertIsNone(peer.work)

    async def test_cpu_wins_then_old_result_is_ignored(self):
        link = await self.pair()
        ws, bound = await self.connect(link), await self.binding(link)
        first = self.start_turn(bound, draft=True)
        job = await ws.receive_json(timeout=2)
        self.assertEqual(await first, ["Sur le", " VPS."])
        self.assertEqual(bound.reason, "cpu_first")
        self.assertEqual(self.cpu_requests[0][0], "/internal/draft")
        self.assertEqual(
            await ws.receive_json(timeout=2), {"type": "cancel", "id": job["id"]}
        )
        self.cpu_gate.clear()
        second = self.start_turn(bound)
        other = await ws.receive_json(timeout=2)
        await reply(ws, job, "Obsolete.")
        await reply(ws, other, "New.")
        self.assertEqual(await second, ["New."])

    async def test_deadline_cancels_remote_and_suppresses_retry(self):
        link = await self.pair()
        ws, bound = await self.connect(link), await self.binding(link)
        self.cpu_gate.clear()
        with patch.object(pc, "DEADLINE", 0.07):
            turn = self.start_turn(bound)
            job = await ws.receive_json(timeout=2)
            self.assertEqual(
                await ws.receive_json(timeout=2), {"type": "cancel", "id": job["id"]}
            )
            await reply(ws, job, "Too late.")
            self.cpu_gate.set()
            self.assertEqual(await turn, ["Sur le", " VPS."])
        self.assertEqual(bound.reason, "timeout")
        self.assertEqual(await self.ask(bound), ["Sur le", " VPS."])
        self.assertEqual(bound.reason, "busy")

    async def test_barge_in_closes_both_decoders(self):
        link = await self.pair()
        ws, bound = await self.connect(link), await self.binding(link)
        self.cpu_gate.clear()
        turn = self.start_turn(bound)
        job = await ws.receive_json(timeout=2)
        await asyncio.wait_for(self.cpu_started.wait(), 2)
        turn.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await turn
        await asyncio.wait_for(self.cpu_cancelled.wait(), 2)
        self.assertEqual(
            await ws.receive_json(timeout=2), {"type": "cancel", "id": job["id"]}
        )
        self.assertIsNone(self.pool.peers["one"].work)
        next_turn = self.start_turn(bound)
        other = await ws.receive_json(timeout=2)
        await reply(ws, job, "Cancelled.")
        await reply(ws, other, "Current.")
        self.assertEqual(await next_turn, ["Current."])

    async def test_disconnect_and_invalid_completion_use_cpu_once(self):
        self.enterContext(patch.object(pc, "HEDGE", 1))
        link = await self.pair()
        ws, bound = await self.connect(link), await self.binding(link)
        turn = self.start_turn(bound)
        await ws.receive_json(timeout=2)
        await ws.close()
        self.assertEqual(await turn, ["Sur le", " VPS."])
        self.assertEqual(bound.reason, "unavailable")
        ws = await self.connect(link)
        turn = self.start_turn(bound)
        job = await ws.receive_json(timeout=2)
        await reply(ws, job, "<think>discarded</think>")
        self.assertEqual(await turn, ["Sur le", " VPS."])
        self.assertEqual(bound.reason, "unavailable")
        self.assertEqual(len(self.cpu_requests), 2)

    async def test_unlink_during_work_never_retargets_a_live_ticket(self):
        link = await self.pair()
        ws, bound = await self.connect(link), await self.binding(link)
        turn = self.start_turn(bound)
        await ws.receive_json(timeout=2)
        _, close = await asyncio.gather(
            self.api("DELETE", "pc/link", headers=auth(link["token"])),
            ws.receive(timeout=3),
        )
        self.assertEqual(close.type, WSMsgType.CLOSE)
        self.assertEqual(await turn, ["Sur le", " VPS."])
        await self.denied_socket(link["token"])
        fresh = await self.pair()
        self.assertNotEqual(fresh["pcId"], link["pcId"])
        await self.connect(fresh)
        self.assertEqual(await self.ask(bound), ["Sur le", " VPS."])
        self.assertEqual(bound.reason, "offline")
        self.assertNotIn("pc_answer", (await self.api("GET", "pc"))["counts"])
        await self.ticket(status=403, pcId=link["pcId"])

    async def test_restart_persists_link_only_and_key_rotation_unpairs(self):
        link = await self.pair()
        old_code = await self.code("two")
        old_ticket = await self.ticket(pcId=link["pcId"])
        await self.connect(link)
        await self.restart()
        state = await self.api("GET", "pc")
        self.assertEqual(state["pcId"], link["pcId"])
        self.assertFalse(state["connected"] or state["ready"])
        await self.claim(old_code, 401)
        stale = await self.hello(old_ticket)
        self.assertEqual((await stale.receive(timeout=2)).data, 4401)
        await self.connect(link)
        self.keys["one"] = secrets.token_urlsafe(32)
        await self.restart()
        self.assertEqual(await self.api("GET", "pc"), {"paired": False})
        await self.denied_socket(link["token"])

    async def test_revoke_clears_codes_connections_and_tickets(self):
        code = await self.code()
        await self.api("POST", "me/revoke")
        await self.claim(code, 401)
        link = await self.pair()
        ws = await self.connect(link)
        ticket = await self.ticket(pcId=link["pcId"])
        _, close = await asyncio.gather(
            self.api("POST", "me/revoke"), ws.receive(timeout=3)
        )
        self.assertEqual(close.type, WSMsgType.CLOSE)
        await self.denied_socket(link["token"])
        invalid = await self.hello(ticket)
        self.assertEqual((await invalid.receive(timeout=2)).data, 4401)
        self.assertEqual(await self.api("GET", "pc"), {"paired": False})

    async def test_delete_while_pc_service_disabled_does_not_restore_pair(self):
        link = await self.pair()
        with patch.dict(os.environ, VOICE_PC_AGENT="0"):
            await self.restart()
            await self.api("GET", "pc", status=404)
            await self.ticket(status=403, pcId=link["pcId"])
            await self.api("DELETE", "me")
        await self.restart()
        self.assertEqual(await self.api("GET", "pc"), {"paired": False})
        await self.denied_socket(link["token"])

    async def sound_setup(self, *, consent=True, gpu=False):
        self.enterContext(patch.dict(os.environ, VOICE_PC_AUDIO="1"))
        await self.restart()
        link = await self.pair()
        ws = await self.client.ws_connect("/v1/pc/ws", headers=auth(link["token"]))
        await ws.send_json(
            {
                "type": "state",
                "ready": gpu,
                "model": "qwen3:4b-instruct",
                "services": ["stt", "tts"],
            }
        )
        async with asyncio.timeout(2):
            while not self.pool.peers.get("one") or not self.pool.peers[
                "one"
            ].available("stt"):
                await asyncio.sleep(0.002)
        ticket = await self.ticket(pcId=link["pcId"], pcAudio=consent)
        client = await self.hello(ticket, pcAudio=not consent)
        self.assertEqual((await client.receive_json(timeout=2))["type"], "ready")
        (call,) = self.pool.state.clients["one"]
        self.assertEqual(call.pc.audio, consent)
        self.enterContext(patch.object(pc, "AUDIO_HEDGE", 1))
        return ws, call

    async def test_audio_disabled_without_separate_grant(self):
        link = await self.pair()
        await self.ticket(pcAudio=True, status=400)
        await self.ticket(pcId=link["pcId"], pcAudio="true", status=400)
        await self.ticket(pcId=link["pcId"], pcAudio=True, status=403)
        await self.api("DELETE", "pc")
        ws, call = await self.sound_setup(consent=False)
        with patch.object(
            call.providers, "transcribe", return_value=("VPS", "fr")
        ) as f:
            self.assertEqual(await call.recognize(b"x" * 6000, "fr"), ("VPS", "fr"))
            f.assert_awaited_once()
        self.assertIsNone(self.pool.peers["one"].work)
        self.assertEqual((await self.api("GET", "pc"))["counts"], {})
        self.assertFalse(ws.closed)

    async def test_audio_only_no_gpu_and_no_cross_account_transfer(self):
        from engine.pc_wire import decode

        ws, call = await self.sound_setup()
        state = await self.api("GET", "pc")
        self.assertEqual(state["services"], ["stt", "tts"])
        self.assertFalse(state["ready"])
        await self.ticket("two", pcId=state["pcId"], pcAudio=True, status=403)
        pcm = b"\x1c\x05" * 36000
        task = asyncio.create_task(call.recognize(pcm, "fr"))
        job = await ws.receive_json(timeout=2)
        self.assertEqual(set(job), {"id", "type", "lang", "pcm"})
        self.assertEqual(decode(job["pcm"]), pcm)
        await ws.send_json(
            {
                "type": "result",
                "id": job["id"],
                "task": "stt",
                "lang": "fr",
                "text": "Bonjour",
                "uncertain": False,
            }
        )
        result = await task
        self.assertEqual(tuple(result), ("Bonjour.", "fr"))
        self.assertEqual(result.pc_route, "answer")
        self.assertEqual(await self.ask(call.pc), ["Sur le", " VPS."])
        self.assertEqual(call.pc.reason, "offline")

    async def test_uncertain_transcript_and_sensitive_hints_stay_on_vps(self):
        ws, call = await self.sound_setup()
        with patch.object(
            call.providers, "transcribe", return_value=("VPS", "fr")
        ) as cpu:
            for opts in ({"glossary": "privé"}, {"short_read": True}):
                await call.recognize(b"x" * 5800, "fr", **opts)
            await call.recognize(b"x" * 6000, "auto")
            self.assertEqual(cpu.await_count, 3)
            task = asyncio.create_task(call.recognize(b"x" * 6000, "fr"))
            job = await ws.receive_json(timeout=2)
            await ws.send_json(
                {
                    "type": "result",
                    "id": job["id"],
                    "task": "stt",
                    "lang": "fr",
                    "text": "Erreur",
                    "uncertain": True,
                }
            )
            self.assertEqual(await task, ("VPS", "fr"))
            self.assertEqual(cpu.await_count, 4)
        self.assertEqual((await self.api("GET", "pc"))["counts"]["pc_stt_requests"], 1)

    async def test_incomplete_or_corrupt_audio_switches_before_playback(self):
        ws, call = await self.sound_setup()

        async def cpu():
            yield b"fallback1"
            yield b"fallback2"

        async def consume(trace):
            job = {"type": "tts", "text": "Bonjour.", "voice": "ff_siwis", "speed": 1}
            return [x async for x in call.pc.dispatch(job, cpu, trace)]

        trace = {}
        task = asyncio.create_task(consume(trace))
        packet = await ws.receive_json(timeout=2)
        await ws.send_json(
            {"type": "result", "id": packet["id"], "task": "tts", "pcm": "!not-pcm"}
        )
        self.assertEqual(await task, [b"fallback1", b"fallback2"])
        self.assertEqual(trace, {"pcTTS": "unavailable"})
        self.assertIsNone(self.pool.peers["one"].work)

    async def test_alternate_model_matching_and_mismatch(self):
        ws, call = await self.sound_setup(gpu=True)
        self.assertEqual((await self.api("GET", "pc"))["model"], "qwen3:4b-instruct")
        self.cpu_gate.clear()
        task = self.start_turn(call.pc)
        packet = await ws.receive_json(timeout=2)
        await reply(ws, packet, "Bonjour.", model="qwen3:4b-instruct")
        self.assertEqual(await task, ["Bonjour."])
        self.assertEqual(call.pc.model, "qwen3:4b-instruct")
        task = self.start_turn(call.pc)
        packet = await ws.receive_json(timeout=2)
        await reply(ws, packet, "Interdit.", model="qwen3:0.6b")
        self.cpu_gate.set()
        self.assertEqual(await task, ["Sur le", " VPS."])
