"""One isolated lab connection. Ollobu uses the inference endpoints directly."""

import asyncio
import contextlib
import os
import re
import secrets
import time
from collections import OrderedDict

from . import controls, local_answers, pc_wire, world
from .anticipation import Draft, clear_question, persona
from .anticipation import eligible as may_overlap
from .audio import Endpoint, pcm_info
from .audio_ahead import AudioAhead, prefer_ahead
from .dialogue import (
    Delivery,
    follow_up,
    input_echo,
    lead_with_result,
    short_fact,
    spoken_clause,
    unfinished,
)
from .host import FinalTurn, VoiceHost
from .prosody import call_style, emotion_enabled
from .providers import LocalPiece, Transcript, sentences
from .service_intents import consultation, tracking_question
from .tts import STYLES, synthesize, voices


def needs_subject(text):
    """Elliptical French questions after a lost topic, never a new standalone request."""
    return bool(re.fullmatch(
        r"et (?:celui|celle|ceux|celles|en|pour) [\w'’ -]{1,60}[?.]?",
        text.strip(), re.I,
    ))


def catalog():
    return {v["id"]: v for v in voices() if v["available"]}


def settings(message, prev):
    lang = message.get("lang", prev.get("lang", "fr"))
    lang = lang.lower().split("-")[0] if isinstance(lang, str) else None
    voice = message.get("voice", prev.get("voice", ""))
    style = message.get("style", prev.get("style", "neutral"))
    speed = message.get("speed", prev.get("speed", 1.0))
    profile = message.get("profile", prev.get("profile", "auto"))
    options = catalog()
    if "voice" not in message and isinstance(voice, str) and voice not in options:
        voice = ""
    if (
        (lang != "auto" and not world.supports(lang))
        or profile not in ("auto", "calm", "bright", "focused", "gentle")
        or not isinstance(voice, str)
        or not isinstance(style, str)
        or style not in STYLES
        or type(speed) not in (float, int)
        or not 0.7 <= speed <= 1.4
        or (voice and voice not in options)
    ):
        raise ValueError("config")
    if (
        lang != "auto"
        and voice
        and options[voice]["lang"] != lang
        and world.languages()
    ):
        if "voice" in message:
            raise ValueError("Langue et voix incompatibles")
        voice = ""
    if not voice:
        candidates = [k for k, v in options.items() if v["lang"] == lang]
        if not candidates and (lang == "auto" or not world.languages()):
            candidates = list(options)
        voice = next(
            (
                k
                for k in candidates
                if options[k]["provider"] in ("kokoro", "kitten", "supertonic")
            ),
            next(iter(candidates), ""),
        )
    options = dict(lang=lang, voice=voice, speed=speed, style=style)
    if "profile" in message or "profile" in prev:
        options["profile"] = profile
    return options


