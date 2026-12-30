"""Adapters for the local speech bench. Ollobu itself keeps its own agent loop."""

import asyncio
import contextlib
import io
import json
import os
import re
from datetime import datetime

import aiohttp

from . import local_answers, world
from .audio import pcm_info, wav
from .dialogue import (
    CALL_FR, DIRECT_FR, EXPLAIN_FR, VOICE_BRIEF, brief_request, direct_request,
    instruction, model_turn,
)
from .glossary import HEADER, prompt
from .local import local_url
from .qwen_profiles import CALL_PROFILES, PROFILES, selected


def language_of(text, hint):
    if hint != "auto":
        return hint
    if re.search("[\u3400-\u9fff]", text):
        return "zh"
    if re.search(
        r"(?i)[àâçéèêëîïôùûœ]|\b(bonjour|vous|nous|tu|je|quelle|merci|comment|salut|mon|les|le|du|un|une|pour|est|ma|qui)\b",
        text,
    ):
        return "fr"
    return "en"


def tidy(text, lang):
    text = " ".join(text.split())[:1500]
    if not text or re.fullmatch(r"\[.*?\]|\(.*?\)|\*.*?\*|[\W_]+", text):
        return ""
    if text[-1].isalnum():
        text += "。" if lang == "zh" else "."
    return text


def simple_reply(text, lang):
    # Offline diagnostic fallback. No actions, approvals, or claim of intelligence.
    s = text.lower()
    if any(w in s for w in ("time", "heure", "几点")):
        clock = datetime.now().astimezone().strftime("%H:%M %Z")
        return {
            "fr": f"Sur ce serveur, il est {clock}.",
            "en": f"The server time is {clock}.",
            "zh": f"服务器时间是{clock}。",
        }[lang]
    if any(w in s for w in ("merci", "thank", "谢谢")):
        return {"fr": "Avec plaisir !", "en": "You're welcome!", "zh": "不客气！"}[lang]
    if any(w in s for w in ("bonjour", "hello", "你好", "salut")):
        return {
            "fr": "Bonjour ! Comment se passe ta journée ?",
            "en": "Hello! How is your day going?",
            "zh": "你好！你今天过得怎么样？",
        }[lang]
    return {
        "fr": "Mode de test. J’ai entendu ",
        "en": "Test mode. I heard ",
        "zh": "测试模式。我听到",
    }[lang] + text[:220]


class LocalPiece(str):
    """The selected stream owns its provenance, including when drafts race."""

    @classmethod
    def provenance(cls, headers, expected):
        key = headers.get("X-Ollobu-Profile")
        backend = headers.get("X-Ollobu-Backend")
        fallback = headers.get("X-Ollobu-Fallback")
        if key != expected or key not in PROFILES or backend not in ("cpu", "cuda"):
            return None
        info = {"llmProfile": key, "llmBackend": backend}
        if fallback is not None:
            if backend != "cpu" or fallback not in (
                "cuda_load", "cuda_unverified", "cuda_unavailable"
            ):
                return None
            info["llmFallback"] = fallback
        return info

    def __new__(cls, text, provenance):
        piece = super().__new__(cls, text)
        piece.provenance = provenance
        return piece


class Transcript(tuple):
    """Still unpackable as text, language. Times belong to this request only."""

    def __new__(cls, text, lang, reply, *, glossary=None):
        obj = super().__new__(cls, (text, lang))
        # A legacy local worker can ignore the optional header. Its ordinary
        # transcript remains usable but must not be evidence for the trial.
        obj.glossary_applied = (
            glossary is not None and reply.get("glossary") == glossary
        )
        obj.uncertain = reply.get("uncertain") is True
        obj.local_draft = reply.get("draft") == "qwen-local-v1"
        obj.refined = reply.get("uncertain") is False
        obj.timings = {}
        for source, field in (("queueMs", "sttQueueMs"), ("computeMs", "sttComputeMs")):
            value = reply.get(source)
            if type(value) in (float, int) and 0 <= value <= 90000:
                obj.timings[field] = value
        return obj


