"""Learning invariants across decisions, attempts and concurrent speakers."""

import asyncio
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from apprentissage import Apprentissage
from engine.controls import RESPONSES
from engine.learning import Conflict, DAY, Learning
from engine.server import app_for
from tests.test_service import AUDIO, QUIET, KEYS, PACK, VOICES, Stub

CMD = "Prépare la commande du pont."
FIXED = "Prépare la commande Dupont."


def by_kind(report, kind):
    return next(p for p in report["proposals"] if p["kind"] == kind)


class Policy(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.store = Learning(self.db, ":memory:", lambda: self.now)
        self.a = self.store.scope("a", "demo")
        self.b = self.store.scope("b", "demo")
        self.c = self.store.scope("a", "other")

    def record(
        self, book, text=CMD, lang="fr", mode="dictation", delay=500, **feedback
    ):
        result, oid = book.observe(book.snapshot(), text, lang, mode, delay)
        if feedback:
            book.update(dict(action="feedback", id=oid, **feedback))
        return result, oid

    def seed(self, count=3):
        self.a.update({"action": "enable"})
        for _ in range(count):
            self.record(self.a, correction="dupont", satisfied=True)
        return by_kind(self.a.report(), "correction")["id"]

    def trial(self, count=5):
        identifier = self.seed(count)
        for action in ("accept", "apply"):
            self.a.update(dict(action=action, id=identifier))
        return identifier

    def test_bilingual_candidates_require_domain_and_validated_rule(self):
        self.a.update({"action": "enable"})
        cases = [
            ("zh", "这批包装需要烫筋和覆模。", "这批包装需要烫金和覆模。", "hotfoil"),
            (
                "en",
                "Use foyle stamping for the boxes.",
                "Use foil stamping for the boxes.",
                "stamp",
            ),
            (
                "fr",
                "Le contre collage du carton.",
                "Le contrecollage du carton.",
                "mount",
            ),
        ]
        for lang, text, fixed, candidate in cases:
            for _ in range(3):
                self.record(self.a, text, lang, correction=candidate)
            target = next(
                p
                for p in self.a.report()["proposals"]
                if p["kind"] == "correction" and p["lang"] == lang
            )
            for act in ("accept", "apply"):
                self.a.update(dict(action=act, id=target["id"]))
            self.assertEqual(self.record(self.a, text, lang)[0], fixed)
            self.a.update(dict(action="rollback", id=target["id"]))
            self.assertEqual(self.record(self.a, text, lang)[0], text)

    def test_unrelated_turns_cannot_finish_an_experiment(self):
        pid = self.trial()
        for _ in range(6):
            self.record(self.a, "Nous passons près du pont.")
        proposal = by_kind(self.a.report(), "correction")
        self.assertEqual(proposal["after"]["turns"], 0)
        self.assertFalse(proposal["canKeep"])
        with self.assertRaises(Conflict):
            self.a.update(dict(action="keep", id=pid))
        _, oid = self.record(self.a)
        res = self.a.update(dict(action="feedback", id=oid, correction="incorrect"))
        self.assertEqual(by_kind(res, "correction")["after"]["corrections"], 1)

    def test_foil_plural_preserves_quantity_and_changes_only_approved_name(self):
        phrase = "500 boîtes rigides avec dorures pour du pont."
        self.assertEqual(self.record(self.a, phrase)[0], phrase)
        identifier = self.trial()
        self.assertEqual(
            self.record(self.a, phrase)[0],
            "500 boîtes rigides avec dorures pour Dupont.",
        )
        for raw in (
            "Le prix de 500 boîtes rigides avec dorures pour du pont.",
            "Les dorures du pont.",
            "500 boîtes rigides avec dorures pour du pont 42.",
        ):
            self.assertEqual(self.record(self.a, raw)[0], raw)
        self.a.update(dict(action="rollback", id=identifier))
        self.assertEqual(self.record(self.a, phrase)[0], phrase)

    def test_scoped_consent_context_and_rollback(self):
        self.assertEqual(self.record(self.a), (CMD, None))
        identifier = self.seed()
        self.assertEqual(by_kind(self.a.report(), "correction")["proofs"], 3)
        with self.assertRaises(Conflict):
            self.a.update(dict(action="apply", id=identifier))
        self.a.update(dict(action="accept", id=identifier))
        self.assertEqual(self.record(self.a)[0], CMD)
        self.a.update(dict(action="apply", id=identifier))
        self.assertEqual(self.record(self.a)[0], FIXED)
        example = "500 boîtes rigides avec dorure pour du pont."
        self.assertEqual(
            self.record(self.a, example)[0], example.replace("du pont", "Dupont")
        )
        for raw in (
            "Nous passons près du pont.",
            "Le devis du ponton.",
            "commande du pont 42",
            "Le prix de la commande du pont.",
            "marge sur commande du pont.",
            "Mot de passe client du pont.",
            "partager la commande du pont.",
        ):
            self.assertEqual(self.record(self.a, raw)[0], raw)
        self.assertEqual(self.record(self.a, mode="call")[0], CMD)
        self.assertEqual(self.record(self.a, lang="en")[0], CMD)
        for other in (self.b, self.c):
            other.update({"action": "enable"})
            self.assertEqual(self.record(other)[0], CMD)
            with self.assertRaises(Conflict):
                other.update(dict(action="rollback", id=identifier))
        self.a.update(dict(action="rollback", id=identifier))
        self.assertEqual(self.record(self.a)[0], CMD)

    def test_forged_vote_replay_stale_snapshot_and_private_text(self):
        self.a.update({"action": "enable"})
        snapshot = self.a.snapshot()
        secret = "no-persist-778"
        _, oid = self.record(self.a, "Prix et marge, commande du pont. " + secret)
        self.assertEqual(self.a.report()["recent"][0]["candidates"], [])
        with self.assertRaises(Conflict):
            self.a.update(dict(action="feedback", id=oid, correction="dupont"))
        for extra in (
            dict(correction=secret),
            dict(satisfied=1),
            dict(satisfied=True, text=secret),
            dict(ms=4),
        ):
            with self.assertRaises(ValueError):
                self.a.update(dict(action="feedback", id=oid, **extra))
        self.a.update(dict(action="feedback", id=oid, satisfied=False))
        with self.assertRaises(Conflict):
            self.a.update(dict(action="feedback", id=oid, satisfied=True))
        self.assertNotIn(secret, json.dumps(self.a.report()))
        self.assertNotIn(
            secret, repr(self.db.execute("SELECT * FROM learn.observations").fetchall())
        )
        self.a.update({"action": "erase"})
        self.a.update({"action": "enable"})
        self.assertEqual(self.a.observe(snapshot, CMD, "fr", "call"), (CMD, None))
        self.a.rendered(oid, 300)
        self.assertEqual(self.a.report()["recent"], [])

    def test_declined_proposal_is_not_reset_and_only_one_change(self):
        oid = self.seed()
        vocab = by_kind(self.a.report(), "vocabulary")["id"]
        for pid in (oid, vocab):
            self.a.update(dict(action="accept", id=pid))
        self.a.update(dict(action="apply", id=oid))
        with self.assertRaises(Conflict):
            self.a.update(dict(action="apply", id=vocab))
        with self.assertRaises(Conflict):
            self.a.update(dict(action="keep", id=oid))
        for _ in range(5):
            self.record(self.a, satisfied=True)
        self.a.update(dict(action="keep", id=oid))
        self.assertEqual(self.record(self.a)[0], FIXED)
        self.a.update(dict(action="rollback", id=oid))
        self.assertEqual(self.record(self.a)[0], CMD)
        for _ in range(3):
            self.record(self.a, text="你好", lang="zh", satisfied=False)
        lang = by_kind(self.a.report(), "language")
        self.a.update(dict(action="reject", id=lang["id"]))
        self.record(self.a, text="你好", lang="zh", satisfied=False)
        self.assertEqual(by_kind(self.a.report(), "language")["status"], "rejected")
        self.assertEqual(by_kind(self.a.report(), "language")["id"], lang["id"])
        with self.assertRaises(Conflict):
            self.a.update(dict(action="apply", id=lang["id"]))

    def test_automatic_regression_reverts_only_tested_rule(self):
        self.trial()
        for _ in range(5):
            self.record(self.a, delay=1600)
        proposal = by_kind(self.a.report(), "correction")
        self.assertEqual(proposal["before"]["turns"], 5)
        self.assertEqual(proposal["after"]["latencyMs"], 1600)
        self.assertTrue(proposal["automatic"])
        self.assertEqual(proposal["status"], "rolled_back")
        self.assertEqual(self.record(self.a)[0], CMD)

    def test_negative_ratings_trigger_rollback_and_unrated_are_excluded(self):
        self.trial()
        self.record(self.a)
        for _ in range(5):
            self.record(self.a, satisfied=False)
        p = by_kind(self.a.report(), "correction")
        self.assertTrue(p["automatic"])
        self.assertEqual(p["after"]["ratings"], 5)
        self.assertEqual(p["after"]["turns"], 6)
        self.assertEqual(self.record(self.a)[0], CMD)

    def test_report_periods_purge_and_new_week(self):
        self.seed()
        self.now += 8 * DAY
        self.assertFalse(self.a.report()["weekly"])
        self.assertEqual(self.a.report()["monthly"][0]["turns"], 3)
        self.assertFalse(self.a.report()["proposals"])
        self.now += 23 * DAY
        self.store.purge()
        self.assertFalse(self.a.report()["monthly"])
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM learn.observations").fetchone()[0], 0
        )

    def test_only_public_prompts_cache_no_other_account_or_variant(self):
        self.a.update({"action": "enable"})
        self.b.update({"action": "enable"})
        for _ in range(3):
            _, oid = self.record(self.a, mode="call", delay=None)
            self.a.rendered(oid, 1410)
            self.a.rendered(oid, 18)
        pid = by_kind(self.a.report(), "cache")["id"]
        self.assertEqual(self.a.report()["weekly"][0]["latencyMs"], 1410)
        for act in ("accept", "apply"):
            self.a.update(dict(action=act, id=pid))
        snap = self.a.snapshot()
        key = ("voice", "warm", 1.0, RESPONSES["fr"]["contact"], None)
        private = ("voice", "warm", 1.0, "Réponse client X", None)
        for descriptor in (key, private):
            self.a.fixed_audio(snap, "fr", descriptor, save=[b"test"])
        self.assertEqual(len(self.store.phrases), 1)
        self.assertIsNone(self.a.fixed_audio(snap, "fr", private))
        self.assertEqual(self.a.fixed_audio(snap, "fr", key), (b"test",))
        self.assertIsNone(self.b.fixed_audio(self.b.snapshot(), "fr", key))
        self.assertIsNone(self.a.fixed_audio(snap, "fr", ("other", *key[1:])))
        self.a.update(dict(action="rollback", id=pid))
        self.assertEqual(len(self.store.phrases), 0)
        self.assertIsNone(self.a.fixed_audio(snap, "fr", key))

    def test_facade_does_not_read_old_shared_database_or_implicitly_enable(self):
        with self.assertRaises(ValueError):
            Apprentissage("old.json", client="a")
        with Apprentissage(client="a") as app:
            with self.assertRaises(PermissionError):
                app.observer("a", "fr", CMD)
            app.activer()
            with self.assertRaises(PermissionError):
                app.observer("b", "fr", CMD)
            with self.assertRaises(ValueError):
                app.observer("a", "fr", CMD, corrige="Une marge de 30 %")
            self.assertEqual(app.rapport()["recent"], [])


