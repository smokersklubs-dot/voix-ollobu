"""Private on-host worker with Ollobu's existing whisper.cpp and Kokoro HTTP APIs."""

import asyncio
import hashlib
import os
import re
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from aiohttp import web

from . import world
from .alignment import MIME, prefix
from .audio import pcm_info, wav
from .catalogue import EXTRA_VOICES, extra_languages, installed, style_vector
from .catalogue import MODEL_LANG as LANG
from .controls import DEFAULTS, RESPONSES
from .device import policy, speech_providers
from .dialogue import direct_request
from .glossary import HEADER, prompt, pronounce
from .isolate import offline
from .kitten import KITTEN_FR
from .kitten import enabled as kitten_packs
from .kitten import speak as kitten_speak
from .levels import balance, voice_gain
from .prosody import french
from .whisper_device import load_whisper, requested as whisper_requested

BASE = Path(os.getenv("MODEL_DIR", "models"))
THREADS = int(os.getenv("MODEL_THREADS", "3"))


def fast_cpu_enabled():
    return os.getenv("VOICE_V24_CPU_FAST") == "1" and policy()["stt"] == "cpu"


TINY_SHA256 = "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21"


def v26_cpu_enabled():
    return fast_cpu_enabled() and os.getenv("VOICE_V26_CPU_FAST") == "1"


def tiny_confident(text, probs):
    # Tiny is less accurate than Base. Only allow a high-confidence draft;
    # all other turns retain the existing higher-capacity refinement path.
    return (bool(text.strip()) and len(probs) >= 3
            and min(probs) >= 0.25 and sum(probs) / len(probs) >= 0.88
            and not any(c.isdigit() for c in text)
            and "[" not in text and "♪" not in text)