class Providers:
    supports_glossary = True
    supports_style = True
    live_timings = True

    def __init__(self):
        direct = os.getenv("VOICE_DIRECT_URL")
        self.direct_url = local_url(direct) if direct else None
        self.stt_url = (
            local_url(os.environ["VOICE_STT_URL"])
            if os.getenv("VOICE_STT_URL")
            else None
        )
        self.llm_url = (
            local_url(os.environ["VOICE_LLM_URL"])
            if os.getenv("VOICE_LLM_URL")
            else None
        )
        self.stt = "whisper.cpp" if self.stt_url else "off"
        self.llm = "local" if self.llm_url else "rules"
        self.model = os.getenv("VOICE_MODEL", selected())
        self.low_latency = (
            os.getenv("VOICE_LOW_LATENCY") == "1"
            and self.model == selected()
            and self.stt_url is not None
            and self.stt_url == self.llm_url
            and self.stt_url.split("://", 1)[1].rsplit(":", 1)[0]
            in ("127.0.0.1", "localhost", "[::1]", "models")
        )
        self.local_tools = (
            self.low_latency and os.getenv("VOICE_LOCAL_TOOLS", "1") == "1"
        )
        self.extra_drafts = self.low_latency and os.getenv("VOICE_V17_DRAFT") == "1"
        self.brief = (
            self.low_latency and self.model == "qwen3:1.7b"
            and os.getenv("VOICE_V19_DIALOGUE") == "1"
        )
        self.direct_fr = (
            self.low_latency and self.model == "qwen3:1.7b"
            and os.getenv("VOICE_V20_DIRECT") == "1"
        )
        self.conversation = (
            self.low_latency and self.model in CALL_PROFILES
            and os.getenv("VOICE_V21_CALL") == "1"
        )
        self.parallel = asyncio.Semaphore(3)

    async def audio_answer(self, pcm):
        if not self.direct_url or len(pcm) > 384000:
            raise ValueError("invalid direct input")
        async with aiohttp.ClientSession(auto_decompress=False) as client:
            async with client.post(
                self.direct_url + "/internal/direct",
                data=wav(pcm),
                headers={"Content-Type": "audio/wav"},
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=39),
            ) as response:
                if response.status != 200 or response.content_type != "audio/wav":
                    raise RuntimeError("audio model unavailable")
                buf = bytearray()
                async for block in response.content.iter_chunked(16384):
                    buf.extend(block)
                    if len(buf) > 2000000:
                        raise ValueError("oversized answer")
        samples, rate = pcm_info(buf, 24000)
        for pos in range(0, len(samples), 9600):
            yield wav(samples[pos : pos + 9600], rate)

    supports_short_read = True

    async def transcribe(
        self,
        pcm,
        lang,
        preview=False,
        *,
        glossary=None,
        short_read=False,
        conversational=False,
        refine=False,
        reference=False,
    ):
        if not self.stt_url:
            raise RuntimeError("STT unavailable")
        headers = {"X-Ollobu-Partial": "1"} if preview else {}
        if conversational and self.low_latency and not preview and not glossary:
            headers["X-Ollobu-Conversation"] = "1"
            if not reference and lang == "fr" and os.getenv("VOICE_V22_ASR_SMALL_FIRST") == "1":
                # A reference always requires a regular read on rejection.
                # Other callers already request a refined transcript on retry.
                headers["X-Ollobu-Accept-Refined"] = "1"
        elif (
            refine
            and self.low_latency
            and lang == "fr"
            and not preview
            and not glossary
            and not short_read
        ):
            headers["X-Ollobu-Refine"] = "1"
        if short_read and not preview:
            headers["X-Ollobu-Short-Read"] = "1"
        if prompt(glossary, lang):
            headers[HEADER] = glossary
        form = aiohttp.FormData()
        form.add_field(
            "file", io.BytesIO(wav(pcm)), filename="audio.wav", content_type="audio/wav"
        )
        for k, v in dict(
            language=lang, response_format="json", no_context="true", temperature="0.0"
        ).items():
            form.add_field(k, v)
        async with self.parallel, aiohttp.ClientSession() as client:
            async with client.post(
                self.stt_url + "/inference",
                data=form,
                headers=headers,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=6 if preview else 25),
            ) as r:
                if r.status != 200:
                    raise RuntimeError("STT unavailable")
                buf = bytearray()
                async for b in r.content.iter_chunked(4096):
                    buf.extend(b)
                    if len(buf) > 65536:
                        raise ValueError("STT size")
        result = json.loads(buf)
        if "X-Ollobu-Conversation" in headers and result.get("refine") is True:
            # One retry on the regular model. Do not retain the rejected text.
            candidate = await self.transcribe(pcm, lang, refine=not reference)
            for k, ms in Transcript("", lang, result).timings.items():
                candidate.timings[k] = round(candidate.timings.get(k, 0) + ms, 1)
            return candidate
        raw = result["text"]
        guess = result.get("language")
        lang = (
            guess
            if lang == "auto" and isinstance(guess, str) and world.supports(guess)
            else language_of(raw, lang)
        )
        return Transcript(
            raw.strip()[:1500] if preview else tidy(raw, lang),
            lang,
            result,
            glossary=glossary,
        )

    async def answer(
        self, text, lang, history, *, style="neutral", draft=False, pc=None
    ):
        if draft and not self.low_latency:
            raise RuntimeError("Anticipation locale désactivée")
        if not self.llm_url:
            if lang not in world.BASE_LANGS:
                raise RuntimeError("Modèle de dialogue requis pour cette langue")
            yield simple_reply(text, lang)
            return
        original_text = text
        standalone = not history
        live = self.low_latency and lang == "fr"
        if live:
            if self.conversation and pc is None and style == "neutral":
                text, history = local_answers.place_turn(text, history)
                translation = local_answers.translation_followup(text, history)
                if translation:
                    text, history = translation, []
                elif text != original_text and local_answers.public_topic(text):
                    # The correction names a public place and one explicit topic.
                    history = []
            text, history = model_turn(text, history)
            # Keep explanatory questions on the fuller instruction.
            if re.match(
                r"^(qui|comment|pourquoi|explique|décris|détaille)\b", text, re.I
            ):
                live = False
        if lang in world.BASE_LANGS:
            system = instruction(lang, style, live=live)
        elif world.supports(lang):
            # The language and the tone come exclusively from enumerated profiles.
            tone = style if style in ("calm", "warm", "lively") else "neutral"
            # Keep the original instruction unless a target-language directive
            # has also been checked in a full SDK turn. A generic extra clause
            # caused the small model to invent words in the Spanish replay.
            language = world.LANGS[lang][1]
            direction = (
                "Gib eine konkrete Antwort auf Deutsch. Wiederhole die Frage nicht. Speak only in German, in"
                if lang == "de"
                else f"Answer only in {language}. Speak in"
            )
            system = (
                f"{direction} one short, {tone} sentence. "
                "No markdown. No tools. Never claim to perform an action. /no_think"
            )
        else:
            raise ValueError("Langue indisponible")
        if (
            self.low_latency
            and lang == "fr"
            and style == "neutral"
            and re.match(r"^(pourquoi|explique|décris)\b", text, re.IGNORECASE)
        ):
            system = EXPLAIN_FR
        if (
            self.brief and style == "neutral" and lang == "fr"
            and pc is None and not history and brief_request(text)
        ):
            system = VOICE_BRIEF
        if (
            self.direct_fr and lang == "fr" and style == "neutral"
            and pc is None and standalone and direct_request(original_text)
        ):
            system = DIRECT_FR
        if self.conversation and pc is None and lang == "fr" and style == "neutral":
            # "pays" also begins with the payment guard's "pay". Only the
            # closed contextual grammar may resolve this before direct_request.
            resolved = local_answers.contextual_request(text, history) if history else None
            if resolved:
                text, history = resolved, []
            if resolved or (
                not history and direct_request(text)
                and not re.match(r"^qui\b", text, re.I)
            ):
                # The conversational prompt is useful for creative requests.
                # Preserve the short explanatory instruction for factual ones.
                system = (
                    EXPLAIN_FR if local_answers.public_topic(text)
                    or re.match(r"^(?:pourquoi|explique)\b", text, re.I)
                    else CALL_FR
                )
        messages = [
            {
                "role": "system",
                "content": system,
            },
            *history[-6:],
            {"role": "user", "content": text},
        ]
        payload = dict(
            model=self.model,
            messages=messages,
            stream=True,
            max_tokens=96,
            temperature=0.45,
            chat_template_kwargs={"enable_thinking": False},
        )

        def cpu():
            return self._local_answer(payload, draft)

        if pc is None:
            source = cpu()
        elif getattr(pc, "clause", False):
            source = pc.route(
                messages,
                draft,
                cpu,
                live=self.low_latency and lang == "fr",
                question=original_text,
            )
        else:
            source = pc.route(messages, draft, cpu)
        async with contextlib.aclosing(source) as stream:
            async for token in stream:
                yield token

    async def _local_answer(self, payload, draft):
        async with aiohttp.ClientSession() as client:
            async with client.post(
                self.llm_url + ("/internal/draft" if draft else "/v1/chat/completions"),
                json=payload,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=40),
                max_line_size=16384,
            ) as r:
                if r.status != 200:
                    raise RuntimeError("LLM unavailable")
                route = (
                    LocalPiece.provenance(r.headers, self.model)
                    if self.low_latency else None
                )
                size = 0
                async for line in r.content:
                    size += len(line)
                    if size > 200000:
                        raise ValueError("stream too long")
                    if not line.startswith(b"data:"):
                        continue
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        return
                    part = json.loads(data)["choices"][0]["delta"].get("content")
                    if part:
                        if not isinstance(part, str):
                            raise ValueError("invalid stream")
                        yield LocalPiece(part, route) if route else part
                raise RuntimeError("incomplete stream")