class Provider(Stub):
    supports_glossary = True

    def __init__(self):
        super().__init__()
        self.hints = []

    async def transcribe(self, pcm, lang, preview=False, **options):
        self.hints.append(options)
        self.entered.set()
        if self.gate:
            await self.gate.wait()
        return CMD, lang


class Web(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "test.db")
        self.provider = Provider()
        self.voices = []

        async def synth(text, voice, speed, style, **options):
            self.voices.append(options)
            yield PACK

        for item in (
            patch(
                "engine.session.voices",
                return_value=[{**v, "lang": "fr"} for v in VOICES],
            ),
            patch("engine.session.synthesize", synth),
        ):
            item.start()
            self.addCleanup(item.stop)
        await self.start()

    async def start(self, **kwargs):
        self.client = TestClient(
            TestServer(app_for(KEYS, self.path, self.provider, **kwargs))
        )
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    def auth(self, a):
        return {"Authorization": "Bearer " + KEYS[a]}

    async def api(self, action=None, account="a", bot="demo", expected=200, **fields):
        path = "/v1/learning/" + bot
        if action:
            res = await self.client.post(
                path, json={"action": action, **fields}, headers=self.auth(account)
            )
        else:
            res = await self.client.get(path, headers=self.auth(account))
        self.assertEqual(res.status, expected)
        if expected == 200:
            return await res.json()

    async def connect(self, mode="call", account="a"):
        r = await self.client.post(
            "/v1/tickets",
            headers=self.auth(account),
            json=dict(mode=mode, botId="demo", consent=True),
        )
        ws = await self.client.ws_connect("/v1/voice/demo")
        await ws.send_json(
            dict(
                type="hello",
                ticket=(await r.json())["ticket"],
                sampleRate=16000,
                mode=mode,
                lang="fr",
                voice="one",
            )
        )
        self.assertEqual((await ws.receive_json())["type"], "ready")
        return ws

    async def send_audio(self, ws):
        # Keep synthetic bursts within the unchanged 80 kB/s per-socket limit.
        await asyncio.sleep(0.53)
        buf = AUDIO * 22 + QUIET * 36
        for i in range(0, len(buf), 6400):
            await ws.send_bytes(buf[i : i + 6400])

    async def turn(self, ws, draft=False):
        await self.send_audio(ws)
        async with asyncio.timeout(3):
            while True:
                msg = await ws.receive_json()
                if msg["type"] == "draft":
                    self.assertTrue(draft)
                    return msg
                if msg["type"] == "final":
                    result = msg
                if msg["type"] == "audio":
                    self.assertEqual(await ws.receive_bytes(), PACK)
                    for kind in ("rendered", "played"):
                        await ws.send_json(dict(type=kind, id=msg["id"]))
                if msg["type"] == "drained":
                    return result

    async def test_real_transport_controlled_correction_call_and_dictionary_isolation(
        self,
    ):
        a, b = await asyncio.gather(self.connect(), self.connect(account="b"))
        self.assertNotIn("learningId", await self.turn(a))
        await self.api("enable")
        for _ in range(3):
            final = await self.turn(a)
            self.assertEqual(final["text"], CMD)
            res = await self.api(
                "feedback", id=final["learningId"], correction="dupont"
            )
        self.assertEqual(res["weekly"][0]["measured"], 3)
        pid = by_kind(res, "correction")["id"]
        await self.api("accept", id=pid, account="b", expected=409)
        await self.api("accept", id=pid)
        await self.api("apply", id=pid)
        self.assertEqual((await self.turn(a))["text"], FIXED)
        self.assertEqual(self.provider.asked[-1][0], FIXED)
        self.assertEqual((await self.turn(b))["text"], CMD)
        draft = await self.connect("dictation")
        count = len(self.provider.asked)
        self.assertEqual((await self.turn(draft, True))["text"], CMD)
        self.assertEqual(len(self.provider.asked), count)
        await self.client.close()
        await self.start()
        self.assertEqual((await self.turn(await self.connect()))["text"], FIXED)
        await self.api("rollback", id=pid)
        self.assertFalse((await self.api(account="b"))["enabled"])

    async def test_glossary_to_ears_and_voice_only_with_permission(self):
        await self.api("enable")
        a = await self.connect()
        for _ in range(3):
            await self.turn(a)
        pid = by_kind(await self.api(), "vocabulary")["id"]
        await self.api("accept", id=pid)
        self.assertTrue(all(not hint for hint in self.provider.hints))
        await self.api("apply", id=pid)
        await self.turn(a)
        self.assertEqual(self.provider.hints[-1], {"glossary": "packaging"})
        self.assertEqual(self.voices[-1], {"glossary": "packaging"})
        await self.api("rollback", id=pid)
        await self.turn(a)
        self.assertEqual((self.provider.hints[-1], self.voices[-1]), ({}, {}))

    async def test_disabling_mid_decode_prevents_late_write(self):
        await self.api("enable")
        a = await self.connect("dictation")
        self.provider.gate = asyncio.Event()
        result = asyncio.create_task(self.turn(a, True))
        await asyncio.wait_for(self.provider.entered.wait(), 2)
        await self.api("erase")
        await self.api("enable")
        self.provider.gate.set()
        self.assertNotIn("learningId", await result)
        self.assertFalse((await self.api())["recent"])

    async def test_authorization_and_deletion_by_account(self):
        self.assertEqual((await self.client.get("/v1/learning/demo")).status, 401)
        await self.api("enable", extra="unexpected", expected=400)
        for account in ("a", "b"):
            await self.api("enable", account=account)
        await self.api("enable", bot="other")
        await self.client.delete("/v1/me", headers=self.auth("a"))
        self.assertFalse((await self.api())["enabled"])
        self.assertFalse((await self.api(bot="other"))["enabled"])
        self.assertTrue((await self.api(account="b"))["enabled"])
        await self.client.close()

        class Denied:
            def allows(self, account, bot):
                return False

        await self.start(host=Denied())
        await self.api("enable", expected=403)
        await self.api(account="b", expected=403)

    async def test_preferences_by_language(self):
        await self.api("enable")
        a = await self.connect()
        await a.send_json(dict(type="configure", lang="zh", style="warm", speed=1.2))
        self.assertEqual((await a.receive_json())["type"], "configured")
        for lang, speed in [("fr", 1), ("zh", 1.2)]:
            p = await self.client.get(
                "/v1/me/demo?lang=" + lang, headers=self.auth("a")
            )
            self.assertEqual((await p.json())["speed"], speed)