def cpu_audio_context(samples):
    # Whisper encoder frames represent 20 ms. Keep at least 2.56 s,
    # round up to a 32-frame boundary with padding for a trailing word.
    return max(128, min(512, ((max(samples, 32000) + 319) // 320 + 16 + 31) // 32 * 32))


def whisper_text(recognizer, x, lang, ctx, hint):
    """Run on the model's serial lane, both on the host and the paired PC."""
    if len(x) < 32000:
        x = np.pad(x, (0, 32000 - len(x)))
    # pywhispercpp reuses mutable parameters on the serial STT lane.
    # An empty prompt explicitly overwrites any preceding request.
    try:
        result = recognizer.transcribe(
            x,
            language=lang,
            temperature=0.0,
            temperature_inc=0.0,
            audio_ctx=ctx,
            no_context=True,
            initial_prompt=hint,
        )
    finally:
        if hint:
            recognizer._params.initial_prompt = ""
    text = " ".join(seg.text.strip() for seg in result if seg.text.strip())
    if re.search(r"(.{2,48}?)\1{7,}", text):
        # Reject a decoder loop instead of sending it to the agent.
        text = ""
    return text


def whisper_probabilities(recognizer):
    import _pywhispercpp as pw

    # A decoder score is a heuristic, not calibrated word confidence.
    # Only look at this request's tokens on the serial native lane.
    c = recognizer._ctx
    return [
        pw.whisper_full_get_token_p(c, j, k)
        for j in range(pw.whisper_full_n_segments(c))
        for k in range(1, pw.whisper_full_n_tokens(c, j) - 1)
    ]


def _refined_transcript(text, lang, probs):
    uncertain = not probs or (
        sum(probs) / len(probs) < 0.67 and min(probs) < 0.14
    )
    return {"text": text, "language": lang, "uncertain": uncertain}


def balanced_turn(text, probs, samples):
    """Allow a middling mean only with several words and no weak token."""
    return (
        samples <= 40960
        and len(probs) >= 4
        and sum(probs) / len(probs) >= 0.68
        and min(probs) >= 0.35
        and not any(c.isdigit() for c in text)
        and sum(any(c.isalpha() for c in word) for word in text.split()) >= 4
    )


def kokoro_pcm(synth, text, voice, speed):
    selector = style_vector(voice, synth.voices)
    if LANG[voice] == "zh":
        from .mandarin import phonemize

        samples, rate = synth.create(
            phonemize(text), voice=selector, speed=speed, is_phonemes=True
        )
    else:
        samples, rate = synth.create(
            text, voice=selector, speed=speed, lang=LANG[voice]
        )
    if (
        rate != 24000
        or not len(samples)
        or len(samples) > 4000000
        or not np.isfinite(samples).all()
    ):
        raise ValueError("invalid PCM")
    samples *= min(1.0, 0.96 / max(0.01, float(np.abs(samples).max())))
    return (samples * 32767).astype("<i2").tobytes()


class Models:
    def __init__(self):
        # One serial lane per native context, including after client cancellation.
        self.pools = {
            k: ThreadPoolExecutor(1, thread_name_prefix=k, initializer=offline)
            for k in ("stt", "tts", "llm", "direct")
        }
        self.fast_asr = self.fr_asr = self.asr = self.synth = self.chat = None
        self.stt_status = {}
        self.limit = asyncio.Semaphore(6)
        self.recognitions = 0
        self.stt_active = threading.Event()
        self.fixed = {}  # Only stock phrases, never dynamically populated by a request.

    async def recognize(
        self,
        raw,
        lang,
        preview,
        *,
        glossary=None,
        short_read=False,
        conversational=False,
        refine=False,
        accept_refined=False,
    ):
        # Previews are disposable. Do not feed stale work to the single native
        # context while another client is already waiting for a final result.
        if preview and (self.recognitions or self.stt_active.is_set()):
            return {"text": "", "language": lang, "partialSkipped": True}
        queued = time.monotonic()

        def run():
            # A preview admitted while idle may have waited on the shared
            # semaphore or executor. Check again on the native lane: if a
            # final recognition arrived meanwhile, discard only the preview.
            if preview and self.recognitions > 1:
                return {"text": "", "language": lang, "partialSkipped": True}
            begin = time.monotonic()
            kwargs = {"glossary": glossary} if glossary is not None else {}
            if conversational:
                kwargs["conversational"] = True
            if refine:
                kwargs["refine"] = True
            if accept_refined:
                kwargs["accept_refined"] = True
            if short_read:
                kwargs["short_read"] = True
            # Cancelling the HTTP task cannot stop native whisper.cpp.
            # Keep previews off its single lane until it really returns.
            self.stt_active.set()
            try:
                result = self.decode(raw, lang, True, preview, **kwargs)
            finally:
                self.stt_active.clear()
            result["queueMs"] = round(1000 * (begin - queued), 1)
            result["computeMs"] = round(1000 * (time.monotonic() - begin), 1)
            return result

        self.recognitions += 1
        try:
            return await self.run("stt", run)
        finally:
            self.recognitions -= 1

    def decode(
        self,
        raw,
        lang,
        with_language=False,
        preview=False,
        *,
        glossary=None,
        short_read=False,
        conversational=False,
        refine=False,
        accept_refined=False,
    ):
        hint = prompt(glossary, lang)
        short_read = (
            short_read
            and not preview
            and lang == "fr"
            and not hint
            and 51200 <= len(raw) <= 81920
        )
        conversational = (
            conversational
            and not preview
            and lang == "fr"
            and not hint
            and 51200 <= len(raw) <= 153600
        )
        # Experimental: when the short French conversation would otherwise
        # run Base and then Small, try the quantized Small decoder directly.
        # The existing confidence/refinement contract still applies.
        small_first = (
            conversational and os.getenv("WHISPER_FR_SMALL") == "1"
            and os.getenv("VOICE_V22_ASR_SMALL_FIRST") == "1"
        )
        french_final = small_first or (
            not conversational
            and not short_read
            and lang == "fr"
            and not preview
            and 51200 <= len(raw) <= 256000
            and os.getenv("WHISPER_FR_SMALL") == "1"
        )
        fast = conversational and fast_cpu_enabled() and not small_first and not refine
        tiny = fast and v26_cpu_enabled()
        recognizer = self.fast_asr if fast else self.fr_asr if french_final else self.asr
        if recognizer is None:
            from pywhispercpp.model import Model

            model = BASE / (
                "ggml-tiny.bin" if tiny else "ggml-base-q5_1.bin" if fast else "ggml-small-q5_1.bin"
                if french_final
                else os.getenv("WHISPER_FILE", "ggml-base.bin")
            )
            if not model.is_file():
                raise RuntimeError("model missing")
            if tiny:
                with model.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if digest != TINY_SHA256:
                    raise RuntimeError("Whisper Tiny SHA256 incorrect")
            recognizer, proof = load_whisper(
                Model, str(model.resolve()),
                n_threads=int(os.getenv("WHISPER_THREADS", str(THREADS))),
                print_progress=False,
                print_realtime=False,
                print_timestamps=False,
                no_context=True,
            )
            if tiny:
                proof = dict(proof, model=model.name, sha256=digest)
            self.stt_status["fast" if fast else "small" if french_final else "base"] = proof
            if fast:
                self.fast_asr = recognizer
            elif french_final:
                self.fr_asr = recognizer
            else:
                self.asr = recognizer
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        # Short isolated clips can lose complete words with a reduced encoder
        # context. Use the original length, before decoder padding.
        use_short_context = (preview or len(x) >= 25600) and len(x) <= 128000
        ctx = int(os.getenv("WHISPER_AUDIO_CTX", "0")) if use_short_context else 0
        if os.getenv("WHISPER_ADAPT") == "1" and ctx == 512 and len(x) <= 64000:
            # A shortened English window can repeat or drop entire utterances
            # when a vocabulary hint is present. Keep the configured context.
            if lang == "en" and not hint:
                ctx = 256
            if lang == "fr" and not preview and len(x) < 31200:
                ctx = 0
        if short_read:
            ctx = 160
        if conversational:
            ctx = 160 if len(x) <= 40960 else 224 if len(x) <= 57600 else 288
        if fast:
            ctx = cpu_audio_context(len(x))
        if french_final:
            ctx = 192 if len(x) <= 54400 else 256 if len(x) <= 71200 else 512
        compact_window = french_final and not hint and len(x) <= 40960
        compact = refine and compact_window
        balanced = os.getenv("VOICE_V19_ASR") == "1"
        conversation = os.getenv("VOICE_V21_CALL") == "1"
        if compact:
            # On the second pass give short, ambiguous turns more acoustic
            # context without modifying their pitch, speed or vocabulary.
            ctx = 128 if not (balanced or conversation) and len(x) <= 33600 else 160
        if preview and lang == "fr" and len(x) <= 54400 and ctx == 512:
            ctx = 192
        text = whisper_text(recognizer, x, lang, ctx, hint)
        if compact and (not text or "[" in text or "♪" in text):
            # A shortened window can loop. Retry once with the normal context.
            return self.decode(raw, lang, with_language, preview)
        if (conversational or (refine and french_final and not hint)) and with_language:
            probs = whisper_probabilities(recognizer)
            if not conversational:
                return _refined_transcript(text, lang, probs)
            direct = conversation and direct_request(text)
            # Very short requests have little redundancy. One merged
            # word can change the whole subject despite a decent mean.
            sparse = direct and len(text.rstrip(" .!?").split()) <= 3
            if (
                (tiny and not tiny_confident(text, probs))
                or not text
                or not probs
                or not (
                    sum(probs) / len(probs) >= (0.80 if sparse else 0.74)
                    or ((balanced or direct)
                        and balanced_turn(text, probs, len(x)))
                )
                or min(probs) < 0.105
                or "[" in text
                or "♪" in text
            ):
                if small_first and accept_refined and not compact_window:
                    # Beyond the compact window a second Small pass would use
                    # the same PCM, model and context. Apply the normal final
                    # confidence rule here, without granting draft privileges.
                    return _refined_transcript(text, lang, probs)
                # Defer the second decode to the still-connected caller. A
                # cancelled pause must not monopolize the native STT lane.
                return {"text": "", "language": lang, "refine": True}
            return {"text": text, "language": lang, "draft": "qwen-local-v1"}
        if not with_language:
            return text
        if lang == "auto":
            import _pywhispercpp as pw

            lang = pw.whisper_lang_str(pw.whisper_full_lang_id(recognizer._ctx))
        return {"text": text, "language": lang}

    def speak(self, text, voice, speed):
        offline()
        if (voice, text, speed) in self.fixed:
            return self.fixed[voice, text, speed]
        if voice in world.TONIC:
            return world.tonic_audio(BASE, text, voice, speed, THREADS)
        if voice in KITTEN_FR or voice in world.KIT or voice in world.MIXES:
            return kitten_speak(BASE, text, voice, speed, THREADS)
        if self.synth is None:
            import onnxruntime as rt
            from kokoro_onnx import Kokoro

            rt.disable_telemetry_events()
            opts = rt.SessionOptions()
            if os.getenv("VOICE_ONNX_ARENA") == "0":
                opts.enable_cpu_mem_arena = False
                opts.enable_mem_pattern = False
            opts.intra_op_num_threads = THREADS
            opts.inter_op_num_threads = 1
            opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
            expected = speech_providers(rt, opts)
            session = rt.InferenceSession(
                str(BASE / "kokoro-v1.0.int8.onnx"),
                sess_options=opts,
                providers=expected,
            )
            if session.get_providers()[0] != expected[0]:
                raise RuntimeError("Fournisseur audio demandé non chargé")
            session.disable_fallback()
            self.synth = Kokoro.from_session(session, str(BASE / "voices-v1.0.bin"))
        return kokoro_pcm(self.synth, text, voice, speed)

    async def run(self, key, fn, *args, timeout=35):
        async with asyncio.timeout(timeout), self.limit:
            return await asyncio.get_running_loop().run_in_executor(
                self.pools[key], fn, *args
            )


def split_speech(text):
    """Preserve punctuation. Do not cut decimal numbers or initials mid-token."""
    while len(text) > 90:
        punctuation = list(re.finditer(r"[。！？；，]|[.!?;,](?=\s)", text[:150]))
        cut = next((m.end() for m in punctuation if m.end() >= 24), None)
        if not cut:
            cut = text.rfind(" ", 60, 140)
        if not cut or cut < 0:
            cut = 120
        yield text[:cut]
        text = text[cut:].lstrip()
    if text:
        yield text


def create(*, models=None):
    m = Models() if models is None else models

    @web.middleware
    async def guard(r, handler):
        if "Origin" in r.headers:
            raise web.HTTPForbidden()
        try:
            return await handler(r)
        except (ValueError, TypeError, KeyError, wave.Error, EOFError):
            raise web.HTTPBadRequest() from None
        except web.HTTPException:
            raise
        except Exception:
            raise web.HTTPServiceUnavailable(text="Modèle local indisponible") from None

    app = web.Application(client_max_size=2100000, middlewares=[guard])

    def glossary_for(r, lang):
        keys = r.headers.getall(HEADER, [])
        if len(keys) > 1:
            raise web.HTTPBadRequest()
        glossary = keys[0] if keys else None
        prompt(glossary, lang)
        return glossary

    async def inference(r):
        # aiohttp.request.post would spool uploaded WAVs to disk. Keep bounded data in RAM.
        if r.content_type != "multipart/form-data":
            raise web.HTTPUnsupportedMediaType()
        form = await r.multipart()
        post = {}
        total = 0
        async for part in form:
            if not getattr(part, "name", None) or len(post) >= 16 or part.name in post:
                raise web.HTTPBadRequest()
            field = bytearray()
            while chunk := await part.read_chunk(8192):
                total += len(chunk)
                if total > 1940000 or (
                    part.name != "file" and len(field) + len(chunk) > 4096
                ):
                    raise web.HTTPBadRequest()
                field.extend(chunk)
            post[part.name] = bytes(field)
        lang = post.get("language", b"auto").decode("ascii")
        if (
            lang not in {"fr", "en", "zh", "auto"}
            and lang not in extra_languages()
            and not world.supports(lang)
        ):
            raise web.HTTPBadRequest()
        raw, _ = pcm_info(post["file"], 16000)
        glossary = glossary_for(r, lang)
        options = {}
        if (
            os.getenv("VOICE_LOW_LATENCY") == "1"
            and os.getenv("VOICE_QWEN") == "1"
            and r.headers.get("X-Ollobu-Conversation") == "1"
        ):
            options["conversational"] = True
            if r.headers.get("X-Ollobu-Accept-Refined") == "1":
                options["accept_refined"] = True
        elif (
            os.getenv("VOICE_LOW_LATENCY") == "1"
            and os.getenv("VOICE_QWEN") == "1"
            and r.headers.get("X-Ollobu-Refine") == "1"
        ):
            options["refine"] = True
        elif r.headers.get("X-Ollobu-Short-Read") == "1":
            options["short_read"] = True
        result = await m.recognize(
            raw,
            lang,
            r.headers.get("X-Ollobu-Partial") == "1",
            glossary=glossary,
            **options,
        )
        if glossary is not None and not result.get("partialSkipped"):
            result["glossary"] = glossary
        return web.json_response(result)

    async def speech(r):
        body = await r.json()
        # Ollobu validates the Kokoro wire convention {language}{gender}_name.
        voice = "fr-nacre" if body["voice"] == "ff_nacre" else body["voice"]
        speed = float(body.get("speed", 1))
        text = body["input"]
        fmt = body.get("response_format", "wav")
        if (
            voice not in LANG
            or (voice in world.PROFILES and not world.active(voice))
            or (
                voice in EXTRA_VOICES
                and EXTRA_VOICES[voice][1] not in extra_languages()
            )
            or (voice in KITTEN_FR and KITTEN_FR[voice]["pack"] not in kitten_packs())
            or not 0.25 <= speed <= 4
            or fmt not in ("pcm", "wav")
            or not isinstance(text, str)
            or not 1 <= len(text.strip()) <= 1000
        ):
            raise web.HTTPBadRequest()
        lang = LANG[voice][:2]
        glossary = glossary_for(r, lang)
        if glossary is not None:
            text = pronounce(text, lang, glossary)
            if len(text) > 1000:
                raise ValueError("expanded notation")
        if LANG[voice] == "fr-fr" and r.headers.get("X-Ollobu-Diction") != "ready":
            # The original Ollobu client calls this endpoint directly.
            text = french(text)
            if not text or len(text) > 1600:
                raise ValueError("expanded text")
        # Legacy aligned streams and the studio balance after prosody. The
        # application's standard Kokoro client consumes PCM or WAV directly.
        # A legacy contour-only request also expects unmodified PCM if the
        # service cannot supply its requested alignment format.
        client_levels = (
            r.headers.get("X-Ollobu-Level") == "client-v1"
            or "X-Ollobu-Contour" in r.headers
        )
        gain = None if client_levels else voice_gain(voice)
        if fmt == "wav" or not body.get("stream", False):
            pcm = await m.run("tts", m.speak, text, voice, speed)
            pcm = balance(pcm, gain)
            return web.Response(
                headers={"Cache-Control": "no-store"},
                body=wav(pcm, 24000) if fmt == "wav" else pcm,
                content_type="audio/wav" if fmt == "wav" else "audio/pcm",
            )
        sent = 0
        aligned = (
            voice in KITTEN_FR or voice in world.KIT or voice in world.MIXES
        ) and r.headers.get("X-Ollobu-Alignment") == "kitten-v1"
        contour = r.headers.get("X-Ollobu-Contour")
        styled = aligned and contour in ("warm", "lively", "calm", "neutral")
        out = web.StreamResponse(
            headers={
                "Content-Type": MIME if aligned else "audio/pcm",
                "Cache-Control": "no-store",
            }
        )
        if styled:
            out.headers["X-Ollobu-Contour"] = "pitch-v1"

        def expressive(line, selected, tempo):
            # One serial lane entry for synthesis and intonation. Never change
            # the cached voice or send predicted intervals after a size change.
            from .alignment import PredictedAudio
            from .prosody import render_intonation

            source = m.speak(line, selected, tempo)
            adjusted = PredictedAudio(
                render_intonation(source, line, contour, voice=selected)
            )
            if len(adjusted) != len(source):
                raise ValueError("Durée audio incohérente")
            adjusted.alignment = getattr(source, "alignment", ())
            return adjusted

        render = expressive if styled and contour != "neutral" else m.speak
        try:
            for clause in split_speech(text.strip()):
                audio = await m.run("tts", render, clause, voice, speed)
                alignment = getattr(audio, "alignment", ())
                if sent + len(audio) > 8 * 1024 * 1024:
                    raise ValueError("too much audio")
                if sent == 0:
                    await out.prepare(r)
                if aligned:
                    await out.write(prefix(audio, alignment))
                await out.write(audio if aligned else balance(audio, gain))
                sent += len(audio)
            await out.write_eof()
        except Exception:
            # Never finish a damaged PCM body with a successful EOF. A client
            # that received samples must not replay the beginning on fallback.
            if not out.prepared:
                raise
            if r.transport:
                r.transport.close()
        return out

    async def catalog(r):
        entries = installed(BASE / "voices-v1.0.bin")
        return web.json_response(
            {
                "voices": entries,
                "default_voice": "ff_siwis"
                if any(v["id"] == "ff_siwis" for v in entries)
                else None,
            }
        )

    async def health(r):
        return web.json_response(
            {
                "status": "up",
                "requested": policy(),
                "dialogue": getattr(m, "llm_status", None),
                "speechRecognition": dict(getattr(m, "stt_status", {})),
                "loaded": {
                    "stt": m.asr is not None,
                    "frFinal": m.fr_asr is not None
                    if os.getenv("WHISPER_FR_SMALL") == "1"
                    else m.asr is not None,
                    "tts": m.synth is not None,
                    "llm": m.chat is not None,
                },
            }
        )

    async def cleanup(app):
        for pool in m.pools.values():
            pool.shutdown(wait=True, cancel_futures=True)

    direct_dir = os.getenv("VOICE_DIRECT_DIR")
    if direct_dir:
        from .direct import respond

        direct_lane = asyncio.Lock()

        async def audio_chat(r):
            if r.content_type != "audio/wav":
                raise web.HTTPUnsupportedMediaType()
            data = await r.read()
            pcm, _ = pcm_info(data, 16000)
            if len(pcm) > 16000 * 2 * 12:
                raise web.HTTPBadRequest()
            if direct_lane.locked():
                raise web.HTTPTooManyRequests()
            cancel = threading.Event()
            try:
                async with direct_lane:
                    result = await m.run(
                        "direct", lambda: respond(data, Path(direct_dir), cancel=cancel)
                    )
                    return web.Response(
                        body=result.audio,
                        content_type="audio/wav",
                        headers={"Cache-Control": "no-store"},
                    )
            finally:
                cancel.set()

        app.router.add_post("/internal/direct", audio_chat)
    app.router.add_get("/health", health)
    app.router.add_post("/inference", inference)
    app.router.add_post("/v1/audio/speech", speech)
    app.router.add_get("/v1/audio/voices", catalog)
    if os.getenv("VOICE_QWEN") == "1":
        from .qwen import routes

        routes(app, m)

    async def warm(app):
        await m.run("stt", m.decode, bytes(64000), "en")
        if os.getenv("WHISPER_FR_SMALL") == "1":
            await m.run("stt", m.decode, bytes(64000), "fr")
        if fast_cpu_enabled():
            await m.run("stt", lambda: m.decode(bytes(64000), "fr", True, conversational=True))
        if not kitten_packs() or os.getenv("VOICE_LAZY_KOKORO") != "1":
            await m.run("tts", m.speak, "Bonjour.", "ff_siwis", 1.0, timeout=90)
        for pack in kitten_packs():
            # Fail startup on incomplete weights, not during the first call.
            stock = next(k for k, v in KITTEN_FR.items() if v["pack"] == pack)
            await m.run("tts", m.speak, "Bonjour.", stock, 1.0, timeout=90)
        if os.getenv("VOICE_WARM_STATUS") == "1" and "pico" in kitten_packs():
            from .prosody import contextual_rate
            from .service_intents import STATUS
            from .tts import _diction

            for voice in ("ff_amelie", "fm_theo"):
                for words in STATUS.values():
                    text = _diction(words["fr"], "fr")
                    speed = contextual_rate(text, 1.0, "neutral")
                    m.fixed[voice, text, speed] = await m.run(
                        "tts", m.speak, text, voice, speed
                    )
        if os.getenv("VOICE_WARM_CONTROLS") == "1":
            from .prosody import contextual_rate
            from .tts import _diction

            # Finite built-in greetings and acknowledgements only. Never cache
            # arbitrary questions or generated answers across accounts.
            greetings = {
                "fr": ("Bonjour !", "Bonjour!", "Salut !"),
                "en": ("Hello!", "Hi!"),
                "zh": ("你好！", "你好呀，"),
            }
            for lang, voice in DEFAULTS.items():
                for phrase in (RESPONSES[lang]["contact"], *greetings[lang]):
                    text = _diction(phrase, lang)
                    speed = contextual_rate(text, 1.0, "neutral")
                    m.fixed[voice, text, speed] = await m.run(
                        "tts", m.speak, text, voice, speed
                    )

    async def verify_world(app):
        await asyncio.to_thread(world.preflight, BASE)

    if world.languages():
        app.on_startup.append(verify_world)
    if os.getenv("MODEL_WARMUP") == "1" or whisper_requested() == "cuda":
        app.on_startup.append(warm)
    app.on_cleanup.append(cleanup)
    return app


if __name__ == "__main__":
    web.run_app(
        create(),
        host=os.getenv("MODELS_BIND", "127.0.0.1"),
        port=int(os.getenv("MODELS_PORT", "8766")),
        access_log=None,
        handler_cancellation=True,
    )
