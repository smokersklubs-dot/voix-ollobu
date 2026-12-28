"""Optional local Qwen3 adapter. The lab has no tool calls or write access."""

import asyncio
import json
import os
from pathlib import Path

from aiohttp import web

from .device import layers
from .dialogue import EXPLAIN_FR, instruction, spoken_prefix

BASE = Path(os.getenv("MODEL_DIR", "models"))
THREADS = int(os.getenv("VOICE_LLM_THREADS", os.getenv("MODEL_THREADS", "3")))


def prompt_for(messages):
    if not isinstance(messages, list) or not 1 <= len(messages) <= 8:
        raise ValueError("history")
    prompt = ""
    for item in messages:
        role = item["role"]
        text = item["content"]
        if (
            role not in ("system", "assistant", "user")
            or not isinstance(text, str)
            or len(text) > 1500
        ):
            raise ValueError("message")
        text = text.replace("<|", "").replace("|>", "")
        prompt += f"<|im_start|>{role}\n{text}<|im_end|>\n"
    return prompt + "<|im_start|>assistant\n<think>\n\n</think>\n\n"


STOCK = {
    "<|im_start|>system\n" + instruction(lang, style, live=live)
    for live in (False, True)
    for lang in ("fr", "en", "zh")
    for style in ("neutral", "calm", "warm", "lively")
} | {"<|im_start|>system\n" + EXPLAIN_FR}


def routes(app, models):
    lane = asyncio.Lock()

    def generate(prompt):
        if models.chat is None:
            import llama_cpp as llama

            models.chat = llama.Llama(
                model_path=str(BASE / "Qwen3-0.6B-Q8_0.gguf"),
                verbose=False,
                n_threads=THREADS,
                n_threads_batch=THREADS,
                n_batch=256,
                n_ubatch=128,
                n_ctx=4096,
                n_gpu_layers=layers(llama),
            )
        # Keep at most a public, built-in system prefix. No user or history KV
        # prefix is shared between calls. llama.cpp checks matching tokens.
        system = prompt.partition("<|im_end|>")[0]
        if system in STOCK:
            tokens = models.chat.tokenize(system.encode(), add_bos=True, special=True)
            models.chat.n_tokens = min(models.chat.n_tokens, max(0, len(tokens) - 1))
        else:
            models.chat.reset()
        yield from models.chat.create_completion(
            prompt=prompt,
            max_tokens=96,
            temperature=0.32,
            seed=17,
            stop=["<|im_end|>", "<|im_start|>"],
            stream=True,
        )

    async def chat(r):
        body = await r.json()
        messages = body["messages"]
        prompt = prompt_for(messages)
        prefix = ""
        if (
            r.path == "/internal/draft"
            and len(messages) == 2
            and messages[0]["role"] == "system"
            and messages[1]["role"] == "user"
        ):
            prefix = spoken_prefix(messages[1]["content"])
            prompt += prefix
        response = web.StreamResponse(
            headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store"}
        )
        if r.path == "/internal/draft" and lane.locked():
            raise web.HTTPServiceUnavailable()
        async with asyncio.timeout(38), lane:
            if r.transport is None or r.transport.is_closing():
                raise web.HTTPServiceUnavailable()
            tokens = generate(prompt)
            try:
                chunk = await models.run("llm", next, tokens, None)
                if chunk is None:
                    raise RuntimeError("no response")
                await response.prepare(r)
                while chunk is not None:
                    if r.transport is None or r.transport.is_closing():
                        return response
                    text = chunk["choices"][0]["text"]
                    if prefix and text.strip():
                        text = prefix + " " + text.lstrip()
                        prefix = ""
                    data = {"choices": [{"delta": {"content": text}}]}
                    await response.write(
                        b"data: " + json.dumps(data).encode() + b"\n\n"
                    )
                    chunk = await models.run("llm", next, tokens, None)
                await response.write(b"data: [DONE]\n\n")
                await response.write_eof()
            finally:
                await models.run("llm", tokens.close)
        return response

    async def warm(app):
        def warm_one():
            tokens = generate(
                prompt_for(
                    [
                        {
                            "role": "system",
                            "content": instruction(
                                "fr",
                                "neutral",
                                live=os.getenv("VOICE_LOW_LATENCY") == "1",
                            ),
                        },
                        {"role": "user", "content": "Bonjour."},
                    ]
                )
            )
            try:
                next(tokens, None)
            finally:
                tokens.close()

        await models.run("llm", warm_one)

    if os.getenv("MODEL_WARMUP") == "1":
        app.on_startup.append(warm)

    app.router.add_post("/v1/chat/completions", chat)
    if os.getenv("VOICE_LOW_LATENCY") == "1":
        app.router.add_post("/internal/draft", chat)