class Session:
    def __init__(
        self,
        socket,
        state,
        account,
        bot,
        mode,
        opts,
        *,
        direct=False,
        host: VoiceHost | None = None,
    ):
        self.pc = None
        self.direct = direct
        self.host = host
        self.call_id = secrets.token_urlsafe(15)
        self.socket, self.state, self.providers = socket, state, state.providers
        self.account, self.bot, self.mode, self.opts = account, bot, mode, opts
        self.book = (
            state.learning.scope(account, bot)
            if mode != "preview" and not direct and hasattr(state, "learning")
            else None
        )
        self.snapshot = self.observation = None
        self.turn = self.seq = 0
        # Only the local, non-billable recognizer is eligible for early work.
        self.early = (
            mode == "call"
            and not direct
            and getattr(state, "early", False)
            and self.providers.stt == "whisper.cpp"
        )
        self.accelerate = (
            self.early
            and host is None
            and getattr(self.providers, "low_latency", False) is True
        )
        self.draft = None
        self.quick_facts = (
            host is None
            and self.early
            and getattr(state, "quick_facts", False) is True
            and self.providers.llm == "local"
        )
        self.short_reads = (
            self.early
            and (getattr(host, "short_reads", False) is True or self.quick_facts)
            and getattr(self.providers, "supports_short_read", False) is True
        )
        self.vad = Endpoint(early=self.early, short_reads=self.short_reads)
        self.prepared = None
        self.delivery = None
        self.muted = self.confirmed = self.closed = False
        self.capture_epoch = 0
        self.serial = asyncio.Lock()
        self.pending = {}
        self.credit = asyncio.Event()
        self.tasks = set()
        self.private_tasks = set()
        self.cache = OrderedDict()
        self.history = []
        self.unclear_topic = False
        self.times = {}
        self.origin = None

    def spawn(self, coro):
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    def stamp(self, key):
        if self.origin is not None:
            self.times.setdefault(
                key, round((time.monotonic() - self.origin) * 1000, 1)
            )

    async def emit(self, kind, binary=None, **data):
        epoch = self.turn
        async with self.serial:
            if self.closed or epoch != self.turn:
                return
            if (
                self.host is not None
                and self.host.allows(self.account, self.bot) is not True
            ):
                self.closed = True
                await self.socket.close(code=4403)
                return
            async with asyncio.timeout(4):
                await self.socket.send_json(
                    dict(
                        type=kind,
                        turn=epoch,
                        atMs=round(time.monotonic() * 1000),
                        **data,
                    )
                )
                if binary is not None:
                    await self.socket.send_bytes(binary)

    async def ready(self):
        await self.emit(
            "ready",
            callId=self.call_id,
            captureAck=True,
            captureEpoch=self.capture_epoch,
            manualAck=True,
            direct=self.direct,
            stt="off" if self.direct else self.providers.stt,
            tts="lfm-audio"
            if self.direct
            else catalog().get(self.opts["voice"], {}).get("provider"),
            llm="lfm-audio"
            if self.direct
            else "host"
            if self.host
            else self.providers.llm,
            voice="lfm-en" if self.direct else self.opts["voice"],
            profile=self.opts.get("profile", "auto"),
            mode=self.mode,
        )

    def busy(self):
        return any(not t.done() and not t.cancelling() for t in self.tasks)

    def commit_heard(self):
        if self.delivery is not None:
            previous = self.history[-1] if self.history else None
            self.delivery.remember(self.history)
            if self.history and self.history[-1] is not previous:
                if self.unclear_topic and getattr(self.providers, "conversation", False) is True:
                    # Only the first audible answer after a clarification can
                    # establish a new topic. Do not resurrect older pairs.
                    del self.history[:-2]
                self.unclear_topic = False
            self.delivery = None

    def dialogue_history(self):
        # Repeat still refers to the last played reply. The inference paths
        # must agree on what can supply context after an uncertain turn.
        if self.unclear_topic and getattr(self.providers, "conversation", False) is True:
            return []
        return list(self.history)

    def _glossary(self, lang):
        if self.book and getattr(self.providers, "supports_glossary", False):
            return self.book.glossary(self.snapshot, lang, self.mode)
        return {}

    def cancel_draft(self):
        if self.draft is not None:
            self.draft.cancel()
            self.draft = None

    def invalidate(self):
        self.cancel_draft()
        self.snapshot = self.observation = None
        self.commit_heard()
        self.prepared = None
        self.turn += 1
        self.pending.clear()
        self.credit.set()
        for job in list(self.tasks):
            if not job.cancelling():
                job.cancel()
        self.times = {}
        self.origin = None

    async def stop(self, ack=None, preserve=False):
        self.invalidate()
        if not preserve:
            self.vad = Endpoint(early=self.early, short_reads=self.short_reads)
            self.confirmed = False
        self.state.counts[self.account]["interruptions"] += 1
        await self.emit("barge_in", ack=ack if type(ack) is int else None)

    async def close(self):
        self.closed = True
        self.invalidate()
        self.cache.clear()
        self.history.clear()
        self.vad = Endpoint()
        if self.tasks or self.private_tasks:
            await asyncio.gather(
                *self.tasks, *self.private_tasks, return_exceptions=True
            )

    async def receive(self, msg):
        kind = msg.get("type")
        # Older clients omit the epoch. An explicit one must advance on this
        # socket and is acknowledged only after the next valid, unmuted PCM.
        if kind in ("mute", "interrupt") and "captureEpoch" in msg:
            epoch = msg["captureEpoch"]
            if type(epoch) is not int or not self.capture_epoch < epoch < 2**53:
                raise ValueError("captureEpoch")
            self.capture_epoch = epoch
            self.confirmed = False
        if kind == "mute" and type(msg.get("on")) is bool:
            self.muted = msg["on"]
            if self.muted:
                await self.stop(msg.get("ack"))
        elif kind == "interrupt":
            await self.stop(msg.get("ack"))
        elif kind in ("played", "rendered") and type(msg.get("id")) is int:
            idx = msg["id"]
            if idx not in self.pending:
                return
            if kind == "rendered":
                if self.delivery:
                    self.delivery.begin(idx)
                if "renderAckMs" not in self.times:
                    self.stamp("renderAckMs")
                    if self.book and self.observation:
                        self.book.rendered(
                            self.observation, self.times.get("renderAckMs")
                        )
                    await self.emit("metrics", **self.times)
            elif idx == next(iter(self.pending)):
                if self.delivery:
                    self.delivery.finish(idx)
                del self.pending[idx]
                self.credit.set()
        elif kind == "configure" and not self.direct:
            new_opts = settings(msg, self.opts)
            if self.mode == "call" and not world.can_call(
                new_opts["lang"], self.state, self.host
            ):
                raise ValueError("Langue indisponible pour les missions")
            self.opts = new_opts
            if self.mode != "preview":
                self.state.save(self.account, self.bot, self.opts)
            await self.emit("configured", **self.opts)
        elif kind == "preview" and self.mode == "preview" and not self.muted:
            text = msg.get("text")
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= 360:
                raise ValueError("text")
            if self.busy() or self.pending:
                await self.stop()
            else:
                self.invalidate()
            self.origin = time.monotonic()
            self.spawn(self.run(self.turn, None, text.strip()))
        else:
            raise ValueError("event")

    async def audio(self, pcm):
        if self.muted or self.mode == "preview":
            return
        if not pcm or len(pcm) % 2 or len(pcm) > 6400:
            raise ValueError("pcm")
        if not self.confirmed:
            self.confirmed = True
            await self.emit("capture_ready", captureEpoch=self.capture_epoch)
            await self.emit("listening", captureEpoch=self.capture_epoch)
        for what, data in self.vad.feed(pcm):
            if what == "start":
                if self.pending or self.busy():
                    await self.stop(preserve=True)
                else:
                    self.invalidate()
                self.capture_opts = dict(self.opts)
                if self.book:
                    self.snapshot = self.book.snapshot()
                self.vad.accelerate = (
                    self.accelerate
                    and self.snapshot is None
                    and self.capture_opts["lang"] == "fr"
                )
                await self.emit("vad", speaking=True, sampleMs=self.vad.count * 20)
            elif what == "partial":
                if (
                    not self.busy()
                    and not self.direct
                    and self.state.partials
                    and self.state.permit(self.account, "preview")
                ):
                    self.spawn(
                        self.preview(
                            self.turn, data, self.capture_opts["lang"], self.vad.voiced
                        )
                    )
            elif what == "prepare":
                if self.state.permit(self.account, "estimate"):
                    self.prepared = self.spawn(
                        self.prepare(self.turn, data, self.capture_opts["lang"])
                    )
            elif what == "resume":
                self.cancel_draft()
                if self.prepared is not None:
                    self.prepared.cancel()
                    self.prepared = None
            else:
                job = self.prepared if data else None
                self.prepared = None
                for t in list(self.tasks):
                    if t is not job and not t.cancelling():
                        t.cancel()
                self.origin = time.monotonic()
                self.times["pauseMs"] = self.vad.last_pause
                await self.emit(
                    "vad",
                    speaking=False,
                    sampleMs=self.vad.count * 20,
                    pauseMs=self.vad.last_pause,
                )
                if data:
                    self.spawn(self.run(self.turn, data, None, job))
                else:
                    self.cancel_draft()
                    await self.emit("notice", key="call.noSpeech")

    def read_only(self, text, lang):
        if (
            self.vad.accelerate
            and self.mode == "call"
            and self.host is None
            and self.snapshot is None
            and lang == "fr"
            and getattr(self.providers, "local_tools", False) is True
        ):
            if getattr(self.providers, "conversation", False) is True and tracking_question(text):
                # No host is connected here. Never invent delivery progress or
                # ask for an order number we would be unable to check.
                return ("clarification", "Je n’ai pas accès au suivi dans cet appel.")
            if self.unclear_topic and local_answers.asks_about_last_place(text):
                return ("clarification", "De quel pays parles-tu ?")
            if getattr(self.providers, "conversation", False) is True:
                if self.unclear_topic and needs_subject(text):
                    return ("clarification", "De quel sujet parles-tu ?")
                history = [] if self.unclear_topic else self.history
                return local_answers.resolve(*local_answers.place_turn(text, history))
            return local_answers.resolve(text, self.history)
        return None

    def private_audio(self, text, language):
        # Experimental: strict dual CUDA for STT/LLM, independent CPU TTS.
        # Never route speculative audio to a paired PC, tool, host or cache.
        if (
            os.getenv("VOICE_V25_AUDIO_AHEAD") != "1"
            or os.getenv("VOICE_DEVICE") != "cuda-llm"
            or os.getenv("VOICE_WHISPER_DEVICE") != "cuda"
            or self.pc is not None or self.host is not None
            or self.snapshot is not None or self.mode != "call"
            or language != "fr" or self._glossary(language)
        ):
            return None
        opts = dict(self.capture_opts)
        voice = opts["voice"]
        info = catalog().get(voice, {})
        if info.get("lang") != language or info.get("provider") not in ("kitten", "kokoro"):
            return None

        def clauses(tokens):
            return sentences(tokens, live=True, question=text,
                             quick_end=getattr(self.providers, "conversation", False) is True)

        def prepare(part):
            if input_echo(text, part):
                return None
            style = call_style(text, part, opts["style"], voice)
            key = (voice, style, opts["speed"], part, None)
            if key in self.cache:
                return None
            return key, synthesize(part, voice, opts["speed"], style)

        return AudioAhead(clauses, prepare)

    def offer_draft(self, epoch, result, *, followup=False):
        """Overlap local work. No private audio can move the VAD boundary."""
        text, language = result
        ordinary = getattr(result, "local_draft", False) and not followup
        extra = (
            self.pc is None
            and getattr(self.providers, "extra_drafts", False) is True
            and isinstance(result, Transcript)
            and (result.refined or followup)
        )
        if (
            not (ordinary or extra)
            or getattr(result, "uncertain", False)
            or not may_overlap(text, language)
            or not self.state.permit(self.account, "draft")
        ):
            return
        if ordinary:
            self.vad.read_ready = True
        self.cancel_draft()
        ahead = self.private_audio(text, language)
        self.draft = Draft(
            epoch,
            text,
            language,
            self.providers.answer(
                text,
                language,
                self.dialogue_history(),
                style=persona(self.capture_opts),
                draft=True,
                **({"pc": self.pc} if self.pc else {}),
            ),
            audio=ahead,
        )
        if ahead is not None:
            self.private_tasks.add(ahead.task)
            ahead.task.add_done_callback(self.private_tasks.discard)
        if (
            self.pc is None and getattr(self.vad, "fast_turns", False)
            and self.vad.attempts == 1 and not self.vad.extra
            and (ordinary or followup)
            and clear_question(text, self.dialogue_history(), short=self.vad.voiced < 55)
        ):
            self.vad.question_ready = True
        self.private_tasks.add(self.draft.task)
        self.draft.task.add_done_callback(self.private_tasks.discard)

    async def prepare(self, epoch, data, lang):
        # Only the bundled, tool-free decoder may privately precompute text.
        # No client output, persistence, approval or host call here. A private
        # audio observer is permitted only by the explicit CUDA experiment.
        # A continuation invalidates its result even if the decoder ignores cancel.
        start = time.monotonic()
        try:
            hints = self._glossary(lang)
            short = bool(getattr(self.vad, "accelerate", False) and self.history and self.vad.voiced < 55)
            reference = (
                short and len(self.history) >= 2 and lang == "fr"
                and not self.unclear_topic and self.pc is None
                and getattr(self.providers, "conversation", False) is True
                and local_answers.public_topic(self.history[-2]["content"])
            )
            if (
                getattr(self.vad, "accelerate", False)
                and not hints and (not short or reference)
                and 51200 <= len(data) <= 153600
            ):
                options = {"reference": True} if reference else {}
                result = await self.recognize(data, lang, conversational=True, **options)
                if reference and getattr(result, "local_draft", False) and (
                    result[1] != "fr"
                    or not local_answers.verified_place_reference(result[0], self.history)
                ):
                    # The quick read cannot introduce a new subject, an amount,
                    # a control or an action. Always replay the whole recording.
                    if epoch != self.turn:
                        return None
                    initial = result
                    result = await self.recognize(data, lang)
                    if isinstance(result, Transcript):
                        for key, delay in initial.timings.items():
                            result.timings[key] = round(result.timings.get(key, 0) + delay, 1)
                text, language = result
                if epoch != self.turn or not text:
                    return None
                if self.vad.speaking and asyncio.current_task() is self.prepared:
                    self.vad.extra = 18 if unfinished(text, language) else 0
                    if getattr(result, "uncertain", False):
                        return result, start, time.monotonic()
                    if self.read_only(text, language):
                        if not reference:
                            self.vad.read_ready = True
                    else:
                        # Keep the more conservative silence boundary even
                        # when the compact transcription matched a place.
                        self.offer_draft(epoch, result, followup=reference)
                return result, start, time.monotonic()
            if (
                self.short_reads
                and lang == "fr"
                and not hints
                and 51200 <= len(data) <= 81920
            ):
                candidate = await self.providers.transcribe(data, lang, short_read=True)
                if self.turn != epoch:
                    return None
                eligible = (
                    short_fact(*candidate)
                    if self.quick_facts
                    else consultation(*candidate)
                )
                if candidate[1] == "fr" and eligible:
                    if asyncio.current_task() is self.prepared and self.vad.speaking:
                        self.vad.extra = 0
                        self.vad.read_ready = True
                    return candidate, start, time.monotonic()
            # A brief follow-up needs the normal encoder window. Reducing
            # context here can turn an elliptical subject into a different word.
            result = await self.recognize(data, lang, **hints)
            text, language = result
        except Exception:
            return None
        if not text or self.turn != epoch:
            return None
        if asyncio.current_task() is self.prepared and self.vad.speaking:
            self.vad.extra = 18 if unfinished(text, language) else 0
            # A brief follow-up retains the normal Whisper encoder window.
            if (
                self.vad.accelerate
                and self.history
                and self.vad.voiced < 55
                and not hints
                and 51200 <= len(data) <= 153600
                and not self.read_only(text, language)
            ):
                self.offer_draft(epoch, result, followup=True)
        return result, start, time.monotonic()

    async def recognize(self, data, lang, **hints):
        # Only bounded turns with an explicit language and two separate permissions.
        # Keep partials, dictation and vocabulary/mission-specific decodes on the VPS.
        if (
            getattr(self, "pc", None) is None
            or not self.pc.audio
            or self.mode != "call"
            or lang not in pc_wire.LANGUAGES
            or not 5760 <= len(data) <= pc_wire.MAX_INPUT
            or hints.get("glossary")
            or hints.get("short_read")
        ):
            return await self.providers.transcribe(data, lang, **hints)

        async def cpu():
            yield await self.providers.transcribe(data, lang, **hints)

        trace = {}
        job = {"type": "stt", "lang": lang, "pcm": pc_wire.encode(data)}
        async with contextlib.aclosing(self.pc.dispatch(job, cpu, trace)) as stream:
            result = await anext(stream)
            if isinstance(result, str):
                # The agent is never trusted to select a tool, prompt, or glossary.
                local = (
                    {"draft": "qwen-local-v1"} if hints.get("conversational") else {}
                )
                result = Transcript(result, lang, local)
            if isinstance(result, Transcript):
                result.pc_route = trace["pcSTT"]
            return result

    async def preview(self, epoch, data, lang, voiced):
        try:
            text, detected = await self.providers.transcribe(
                data, lang, True, **self._glossary(lang)
            )
            if epoch == self.turn and self.vad.speaking and text:
                if self.early and unfinished(text, detected):
                    # Only use a recent trailing fragment, never the beginning of a long utterance.
                    self.vad.hint_voiced = voiced + 4
                await self.emit("partial", text=text)
        except Exception:
            return

    async def wait_credit(self, empty=False):
        while len(self.pending) >= (1 if empty else 8):
            self.credit.clear()
            await asyncio.wait_for(self.credit.wait(), timeout=6)

    async def block(self, epoch, w, voice, text):
        if epoch != self.turn:
            raise asyncio.CancelledError
        raw, rate = pcm_info(w)
        await self.wait_credit()
        if epoch != self.turn:
            raise asyncio.CancelledError
        self.seq += 1
        self.pending[self.seq] = True
        self.stamp("firstAudioMs")
        if "firstReplyMs" in self.times and "replyToAudioMs" not in self.times:
            self.times["replyToAudioMs"] = round(
                self.times["firstAudioMs"] - self.times["firstReplyMs"], 1
            )
        await self.emit(
            "audio",
            binary=bytes(w),
            id=self.seq,
            mime="audio/wav",
            text=text,
            ms=round(len(raw) * 500 / rate, 2),
            voice=voice,
            phonemes=getattr(w, "phonemes", []),
        )

    async def speak(self, epoch, text, lang, opts):
        all_voices = catalog()
        pref = opts["voice"]
        candidates = [k for k, v in all_voices.items() if v["lang"] == lang]
        candidates.sort(
            key=lambda k: (
                k != pref,
                all_voices[k]["provider"] not in ("kokoro", "kitten", "supertonic"),
                all_voices[k]["gender"] != all_voices.get(pref, {}).get("gender"),
            )
        )
        if not candidates:
            raise RuntimeError("no matching voice")
        sent = False
        attempts = {}
        for voice in candidates:
            provider = all_voices[voice]["provider"]
            if attempts.get(provider, 0) >= 2:
                continue
            attempts[provider] = attempts.get(provider, 0) + 1
            if voice != pref:
                await self.emit(
                    "notice",
                    key="call.fallback",
                    provider=all_voices[voice]["provider"],
                    voice=voice,
                )
            hints = self._glossary(lang) if opts["lang"] == lang else {}
            style = opts["style"]
            if voice != pref and "base_style" in opts and not emotion_enabled(voice):
                style = opts["base_style"]
            key = (voice, style, opts["speed"], text, hints.get("glossary"))
            chunks = []
            size = 0

            async def send(w):
                nonlocal sent
                await self.block(epoch, w, voice, "" if sent else text)
                sent = True

            # Never keep client-produced audio in server caches.
            remote = self.pc and self.pc.audio and voice in pc_wire.VOICES and not hints
            if remote:
                hints.update(pc=self.pc, trace=self.times)
            reuse = not remote and self.book and self.mode == "call" and self.snapshot
            cached = None if remote else self.cache.get(key)
            if reuse and cached is None:
                cached = self.book.fixed_audio(
                    self.snapshot, lang, key, oid=self.observation
                )
            draft = getattr(self, "draft", None)
            ahead = getattr(draft, "audio", None)
            private = None
            if ahead is not None and draft.identity[0] == epoch:
                if cached or remote or not draft.accepted or draft.identity[2] != lang:
                    ahead.cancel()
                else:
                    private = ahead.take(key)
            if cached:
                for w in cached:
                    await send(w)
                return
            try:
                async with contextlib.aclosing(
                    prefer_ahead(private, lambda: synthesize(
                        text, voice, opts["speed"], style, **hints
                    ), on_use=lambda: self.times.update(audioAheadUsed=1))
                ) as stream:
                    async for w in stream:
                        await send(w)
                        size += len(w)
                        if size <= 180000:
                            chunks.append(w)
                if not sent:
                    raise RuntimeError("empty")
                if size <= 180000 and not remote:
                    if reuse and epoch == self.turn:
                        self.book.fixed_audio(self.snapshot, lang, key, save=chunks)
                    self.cache[key] = chunks
                    if len(self.cache) > 4:
                        self.cache.popitem(last=False)
                return
            except Exception:
                if sent or epoch != self.turn:
                    raise
        raise RuntimeError("all local voices failed")

    async def run(self, epoch, pcm, preview, job=None):
        stage = "call.sttFailed"
        receipt = None
        opts = self.capture_opts if pcm else self.opts
        try:
            async with asyncio.timeout(90):
                if not self.state.permit(self.account, "turn"):
                    if job is not None:
                        job.cancel()
                    await self.emit("notice", key="call.rateLimited")
                    return
                if pcm and self.direct:
                    stage = "call.directFailed"
                    if len(pcm) > 384000:
                        await self.emit("notice", key="call.directLong")
                        return
                    sent = False
                    async with contextlib.aclosing(
                        self.providers.audio_answer(pcm)
                    ) as gen:
                        async for block in gen:
                            await self.block(epoch, block, "lfm-en", "")
                            sent = True
                    if not sent:
                        raise RuntimeError("empty direct response")
                elif pcm:
                    ready = await job if job is not None else None
                    if epoch != self.turn:
                        return
                    if ready:
                        result, start, finish = ready
                        self.times["sttOverlapMs"] = round(
                            1000 * max(0, min(self.origin, finish) - start), 1
                        )
                        self.times["sttWorkMs"] = round(1000 * (finish - start), 1)
                    else:
                        result = await self.recognize(
                            pcm, opts["lang"], **self._glossary(opts["lang"])
                        )
                    text, lang = result
                    if epoch != self.turn:
                        return
                    self.stamp("sttMs")
                    self.times.update(getattr(result, "timings", {}))
                    if getattr(result, "pc_route", None):
                        self.times["pcSTT"] = result.pc_route
                    if not text:
                        await self.emit("notice", key="call.noSpeech")
                        return
                    if self.mode == "call" and not world.can_call(
                        lang, self.state, self.host
                    ):
                        await self.emit("notice", key="call.languageUnavailable")
                        return
                    metadata = {}
                    if self.book and self.snapshot:
                        if (
                            self.host is not None
                            and self.host.allows(self.account, self.bot) is not True
                        ):
                            raise PermissionError()
                        text, self.observation = self.book.observe(
                            self.snapshot,
                            text,
                            lang,
                            self.mode,
                            self.times.get("sttMs")
                            if self.mode == "dictation"
                            else None,
                            glossary_used=bool(self._glossary(opts["lang"]))
                            and opts["lang"] == lang
                            and getattr(result, "glossary_applied", True),
                        )
                        if self.observation:
                            metadata["learningId"] = self.observation
                    if self.mode == "dictation":
                        await self.emit("draft", text=text, lang=lang, **metadata)
                        await self.emit("metrics", **self.times)
                        return
                    await self.emit("final", text=text, lang=lang, **metadata)
                    stage = "call.llmFailed"
                    parts = []
                    intent = controls.match(text, lang)
                    if intent:
                        await self.emit("control", name=intent)
                        if intent == "stop":
                            await self.emit("metrics", **self.times)
                            await self.emit("silence")
                            await self.emit("listening")
                            return
                    else:
                        self.delivery = Delivery(text)

                    local = source = None
                    if self.vad.accelerate and not intent and lang == "fr":
                        if getattr(result, "uncertain", False):
                            local = (
                                "clarification",
                                "Peux-tu répéter un peu plus lentement ?",
                            )
                        else:
                            local = self.read_only(text, lang)
                        source = local[0] if local else "llm"
                        if source == "clarification":
                            self.unclear_topic = True
                            self.delivery = None

                    async def tokens():
                        nonlocal receipt
                        if intent:
                            self.stamp("controlMs")
                            yield controls.resolve(intent, lang, self.history)
                            return
                        if self.host is not None:
                            if self.host.allows(self.account, self.bot) is not True:
                                raise PermissionError()
                            request = FinalTurn(
                                self.account, self.bot, self.call_id, epoch, lang, text
                            )
                            desk = getattr(self.state, "workspace", None)
                            member = (
                                desk.members[self.account]
                                if self.host is desk
                                else None
                            )
                            async with asyncio.timeout(8) as deadline:
                                answer = await self.host.read(request)
                            if epoch != self.turn or self.closed:
                                raise asyncio.CancelledError
                            if deadline.expired():
                                raise TimeoutError
                            if self.host.allows(self.account, self.bot) is not True:
                                raise PermissionError()
                            if (
                                not isinstance(answer, str)
                                or not answer.strip()
                                or len(answer) > 500
                            ):
                                raise ValueError("invalid host response")
                            receipt = (request, answer, member)
                            self.stamp("hostMs")
                            yield answer.strip()
                            return

                        if local:
                            self.cancel_draft()
                            self.stamp("localAnswerMs")
                            yield local[1]
                            return

                        def ordinary():
                            kwargs = (
                                {"style": persona(opts)}
                                if getattr(self.providers, "supports_style", False)
                                else {}
                            )
                            if self.pc:
                                kwargs["pc"] = self.pc
                            return self.providers.answer(
                                text, lang, self.dialogue_history(), **kwargs
                            )

                        draft = self.draft
                        if draft and draft.identity == (epoch, text, lang):
                            stream = draft.read(ordinary)
                        else:
                            self.cancel_draft()
                            stream = ordinary()
                        async with contextlib.aclosing(stream) as gen:
                            async for token in gen:
                                if epoch != self.turn:
                                    raise asyncio.CancelledError
                                if (
                                    "firstTokenMs" not in self.times
                                    and token.strip()
                                    and not re.fullmatch(r"</?think>", token.strip())
                                ):
                                    if (
                                        draft is self.draft
                                        and draft is not None
                                        and draft.first is not None
                                    ):
                                        self.times["overlapMs"] = round(
                                            1000 * max(0, self.origin - draft.started),
                                            1,
                                        )
                                    if self.pc:
                                        self.times["pcRoute"] = self.pc.reason
                                        if self.pc.reason == "answer":
                                            self.times["pcModel"] = self.pc.model
                                    if isinstance(token, LocalPiece):
                                        self.times.update(token.provenance)
                                    self.stamp("firstTokenMs")
                                    if getattr(self.providers, "live_timings", False):
                                        await self.emit("metrics", **self.times)
                                yield token

                    async with contextlib.aclosing(tokens()) as gen:
                        if self.host is not None and not intent:
                            stage = "call.hostFailed"
                        async for part in sentences(
                            gen,
                            live=self.vad.accelerate
                            and lang == "fr"
                            and not intent
                            and not local,
                            question=text,
                            quick_end=(
                                self.vad.accelerate and source == "llm" and self.pc is None
                                and getattr(self.providers, "conversation", False) is True
                            ),
                        ):
                            if epoch != self.turn:
                                return
                            self.stamp("firstReplyMs")
                            if (
                                (self.quick_facts or self.vad.accelerate)
                                and not parts
                                and not local
                                and lang == "fr"
                                and not intent
                            ):
                                question = text
                                if (
                                    self.vad.accelerate
                                    and self.pc is None
                                    and getattr(self.providers, "extra_drafts", False) is True
                                ):
                                    question = follow_up(text, self.dialogue_history()) or text
                                part = lead_with_result(question, part)
                            if (
                                source == "llm" and self.pc is None and lang == "fr"
                                and getattr(self.providers, "conversation", False) is True
                                and persona(opts) == "neutral"
                            ):
                                part = spoken_clause(text, part)
                            if source == "llm" and not parts and input_echo(text, part):
                                part = "Peux-tu préciser ta demande ?"
                                source = "clarification"
                                self.unclear_topic = True
                                self.delivery = None
                            parts.append(part)
                            # Adapt only this clause. Keep preferences and the
                            # language model untouched on this and future turns.
                            spoken = opts
                            if lang == "fr" and not intent:
                                style = call_style(
                                    text, part, opts["style"], opts["voice"]
                                )
                                if style != opts["style"]:
                                    spoken = {
                                        **opts, "style": style, "base_style": opts["style"]
                                    }
                            await self.emit(
                                "reply",
                                text=part,
                                lang=lang,
                                style=spoken["style"],
                                **({"source": source} if source else {}),
                            )
                            stage = "call.ttsFailed"
                            await self.speak(epoch, part, lang, spoken)
                            if epoch != self.turn:
                                return
                            if self.delivery:
                                self.delivery.seal(part, self.seq)
                            if source == "clarification" and not local:
                                break
                            stage = (
                                "call.hostFailed"
                                if self.host is not None
                                else "call.llmFailed"
                            )
                    if not parts:
                        raise ValueError("empty")
                else:
                    stage = "call.ttsFailed"
                    await self.speak(
                        epoch, preview, catalog()[opts["voice"]]["lang"], opts
                    )
                if epoch != self.turn:
                    return
                await self.emit("metrics", **self.times)
                await self.wait_credit(empty=True)
                complete = (
                    self.delivery is not None
                    and not self.delivery.gap
                    and self.delivery.through == self.seq
                )
                if pcm:
                    self.commit_heard()
                # This records only a rendered, fully drained suggestion. It grants
                # no permission to execute a task, spend or contact a third party.
                if (
                    receipt
                    and complete
                    and "renderAckMs" in self.times
                    and epoch == self.turn
                    and not self.closed
                    and self.host.allows(self.account, self.bot)
                    and self.host is getattr(self.state, "workspace", None)
                ):
                    request, answer, member = receipt
                    if member == self.host.members[self.account]:
                        self.host.acknowledge(request, answer)
                self.state.counts[self.account]["drained"] += 1
                await self.emit(
                    "drained",
                    renderConfirmed="renderAckMs" in self.times,
                    **({"complete": complete} if pcm and not self.direct else {}),
                )
        except Exception as exc:
            if epoch == self.turn and not self.closed:
                self.commit_heard()
                self.state.counts[self.account]["failures"] += 1
                with contextlib.suppress(Exception):
                    await self.emit(
                        "notice",
                        key="call.timeout" if isinstance(exc, TimeoutError) else stage,
                    )
                    if self.pending:
                        self.pending.clear()
                        await self.emit("barge_in")
        finally:
            if epoch == self.turn:
                self.cancel_draft()