class OfflineCompatibility(unittest.TestCase):
    def test_companion_rejects_foreign_book_before_reading_any_text(self):
        from compagnon import AppelCompagnon
        from dictee import dictee_en_note, transcrire_audio

        with Apprentissage(client="a", mode="call") as book:
            book.activer()
            attacker = AppelCompagnon(client="b", apprentissage=book)
            with self.assertRaises(PermissionError):
                attacker.dire(CMD)
            with self.assertRaises(PermissionError):
                dictee_en_note(CMD, client="a", apprentissage=book)
            with self.assertRaises(PermissionError):
                transcrire_audio("missing.wav", "fr", client="a", apprentissage=book)
            self.assertFalse(book.rapport()["recent"])
        with patch("dictee.urllib.request.urlopen") as post:
            self.assertIsNone(transcrire_audio("missing.wav", "fr", ["nom privé"])[0])
            post.assert_not_called()

    def test_quality_score_does_not_authorize_voice_or_training(self):
        from voix_client import VoixClient
        from reglage_fin import JeuDePhrases

        with tempfile.TemporaryDirectory() as work:
            voices = VoixClient(Path(work) / "voice.json")
            self.assertIsNone(voices.creer("a", accord_ecrit="no")[0])
            voices.creer("a", accord_ecrit=True)
            voices.nouvelle_version("a", 0.9)
            self.assertIsNone(voices.plan("a")["version_active"])
            self.assertFalse(voices.plan("a")["pret_a_cloner"])
            phrases = JeuDePhrases(Path(work) / "phrases.json")
            self.assertIsNone(phrases.ajouter("fr", CMD, accord="no")[0])
            self.assertIsNone(
                phrases.ajouter("fr", CMD, accord=True, anonymise=False)[0]
            )
            self.assertFalse(phrases.phrases)
