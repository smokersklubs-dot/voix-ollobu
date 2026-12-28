"""Kitten contract in CI. Real model renders run separately in scripts.qualify_kitten."""

import hashlib
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np
from aiohttp.test_utils import TestClient, TestServer

from engine import kitten
from engine.audio import pcm_info
from engine.catalogue import ALL_VOICES, MODEL_LANG, installed
from engine.inference import create
from engine.tts import synthesize, voices
from scripts.kitten_fr import install


def profiles(**env):
    defaults = {
        "VOICE_LOCAL": "1",
        "VOICE_KOKORO": "1",
        "VOICE_KOKORO_LANGS": "fr",
        "VOICE_KOKORO_IDS": "",
        "VOICE_KOKORO_URL": "http://127.0.0.1:8766",
        "VOICE_KITTEN_FR": "pico",
    }
    with patch.dict(os.environ, defaults | env):
        return {
            v["id"]: v for v in voices() if v["provider"] == "kitten" and v["available"]
        }


class Profiles(unittest.TestCase):
    def test_select_only_configured_stock_voices(self):
        self.assertEqual(len(profiles(VOICE_KITTEN_FR="all")), 15)
        self.assertEqual(len(profiles(VOICE_KITTEN_FR="nano")), 3)
        self.assertEqual(len(profiles(VOICE_KITTEN_FR="mini")), 8)
        self.assertEqual(len(profiles(VOICE_KITTEN_FR="1")), 8)
        self.assertEqual(
            set(profiles()), {"ff_amelie", "ff_lea", "fm_theo", "fm_baptiste"}
        )
        self.assertEqual(profiles()["ff_amelie"]["gender"], "female")
        self.assertEqual(profiles()["fm_theo"]["gender"], "male")
        self.assertEqual(set(profiles(VOICE_KOKORO_IDS="fm_theo")), {"fm_theo"})
        self.assertFalse(set(ALL_VOICES) & set(kitten.KITTEN_FR))
        for key, row in profiles(VOICE_KITTEN_FR="all").items():
            self.assertEqual(MODEL_LANG[key], "fr-fr")
            self.assertEqual(row["license"], "Apache-2.0")
            self.assertEqual(row["sources"], [key[3:]])
        for env in (
            {"VOICE_LOCAL": "0"},
            {"VOICE_KITTEN_FR": "0"},
            {"VOICE_KOKORO_LANGS": "en"},
            {"VOICE_KOKORO_IDS": "ff_siwis"},
            {"VOICE_KITTEN_FR": "../pico"},
            {"VOICE_KOKORO_URL": "https://example.com"},
            {"VOICE_KOKORO_URL": ""},
        ):
            self.assertFalse(profiles(**env))

    def test_inventory_and_offline_verify(self):
        small = {"vocab.json": (3, hashlib.sha256(b"abc").hexdigest())}
        with (
            TemporaryDirectory() as temp,
            patch.dict(os.environ, VOICE_KITTEN_FR="pico"),
            patch.dict(kitten.ASSETS, pico=small),
            patch("scripts.kitten_fr.urlopen") as network,
        ):
            base = Path(temp)
            catalog = base / "voices-v1.0.bin"
            self.assertEqual(installed(catalog), [])
            with self.assertRaises(FileNotFoundError):
                install(base, "pico", check=True)
            folder = base / "kitten-fr" / "pico"
            folder.mkdir(parents=True)
            file = folder / "vocab.json"
            file.write_bytes(b"xx")
            self.assertEqual(installed(catalog), [])
            file.write_bytes(b"abc")
            self.assertEqual(len(installed(catalog)), 4)
            self.assertEqual(kitten.checked_bytes(folder, "pico", file.name), b"abc")
            file.write_bytes(b"bad")
            with self.assertRaises(RuntimeError):
                install(base, "pico", check=True)
            network.assert_not_called()

    def test_audio_level_trim_and_invalid_output(self):
        signal = np.zeros(9000, dtype=np.float32)
        signal[3000:4300] = 2
        out = np.frombuffer(kitten._pcm(signal), dtype="<i2")
        self.assertEqual(np.flatnonzero(out)[0], 1200)
        self.assertEqual(len(out), 1200 + 1300 + 2280)
        self.assertLess(out.max(), 32767)
        for data in [
            np.zeros(12),
            np.array([np.nan]),
            np.array([np.inf]),
            np.ones((2, 4)),
        ]:
            with self.assertRaises(ValueError):
                kitten._pcm(data)

    def test_quick_pico_needs_quiet_headroom_and_updates_alignment_offset(self):
        x = np.zeros(9000, dtype=np.float32)
        x[3000:4300] = 0.3
        stable, offset = kitten._pcm(x, with_crop=True)
        quick, crop = kitten._pcm(x, with_crop=True, quick=True)
        self.assertEqual(quick, stable[1440:])
        self.assertEqual(crop, offset + 720)
        self.assertEqual(np.flatnonzero(np.frombuffer(quick, dtype="<i2"))[0], 480)
        x[2030] = 0.0003  # low initial energy must survive the optional trim
        self.assertEqual(kitten._pcm(x, quick=True), kitten._pcm(x))
        self.assertEqual(kitten._pcm(x[2200:], quick=True), kitten._pcm(x[2200:]))
        x[0] = 0.004
        self.assertEqual(kitten._pcm(x, quick=True), kitten._pcm(x))

    def test_nano_requires_measured_silence_before_cutting(self):
        x = np.ones(600 * 60, dtype=np.float32) * 0.1
        self.assertEqual(kitten._nano_start(x, 35), 0)
        x[25 * 600 : 30 * 600] = 0
        self.assertIn(kitten._nano_start(x, 35), range(26 * 600, 29 * 600))
        self.assertEqual(kitten._nano_start(x, 70), 0)
        self.assertEqual(kitten._nano_start(x, 4), 0)
        self.assertEqual(len(kitten._pcm(x)), len(x) * 2)

    def test_token_bounds_without_truncation(self):
        vocab = {"b": 44, "ɔ": 76, "̃": 17, " ": 16}
        words = list(kitten._groups("bɔ̃ " * 80, vocab))
        self.assertGreater(len(words), 1)
        self.assertEqual(sum(np.count_nonzero(ids == 44) for ids in words), 80)
        for ids in words:
            self.assertLessEqual(ids.size, 183)
            self.assertEqual(ids[0, 0], 0)
            self.assertEqual(ids[0, -2:].tolist(), [10, 0])
        for bad in ["", "b" * 181, "...", "b " * 1600]:
            with self.assertRaises(ValueError):
                list(kitten._groups(bad, vocab))