def onset_cut(buf):
    # Split once at a spoken clause boundary, never on a quota of words.
    # Stay away from fragmented URLs, decimals, quotations and negations.
    if len(buf) < 18 or any(c in buf for c in '"«»/:()[]{}*'):
        return None
    for boundary in re.finditer(
        r" (?=(?:mais|puis|car|avant de|parce que|alors que|afin de|même si|pendant que|grâce à|plutôt que|ce qui|qui|avec|comme) )",
        buf,
        re.I,
    ):
        clause = buf[: boundary.start()]
        if (
            len(clause.split()) >= 4
            and clause[-1].isalpha()
            and not re.search(
                r"\b(ne|sans|pas|ni|aucun|aucune|non|est|un|une|le|la|des|du|de|à|pour|et|ou|en|sur|sont|être|ont|que|très|plus|moins|aussi)$",
                clause,
                re.I,
            )
            and not re.search(
                r"\b(?:ne|ni|sans|sauf|jamais|pas|seulement)\b", clause, re.I
            )
        ):
            return boundary.start()
    return None


def short_answer_end(question, buf):
    """Release a complete short French answer while Qwen finishes its stream.

    Restrict early punctuation to simple replies. In particular never split
    decimals, initials, quotes, addresses, lists or a likely abbreviation.
    A later transport failure still aborts delivery and cannot be remembered.
    """
    if not question or len(buf) > 100 or not buf.endswith("."):
        return False
    if not re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿŒœ'’ -]{4,99}\.", buf):
        return False
    if not re.match(
        r"^(?:quel(?:le)? est|comment (?:appelle|nomme)|que (?:signifie|veut dire)"
        r"|qui a |tradui[st] |cite |nomme |et (?:celui|celle) )", question, re.I,
    ) or re.search(
        r"\b(?:site|url|lien|adresse|internet|courriel|mail|domaine|fichier|"
        r"commande|prix|devis|montant|téléphone|numéro|version|code)\b|[0-9:@/]", question, re.I,
    ):
        return False
    word = buf[:-1].rpartition(" ")[-1]
    return (len(word) >= 4 and word.isalpha() and not word.isupper()
            and word.lower() not in {"prof", "doct", "excl", "env", "approx", "tél", "www"})


