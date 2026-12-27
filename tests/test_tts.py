"""Network-free except for a loopback Kokoro wire-protocol fixture."""

import asyncio
import io
import os
import struct
import unittest
import wave
from contextlib import aclosing
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer

from engine import tts
from engine.catalogue import BASE_VOICES
from engine.prosody import FrenchDelivery


def unpack(chunk):
    with wave.open(io.BytesIO(chunk)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getcomptype()) == (1, 2, "NONE")
        return w.getframerate(), w.readframes(w.getnframes())


async def render(text, voice, **opts):
    return [chunk async for chunk in tts.synthesize(text, voice, **opts)]


class LocalSpeech(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clean = patch.dict(os.environ, {"VOICE_KOKORO_URL": ""})
        clean.start()
        self.addCleanup(clean.stop)
        self.available = {v["id"] for v in tts.voices() if v["available"]}

    def test_catalogue(self):
        vs = tts.voices()
        self.assertEqual(len(vs), len({v["id"] for v in vs}))
        self.assertFalse(any(v["provider"] == "kokoro" and v["available"] for v in vs))
        self.assertTrue(
            all(v["license"] and v["lang"] in ("fr", "en", "zh") for v in vs)
        )
        vs[0]["id"] = "tainted"
        self.assertNotEqual(tts.voices()[0]["id"], "tainted")

    def test_diction(self):
        self.assertEqual(tts._diction("Bonjour Ollobu.", "fr"), "Bonjour Ollobou.")
        self.assertNotIn("<", tts._diction("<audio src='invalide'>", "en"))
        self.assertNotIn("[[", tts._diction("[[fake phonemes]]", "en"))

    def test_french_timing_and_dates(self):
        examples = {
            "RDV le 01/05/2027 à 14h05.": "rendez-vous le premier mai deux mille vingt-sept à quatorze heures cinq.",
            "Vers 12:05, d’accord ?": "Vers midi cinq, d’accord?",
            "À 00h00": "À minuit",
            "Attendre 12h": "Attendre douze heures",
            "à 1 h 15": "à une heure quinze",
            "8 h et 17 h": "huit heures et dix-sept heures",
            "Le 29/02/2025 à 25:71": "Le 29/02/2025 à 25:71",
            "12:45:07 ou 10h75": "12:45:07 ou 10h75",
        }
        for source, expected in examples.items():
            with self.subTest(source=source):
                self.assertEqual(tts._diction(source, "fr"), expected)

    def test_french_price_and_diction(self):
        for source, expected in {
            "12,50 €": "douze euros cinquante",
            "0,01 €": "un centime",
            "1,05 EUR": "un euro et cinq centimes",
            "1\u202f092 €": "mille quatre-vingt-douze euros",
            "71 €": "soixante et onze euros",
            "200 €": "deux cents euros",
            "1,234 €": "1,234 €",
            "Mme Martin, le PDF… ça va ?": "Madame Martin, le P D F, ça va?",
            "20 % — 28 °C": "20 pour cent, 28 degrés Celsius",
        }.items():
            with self.subTest(source=source):
                self.assertEqual(tts._diction(source, "fr"), expected)
        self.assertEqual(tts._diction("14:05, 12,50 €", "en"), "14:05, 12,50 €")

    def test_french_colour_keeps_sample_clock_across_boundaries(self):
        pcm = struct.pack("<6h", 128, -129, 32767, -32768, 12000, 0) * 75
        processed = []
        for style in tts.STYLES:
            a = FrenchDelivery("Bonjour", style, 24000)
            b = FrenchDelivery("Bonjour", style, 24000)
            complete = a.apply(pcm)
            parts = [b.apply(pcm[i : i + 38]) for i in range(0, len(pcm), 38)]
            self.assertEqual(complete, b"".join(parts))
            self.assertEqual(len(pcm), len(complete))
            self.assertEqual(b.tail(), b"")
            if style == "neutral":
                self.assertEqual(complete, pcm)
            else:
                self.assertLess(
                    max(abs(n) for (n,) in struct.iter_unpack("<h", complete)), 32767
                )
            processed.append(complete)
        self.assertEqual(len(set(processed)), 4)

    def test_french_pause_counts_provider_silence_once(self):
        for style, duration in (
            ("lively", 85),
            ("warm", 165),
            ("calm", 210),
            ("neutral", 125),
        ):
            with self.subTest(style=style):
                delivery = FrenchDelivery("Ça va ?", style, 24000)
                self.assertEqual(delivery.tail(), b"")
                delivery.apply(struct.pack("<h", 300) + bytes(48 * 40))
                self.assertEqual(delivery.tail(), bytes(48 * (duration - 40)))
                delivery.apply(bytes(48 * 250))
                self.assertEqual(delivery.tail(), b"")

    async def test_validation(self):
        bad = [
            ("", "flite-slt", 1, "neutral"),
            ("…", "flite-slt", 1, "neutral"),
            ("x" * 1001, "flite-rms", 1, "neutral"),
            ("Hello", "slt:a=3", 1, "neutral"),
            ("hello", "flite-slt", float("nan"), "neutral"),
            ("hello", "flite-slt", True, "neutral"),
            ("hi", "flite-slt", 1, "shout"),
            ("hello", "ff_siwis", 1, "neutral"),
        ]
        for args in bad:
            with self.subTest(args=args), self.assertRaises(ValueError):
                await anext(tts.synthesize(*args))

    def check_pcm(self, chunks, hz):
        decoded = [unpack(piece) for piece in chunks]
        self.assertGreater(len(decoded), 2)
        self.assertTrue(all(rate == hz for rate, _ in decoded))
        self.assertEqual(len(decoded[0][1]), hz * 50 // 1000 * 2)
        self.assertTrue(
            all(len(pcm) == hz * 200 // 1000 * 2 for _, pcm in decoded[1:-1])
        )
        sound = b"".join(pcm for _, pcm in decoded)
        self.assertGreater(
            max(abs(x) for (x,) in struct.iter_unpack("<h", sound)), 1000
        )
        return sound

    async def test_flite_real_both_voices_and_cadence(self):
        if not {"flite-slt", "flite-rms"} <= self.available:
            self.skipTest("Linux FFmpeg with libflite required")
        phrase = "Good morning! What would you like to work on today?"
        left, right = await asyncio.gather(
            *(render(phrase, f"flite-{v}") for v in ("slt", "rms"))
        )
        original = self.check_pcm(left, 16000)
        self.assertNotEqual(original, self.check_pcm(right, 16000))
        faster = await render(phrase, "flite-slt", speed=1.3, style="lively")
        self.assertLess(len(self.check_pcm(faster, 16000)), len(original) * 0.85)

    async def test_espeak_real_multilingual_onsets(self):
        if not tts._HAS_WORKER:
            self.skipTest("Install espeakng-loader for phoneme tests")
        cases = {
            "fr": "Bonjour, sur quoi voulez-vous travailler aujourd’hui ?",
            "en": "Good morning! What would you like to work on today?",
            "zh": "你好，今天你想做什么？",
        }
        for lang, phrase in cases.items():
            samples = []
            for gender in ("f", "m"):
                with self.subTest(lang=lang, gender=gender):
                    parts = await render(
                        phrase, f"espeak-{lang}-{gender}", style="warm"
                    )
                    samples.append(self.check_pcm(parts, 22050))
                    self.assertGreater(sum(len(p.phonemes) for p in parts), 8)
                    for part in parts:
                        hz, raw = unpack(part)
                        onsets = [m["startMs"] for m in part.phonemes]
                        self.assertEqual(onsets, sorted(onsets))
                        self.assertTrue(
                            all(0 <= t < round(len(raw) * 500 / hz) for t in onsets)
                        )
                        self.assertTrue(all(m["phoneme"] for m in part.phonemes))
            self.assertNotEqual(*samples)

    async def test_cancel_reaps_worker_and_keeps_text_private(self):
        if not tts._HAS_WORKER:
            self.skipTest("Install espeakng-loader for subprocess tests")
        create_process = asyncio.create_subprocess_exec
        procs = []
        secret = "sentinelle-privée"

        async def watch(*argv, **kw):
            self.assertNotIn(secret, str(argv))
            self.assertNotIn("VOICE_KOKORO_URL", kw["env"])
            p = await create_process(*argv, **kw)
            procs.append(p)
            return p

        with patch.object(asyncio, "create_subprocess_exec", side_effect=watch):
            async with aclosing(
                tts.synthesize((secret + " ") * 50, "espeak-fr-m")
            ) as gen:
                await anext(gen)
        self.assertEqual(len(procs), 1)
        self.assertIsNotNone(procs[0].returncode)
        with self.assertRaises(StopAsyncIteration):
            await anext(gen)

    async def test_reject_odd_empty_wav_and_excess_bytes(self):
        for invalid in (b"", b"\0", b"RIFF" + b"\0" * 100, b"\1" * 4097):
            stream = asyncio.StreamReader()
            stream.feed_data(invalid)
            stream.feed_eof()
            with patch.object(tts, "MAX_PCM", 4096), self.assertRaises(RuntimeError):
                _ = [p async for p in tts._packets(stream, 16000)]


class KokoroProtocol(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.mode = "pcm"
        self.payload = bytes(range(256)) * 65
        app = web.Application()
        app.router.add_post("/v1/audio/speech", self.serve)
        self.server = TestServer(app)
        await self.server.start_server()
        self.addAsyncCleanup(self.server.close)
        cfg = patch.dict(
            os.environ,
            {
                "VOICE_KOKORO_URL": str(self.server.make_url("/")),
                "VOICE_LOCAL": "1",
                "VOICE_KOKORO": "1",
                "VOICE_KOKORO_LANGS": "fr,en",
                "VOICE_KOKORO_MIX": "0",
                "VOICE_FR_NACRE": "0",
                "VOICE_KOKORO_IDS": "",
            },
        )
        cfg.start()
        self.addCleanup(cfg.stop)

    async def serve(self, request):
        self.calls.append(await request.json())
        if self.mode == "redirect":
            raise web.HTTPTemporaryRedirect(location="/v1/audio/speech")
        if self.mode == "html":
            return web.Response(text="Refus", content_type="text/html")
        stream = web.StreamResponse(headers={"Content-Type": "audio/pcm"})
        await stream.prepare(request)
        for i in range(0, len(self.payload), 997):
            await stream.write(self.payload[i : i + 997])
        return stream

    def test_configuration(self):
        enabled = lambda: {
            v["id"]
            for v in tts.voices()
            if v["provider"] == "kokoro" and v["available"]
        }
        self.assertEqual(enabled(), {v for v in BASE_VOICES if not v.startswith("z")})
        with patch.dict(
            os.environ, {"VOICE_KOKORO_IDS": "ff_siwis,af_heart,am_michael"}
        ):
            self.assertEqual(enabled(), {"ff_siwis", "am_michael", "af_heart"})
        for key, value in (
            ("VOICE_LOCAL", "0"),
            ("VOICE_KOKORO", "0"),
            ("VOICE_KOKORO_URL", "https://example.org"),
        ):
            with patch.dict(os.environ, {key: value}):
                self.assertEqual(enabled(), set())

    async def test_stream_and_voice_mix(self):
        with patch.dict(os.environ, {"VOICE_KOKORO_MIX": "1"}):
            parts = await render("Good morning", "mix-amber")
        self.assertEqual(
            [len(unpack(p)[1]) for p in parts], [2400, 9600, len(self.payload) - 12000]
        )
        self.assertEqual(b"".join(unpack(p)[1] for p in parts), self.payload)
        self.assertEqual(
            self.calls,
            [
                {
                    "model": "kokoro",
                    "voice": "af_heart(2)+af_bella(1)",
                    "input": "Good morning",
                    "speed": 1.0,
                    "response_format": "pcm",
                    "stream": True,
                }
            ],
        )

    async def test_redirect_and_bad_type_never_retried(self):
        for self.mode in ("redirect", "html"):
            with self.assertRaises(RuntimeError):
                await render("Bonjour", "ff_siwis")
        self.assertEqual(len(self.calls), 2)

    async def test_french_adapter_uses_expansion_and_preserves_signal(self):
        self.payload = struct.pack("<h", 1500) * 8000
        parts = await render("RDV à 14h05 ?", "ff_siwis")
        self.assertEqual(self.calls[0]["input"], "rendez-vous à quatorze heures cinq?")
        self.assertEqual(len(unpack(parts[0])[1]), 2400)
        self.assertEqual(
            b"".join(unpack(p)[1] for p in parts), self.payload + bytes(48 * 125)
        )
        with self.assertRaises(ValueError):
            await render("14h05 " * 120, "ff_siwis")
        self.assertEqual(len(self.calls), 1)

    async def test_truncated_last_sample_never_replayed(self):
        self.payload += b"\x7f"
        chunks = []
        with self.assertRaises(RuntimeError):
            async for p in tts.synthesize("Bonjour", "ff_siwis"):
                chunks.append(p)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(len(self.calls), 1)