class KittenHTTP(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        env = patch.dict(
            os.environ,
            {
                "MODEL_WARMUP": "0",
                "VOICE_QWEN": "0",
                "VOICE_KITTEN_FR": "pico",
                "VOICE_KOKORO_IDS": "",
                "VOICE_LOCAL": "1",
                "VOICE_KOKORO": "1",
                "VOICE_KOKORO_LANGS": "fr",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(TestServer(create()))
        self.addAsyncCleanup(self.client.close)
        await self.client.start_server()
        os.environ["VOICE_KOKORO_URL"] = str(self.client.make_url("/")).rstrip("/")

    async def test_unavailable_never_emits_pcm(self):
        with (
            TemporaryDirectory() as temp,
            patch("engine.inference.BASE", Path(temp)),
            patch("scripts.kitten_fr.urlopen") as network,
        ):
            for voice, status in [
                ("ff_juliette", 400),
                ("ff_unknown", 400),
                ("ff_amelie", 503),
            ]:
                res = await self.client.post(
                    "/v1/audio/speech",
                    json={
                        "input": "Bonjour.",
                        "voice": voice,
                        "stream": True,
                        "response_format": "pcm",
                    },
                )
                self.assertEqual(res.status, status)
                self.assertNotEqual(res.content_type, "audio/pcm")
                await res.read()
            network.assert_not_called()

    async def test_existing_http_route_keeps_style_speed_and_diction(self):
        model = Mock()
        model.run.return_value = [np.ones(4800, dtype=np.float32) * 0.17]
        phones = Mock()
        phones.phonemize.return_value = ["bɔ̃"]
        styles = {"theo": np.zeros((510, 256), dtype=np.float32)}
        styles["theo"][5] = 0.5
        with patch(
            "engine.kitten._load",
            return_value=(model, {"b": 44, "ɔ": 76, "̃": 17}, styles, phones),
        ):
            frames = [
                w async for w in synthesize("RDV à 14h05.", "fm_theo", 1.0, "warm")
            ]
        msg = phones.phonemize.call_args.args[0][0]
        self.assertIn("quatorze heures cinq", msg)
        self.assertGreater(len(frames), 1)
        self.assertTrue(all(pcm_info(w, 24000)[0] for w in frames))
        feed = model.run.call_args.args[1]
        self.assertEqual(feed["input_ids"].tolist(), [[0, 44, 76, 17, 10, 0]])
        self.assertEqual(feed["style"][0, 0], 0.5)
        self.assertLess(feed["speed"][0], 1)

    async def test_missing_kitten_announces_local_fallback_before_playback(self):
        from engine.server import app_for

        key = "test-kitten-fr-local-preview-012345"
        os.environ["VOICE_KOKORO_IDS"] = "fm_theo"
        with TemporaryDirectory() as temp, patch("engine.inference.BASE", Path(temp)):
            async with TestClient(
                TestServer(app_for({"a": key}, ":memory:"))
            ) as client:
                ticket = await client.post(
                    "/v1/tickets",
                    headers={"Authorization": "Bearer " + key},
                    json={"botId": "local", "mode": "preview", "consent": True},
                )
                ws = await client.ws_connect("/v1/voice/local")
                await ws.send_json(
                    {
                        "type": "hello",
                        "ticket": (await ticket.json())["ticket"],
                        "mode": "preview",
                        "sampleRate": 16000,
                        "voice": "fm_theo",
                        "lang": "fr",
                    }
                )
                self.assertEqual((await ws.receive_json())["tts"], "kitten")
                await ws.send_json({"type": "preview", "text": "Bon dimanche."})
                notices = []
                heard = False
                while True:
                    event = await ws.receive_json(timeout=8)
                    if event["type"] == "notice":
                        self.assertFalse(heard)
                        notices.append((event["key"], event["voice"]))
                    if event["type"] == "audio":
                        self.assertEqual(notices, [("call.fallback", "espeak-fr-m")])
                        self.assertEqual(event["voice"], "espeak-fr-m")
                        heard |= any(pcm_info(await ws.receive_bytes())[0])
                        await ws.send_json({"type": "played", "id": event["id"]})
                    if event["type"] == "drained":
                        break
                self.assertTrue(heard)
                await ws.close()