async def sentences(tokens, *, live=False, question=None, quick_end=False):
    # Don't count a repeated premise as the first audible explanation.
    # Match the entire premise and a causal linker across token boundaries.
    cause = None
    if live and question:
        match = re.fullmatch(
            r"pourquoi ([\w'’ -]{4,120}?)\s*[?.]?", question, re.IGNORECASE
        )
        if match:
            cause = re.compile(
                r"^\s*" + re.escape(match[1]) + r" (car |parce que |parce qu['’])",
                re.IGNORECASE,
            )
    buf = ""
    length = 0
    async for token in tokens:
        buf += token
        if "<think>" in buf:
            if "</think>" not in buf:
                continue
            buf = buf.split("</think>", 1)[1]
        buf = buf.replace("</think>", "")
        if cause and (echo := cause.match(buf)):
            linker = echo[1].capitalize()
            buf = linker + buf[echo.end() :]
            cause = None
        while True:
            m = re.search(
                r"[。！？]|(?<=...)[，；]|[.!?](?=\s)|\n|(?<=.{12})[,，；;](?=\s|[\u3400-\u9fff])",
                buf,
            )
            early = None
            if live and not length:
                if not m and quick_end and short_answer_end(question, buf):
                    early = len(buf)
                else:
                    # Transport may group multiple tokens in one packet. Apply
                    # the same guarded onset policy before the first punctuation.
                    early = onset_cut(buf[:m.end()] if m else buf)
            if not m and not early and len(buf) < 200:
                break
            if m:
                cut = min(m.end(), early) if early else m.end()
            else:
                cut = early or max(120, buf.rfind(" ", 120, 200))
            piece, buf = buf[:cut].strip(), buf[cut:].lstrip()
            cause = None
            if any(c.isalnum() for c in piece):
                length += len(piece)
                if length > 900:
                    raise ValueError("answer too long")
                yield piece
    if any(c.isalnum() for c in buf) and "<think>" not in buf:
        yield buf.strip()[: 900 - length]
