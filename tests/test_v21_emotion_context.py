"""French tone adaptation, including cache isolation between spoken turns."""

import asyncio
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from engine.prosody import ConversationDelivery, call_style, contextual_rate, contour_for
from scripts.emotion_context_v21 import CASES, REPLY, VOICES
from tests import test_service as base


@patch.dict(os.environ, VOICE_V21_EMOTION="1")
class Cues(unittest.TestCase):
    def test_explicit_cues_negation_and_scope(self):
        for voice in VOICES:
            for question, expected in (
                *CASES,
                ("Je me sens stressée.", "calm"),
                ("J’ai peur.", "calm"),
                ("Peux-tu parler plus doucement ?", "calm"),
                ("Je   ne comprends toujours pas.", "warm"),
                ("Je ne suis pas triste.", "lively"),
                ("Il est inquiet.", "lively"),
                ("J’ai peur pour mon remboursement.", "neutral"),
                ("Que dire après un décès ?", "neutral"),
            ):
                with self.subTest(question=question, voice=voice):
                    self.assertEqual(call_style(question, REPLY, "lively", voice), expected)
                    self.assertEqual(call_style(question, REPLY, "neutral", voice), "neutral")
                    self.assertEqual(call_style(question, REPLY, "lively", "ff_lea"), "lively")
                    with patch.dict(os.environ, VOICE_V21_EMOTION="0"):
                        self.assertEqual(call_style(question, REPLY, "lively", voice), "lively")

    def test_reply_protection_and_no_acceleration_during_distress(self):
        for voice in VOICES:
            for reply in ("Voici les 3 étapes.", "Ton virement est refusé.", "Mes condoléances."):
                self.assertEqual(call_style("Je panique.", reply, "lively", voice), "neutral")
            line = "Bravo !"
            style = call_style("Je n’y arrive pas.", line, "lively", voice)
            self.assertEqual(style, "calm")
            self.assertEqual(contextual_rate(line, 1, style, voice=voice), 1)
            self.assertGreater(contextual_rate(line, 1, style, voice="ff_lea"), 1)
            self.assertEqual(ConversationDelivery(line, style, 24000, voice=voice).kind, "statement")
            self.assertTrue(
                (contour_for(line, style, 24000, 1, voice=voice).knots ==
                 contour_for(REPLY, style, 24000, 1).knots).all()
            )

    def test_recorded_local_kitten_measurements(self):
        path = Path(__file__).resolve().parents[1] / "docs/v21/emotions-contexte.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        self.assertIs(report["physical"], False)
        self.assertIs(report["humanReview"], False)
        self.assertEqual(report["reply"], REPLY)
        self.assertEqual(report["sampleRate"], 24000)
        rows = report["results"]
        self.assertCountEqual(
            [(r["voice"], r["question"], r["selectedStyle"]) for r in rows],
            [(v, q, s) for v in VOICES for q, s in CASES],
        )
        for voice in VOICES:
            selected = [r for r in rows if r["voice"] == voice]
            self.assertEqual(len({r["pcmSha256"] for r in selected}), len(CASES))
            for row in selected:
                self.assertLess(row["peakDbfs"], 0)
                self.assertGreater(row["predictedMarkers"], 0)
                self.assertIs(row["matchesNeutral"], row["selectedStyle"] == "neutral")


class Calls(unittest.IsolatedAsyncioTestCase):
    start = base.Network.start
    auth = base.Network.auth
    ticket = base.Network.ticket
    put = base.Network.put
    collect = base.Network.collect

    async def asyncSetUp(self):
        await base.Network.asyncSetUp(self)
        del self.fail  # The network fixture uses this name for its replaced synthesizer.
        self.enterContext(patch.dict(os.environ, VOICE_V21_EMOTION="1"))
        profile = dict(id=VOICES[0], lang="fr", gender="female", provider="kitten", available=True)
        self.enterContext(patch("engine.session.voices", return_value=[profile]))

    async def test_reply_tts_and_cache_agree_across_turns(self):
        questions = iter((CASES[1], CASES[0], CASES[1]))
        synthesis, personas = [], []

        async def transcribe(pcm, lang, preview=False):
            return ("Partiel." if preview else next(questions)[0]), lang

        async def answer(text, lang, history, *, style):
            personas.append(style)
            yield REPLY

        async def synthesize(text, voice, speed, style):
            synthesis.append((text, style))
            yield base.PACK

        self.back.transcribe = transcribe
        self.back.supports_style = True
        self.back.answer = answer
        self.enterContext(patch("engine.session.synthesize", synthesize))
        async with self.http.ws_connect("/v1/voice/demo") as ws:
            await ws.send_json(dict(
                type="hello", ticket=await self.ticket(), mode="call",
                lang="fr", style="lively", voice=VOICES[0], sampleRate=16000,
            ))
            self.assertEqual((await ws.receive_json(timeout=1))["type"], "ready")
            for turn, expected in enumerate(("calm", "lively", "calm")):
                if turn == 2:
                    await asyncio.sleep(1.05)  # Keep the one-second audio quota intact.
                await self.put(ws, base.AUDIO * 18 + base.QUIET * 35)
                events = await self.collect(ws, "drained")
                replies = [(e["text"], e["style"]) for e in events if e["type"] == "reply"]
                self.assertEqual(" ".join(text for text, _ in replies), REPLY)
                self.assertEqual({style for _, style in replies}, {expected})
        self.assertEqual(personas, ["lively"] * 3)
        # No cross-style replay, but the third turn reuses the first two blocks.
        self.assertEqual(synthesis, [
            (part, style)
            for style in ("calm", "lively")
            for part in ("On reprend ensemble,", "étape par étape.")
        ])

    async def test_unrelated_fallback_uses_original_style(self):
        async def transcribe(pcm, lang, preview=False):
            return "Je suis inquiète.", lang

        async def answer(*args):
            yield "On reprend ensemble."

        attempts = []

        async def synthesize(text, voice, speed, style):
            attempts.append((voice, style))
            if voice == VOICES[0]:
                raise RuntimeError("Unavailable before playback")
            yield base.PACK

        self.back.transcribe = transcribe
        self.back.answer = answer
        voices = [dict(id=v, provider="kitten", available=True, lang="fr", gender="female")
                  for v in (VOICES[0], "ff_lea")]
        self.enterContext(patch("engine.session.voices", return_value=voices))
        self.enterContext(patch("engine.session.synthesize", synthesize))
        async with self.http.ws_connect("/v1/voice/demo") as ws:
            await ws.send_json(dict(
                type="hello", ticket=await self.ticket(), mode="call",
                lang="fr", style="lively", voice=VOICES[0], sampleRate=16000,
            ))
            self.assertEqual((await ws.receive_json(timeout=1))["type"], "ready")
            await self.put(ws, base.AUDIO * 18 + base.QUIET * 35)
            events = await self.collect(ws, "drained")
        self.assertIn("call.fallback", [e.get("key") for e in events])
        self.assertEqual(attempts, [(VOICES[0], "calm"), ("ff_lea", "lively")])
