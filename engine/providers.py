"""Adapters for the local speech bench. Ollobu itself keeps its own agent loop."""

import asyncio
import io
import json
import os
import re
from datetime import datetime

import aiohttp

from .audio import pcm_info, wav
from .dialogue import instruction
from .glossary import HEADER, prompt
from .local import local_url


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


class Transcript(tuple):
    """Still unpackable as text, language. Times belong to this request only."""

    def __new__(cls, text, lang, reply, *, glossary=None):
        obj = super().__new__(cls, (text, lang))
        # A legacy local worker can ignore the optional header. Its ordinary
        # transcript remains usable but must not be evidence for the trial.
        obj.glossary_applied = (
            glossary is not None and reply.get("glossary") == glossary
        )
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
        self.model = os.getenv("VOICE_MODEL", "qwen3:0.6b")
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
        self, pcm, lang, preview=False, *, glossary=None, short_read=False
    ):
        if not self.stt_url:
            raise RuntimeError("STT unavailable")
        headers = {"X-Ollobu-Partial": "1"} if preview else {}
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
        raw = result["text"]
        guess = result.get("language")
        lang = (
            guess
            if lang == "auto" and guess in {"fr", "en", "zh"}
            else language_of(raw, lang)
        )
        return Transcript(
            raw.strip()[:1500] if preview else tidy(raw, lang),
            lang,
            result,
            glossary=glossary,
        )

    async def answer(self, text, lang, history, *, style="neutral"):
        if not self.llm_url:
            yield simple_reply(text, lang)
            return
        messages = [
            {"role": "system", "content": instruction(lang, style)},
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
        async with aiohttp.ClientSession() as client:
            async with client.post(
                self.llm_url + "/v1/chat/completions",
                json=payload,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=40),
                max_line_size=16384,
            ) as r:
                if r.status != 200:
                    raise RuntimeError("LLM unavailable")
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
                        yield part
                raise RuntimeError("incomplete stream")


async def sentences(tokens):
    buf = ""
    length = 0
    async for token in tokens:
        buf += token
        if "<think>" in buf:
            if "</think>" not in buf:
                continue
            buf = buf.split("</think>", 1)[1]
        buf = buf.replace("</think>", "")
        while True:
            m = re.search(
                r"[。！？]|(?<=...)[，；]|[.!?](?=\s)|\n|(?<=.{12})[,，；;](?=\s|[\u3400-\u9fff])",
                buf,
            )
            if not m and len(buf) < 200:
                break
            cut = m.end() if m else max(120, buf.rfind(" ", 120, 200))
            piece, buf = buf[:cut].strip(), buf[cut:].lstrip()
            if any(c.isalnum() for c in piece):
                length += len(piece)
                if length > 900:
                    raise ValueError("answer too long")
                yield piece
    if any(c.isalnum() for c in buf) and "<think>" not in buf:
        yield buf.strip()[: 900 - length]
