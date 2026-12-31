"""Optional local text model adapter (Qwen3 or MiniCPM5). The lab has no tool calls or write access."""

import asyncio
import json
import os
from pathlib import Path

from aiohttp import web

from .device import load_llm, policy
from .qwen_profiles import CALL_PROFILES, PROFILES, selected
from .dialogue import CALL_FR, DIRECT_FR, EXPLAIN_FR, VOICE_BRIEF, instruction, spoken_prefix

BASE = Path(os.getenv("MODEL_DIR", "models"))
THREADS = int(os.getenv("VOICE_LLM_THREADS", os.getenv("MODEL_THREADS", "3")))


def prompt_for(messages, *, instruct=False, assistant_history_think=False, lfm=False):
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
        if assistant_history_think or lfm:
            # Closed text-only ChatML variant: do not accept embedded control
            # or tool markers from user content or earlier model output.
            for marker in ("<think>", "</think>", "<tool_response>", "</tool_response>",
                           "<tool_def_sep>", "<function", "</function>", "<param", "</param>"):
                text = text.replace(marker, "")
            if role == "assistant" and assistant_history_think:
                text = "<think>\n\n</think>\n\n" + text.lstrip("\n")
        prompt += f"<|im_start|>{role}\n{text}<|im_end|>\n"
    prompt += "<|im_start|>assistant\n"
    if lfm and not instruct:
        # Experimental text-only direct completion; the official template
        # opens a thinking block. Close it before allowing audible content.
        return prompt + "<think></think>"
    return prompt if instruct else prompt + "<think>\n\n</think>\n\n"


STOCK = {
    "<|im_start|>system\n" + instruction(lang, style, live=live)
    for live in (False, True)
    for lang in ("fr", "en", "zh")
    for style in ("neutral", "calm", "warm", "lively")
} | {"<|im_start|>system\n" + text for text in (EXPLAIN_FR, VOICE_BRIEF)}


# Prefixes stop immediately before the first user token. Never add keys
# derived from a request, even on a cache miss. Build on a fresh context
# during startup, on the same single worker thread as text generation.
_WARM_PREFIXES = tuple(
    "<|im_start|>system\n" + text + "<|im_end|>\n<|im_start|>user\n"
    for text in (
        instruction("fr", "neutral", live=True),
        instruction("fr", "neutral"),
        EXPLAIN_FR,
    )
)


class PublicPrefixes:
    """Small, RAM-only snapshots of bundled French prompts, never of calls."""

    def __init__(self, chat, api, *, conversation=False):
        import ctypes

        self.cache = {}
        self.api = api
        allowed = _WARM_PREFIXES + ((_CALL_HEADER,) if conversation else ())
        for prefix in allowed:
            tokens = chat.tokenize(prefix.encode(), add_bos=True, special=True)
            chat.reset()
            chat.eval(tokens)
            size = api.llama_state_seq_get_size(chat._ctx.ctx, 0)
            if not 0 < size <= 16 * 1024 * 1024:
                continue
            buffer = (ctypes.c_uint8 * size)()
            if api.llama_state_seq_get_data(chat._ctx.ctx, buffer, size, 0) == size:
                self.cache[prefix] = (tokens, buffer)
        chat.reset()

    def restore(self, chat, prompt):
        for prefix, (tokens, buffer) in self.cache.items():
            if not prompt.startswith(prefix):
                continue
            # llama.cpp also compares the tokens to the complete prompt.
            # A tokenizer may merge the final newline with the first word.
            # Sequence removal invalidates *all* old positions, like Llama.eval.
            # Clearing the entire four-thousand-token allocation on every turn
            # would wake hundreds of MB of otherwise unused memory.
            chat.reset()
            if not chat._ctx.kv_cache_seq_rm(-1, 0, -1):
                chat._ctx.kv_cache_clear()
                return False
            size = len(buffer)
            used = self.api.llama_state_seq_set_data(chat._ctx.ctx, buffer, size, 0)
            if used != size:
                self.cache.clear()
                chat._ctx.kv_cache_clear()
                return False
            chat.input_ids[: len(tokens)] = tokens
            chat.n_tokens = len(tokens)
            return True
        return False


def memory_map():
    """Avoid repeated GGUF file reads under pressure on a dedicated CPU worker."""
    return (
        policy()["llm"] != "cpu"
        or os.getenv("VOICE_LOW_LATENCY") != "1"
        or os.getenv("VOICE_QWEN_MMAP", "1") != "0"
    )


def cuda_tuning():
    """Opt-in Ada experiment; never tune a CPU or auto-fallback profile."""
    if os.getenv("VOICE_QWEN_CUDA_FAST") != "1":
        return {}
    if policy()["llm"] != "cuda":
        raise ValueError("Le profil Qwen rapide exige CUDA strict")
    return {"flash_attn": True, "offload_kqv": True}


def prompt_limits():
    """Bound prompt and score buffers for memory-constrained CPU workers."""
    if (
        policy()["llm"] == "cpu"
        and os.getenv("VOICE_LOW_LATENCY") == "1"
        and os.getenv("VOICE_QWEN_COMPACT") == "1"
    ):
        # llama-cpp-python allocates a float32 score matrix with n_batch
        # vocabulary rows. Split longer prompts internally; never truncate.
        if (os.getenv("VOICE_V26_CPU_FAST") == "1"
                and os.getenv("VOICE_V24_CPU_FAST") == "1"
                and selected() in ("minicpm5:2b-q4", "lfm2.5:2.6b-q4", "lfm2.5:350m-q4")):
            return 256, 128, 1024
        return 64, 64, 1024
    return 256, 128, 4096


_CALL_SYSTEM = "<|im_start|>system\n" + CALL_FR
_CALL_HEADER = _CALL_SYSTEM + "<|im_end|>\n<|im_start|>user\n"
_EXPLAIN_SYSTEM = "<|im_start|>system\n" + EXPLAIN_FR
_EXPLAIN_HEADER = _EXPLAIN_SYSTEM + "<|im_end|>\n<|im_start|>user\n"
_DIRECT_SYSTEM = "<|im_start|>system\n" + DIRECT_FR
_DIRECT_HEADER = _DIRECT_SYSTEM + "<|im_end|>\n<|im_start|>user\n"


def direct_header(chat, prompt):
    """Bound reuse to a token-identical, compiled-in header. Never include a user token."""
    header = next((h for h in (_CALL_HEADER, _DIRECT_HEADER, _EXPLAIN_HEADER)
                   if prompt.startswith(h)), None)
    if header is None:
        chat.reset()
        return
    ids = chat.tokenize(header.encode(), add_bos=True, special=True)
    # The tokenizer may merge the newline with the user's first word. Compare
    # to the previous sequence here. llama.cpp checks the new prompt again.
    if chat.n_tokens < len(ids) or list(chat.input_ids[:len(ids)]) != ids:
        chat.reset()
        return
    chat.n_tokens = len(ids)


def warm_prefix_mode():
    """Keep legacy stock matching, opt into snapshots or disable both."""
    mode = os.getenv("VOICE_WARM_PREFIXES", "stock")
    return mode if mode in {"1", "stock"} else "0"


def snapshot_enabled(mode, conversation):
    """V21 switches between public French instructions on one decoder."""
    return mode == "1" or (mode == "stock" and conversation)


def routes(app, models):
    key = selected()
    profile = PROFILES[key]
    lane = asyncio.Lock()
    reuse_prefix = "0" if profile.lfm else warm_prefix_mode()
    direct = (
        key == "qwen3:1.7b" and os.getenv("VOICE_V20_DIRECT") == "1"
        and os.getenv("VOICE_LOW_LATENCY") == "1"
    )
    conversation = (
        key in CALL_PROFILES and os.getenv("VOICE_V21_CALL") == "1"
        and os.getenv("VOICE_LOW_LATENCY") == "1"
    )
    prefixes = None
    prompt_batch, physical_batch, context = prompt_limits()
    cuda_options = cuda_tuning()

    def generate(prompt):
        nonlocal prefixes, context
        # Keep the conservative byte bound on a cold model. On a warm
        # compact context, check the actual tokenizer before closing and
        # rehashing/reloading the GGUF (particularly costly for UTF-8 text).
        # Reserve the same 128 tokens for generation and control markers.
        raw = prompt.encode("utf-8")
        promote = context < 4096 and len(raw) + 128 > context
        tokenize = getattr(models.chat, "tokenize", None)
        if promote and callable(tokenize):
            actual = tokenize(raw, add_bos=True, special=True)
            promote = len(actual) + 128 > context
        if promote:
            if models.chat is not None:
                models.chat.close()
                models.chat = None
            prefixes = None
            context = 4096
        if models.chat is None:
            import llama_cpp as llama

            models.llm_status = None
            path = profile.checked(BASE)
            models.chat, status = load_llm(
                llama,
                model_path=str(path),
                verbose=False,
                n_threads=THREADS,
                n_threads_batch=THREADS,
                n_batch=prompt_batch,
                n_ubatch=physical_batch,
                n_ctx=context,
                use_mmap=memory_map(),
                **cuda_options,
            )
            models.llm_status = dict(status, profile=key, sha256=profile.digest)
            if (
                os.getenv("MODEL_WARMUP") == "1"
                and os.getenv("VOICE_LOW_LATENCY") == "1"
                and snapshot_enabled(reuse_prefix, conversation)
                and all(
                    hasattr(llama, "llama_state_seq_" + k)
                    for k in ("get_size", "get_data", "set_data")
                )
            ):
                prefixes = PublicPrefixes(models.chat, llama, conversation=conversation)
        # Keep at most a public, built-in system prefix. No user or history KV
        # prefix is shared between calls. llama.cpp checks matching tokens.
        system = prompt.partition("<|im_end|>")[0]
        concise = (direct and system == _DIRECT_SYSTEM) or (
            conversation and system in (_CALL_SYSTEM, _EXPLAIN_SYSTEM)
        )
        if reuse_prefix == "0":
            models.chat.reset()
        elif concise:
            direct_header(models.chat, prompt)
            if not models.chat.n_tokens and conversation and prefixes is not None:
                prefixes.restore(models.chat, prompt)
        elif prefixes is None or not prefixes.restore(models.chat, prompt):
            if system in STOCK:
                tokens = models.chat.tokenize(
                    system.encode(), add_bos=True, special=True
                )
                models.chat.n_tokens = min(
                    models.chat.n_tokens, max(0, len(tokens) - 1)
                )
            else:
                models.chat.reset()
        yield from models.chat.create_completion(
            prompt=prompt,
            max_tokens=96,
            temperature=(
                0.0 if concise or (
                    key == "qwen3:1.7b"
                    and system == "<|im_start|>system\n" + VOICE_BRIEF
                    and os.getenv("VOICE_V19_DIALOGUE") == "1"
                    and os.getenv("VOICE_LOW_LATENCY") == "1"
                )
                else 0.32
            ),
            seed=17,
            stop=["<|im_end|>", "<|im_start|>"],
            stream=True,
        )

    async def chat(r):
        body = await r.json()
        if not isinstance(body, dict):
            raise web.HTTPBadRequest()
        messages = body["messages"]
        if body.get("model", key) != key:
            raise web.HTTPBadRequest(text="Profil différent du modèle chargé")
        prompt = prompt_for(messages, instruct=profile.instruct,
                            assistant_history_think=profile.assistant_history_think, lfm=profile.lfm)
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
                status = models.llm_status
                response.headers["X-Ollobu-Profile"] = status["profile"]
                response.headers["X-Ollobu-Backend"] = status["backend"]
                if status["fallback"]:
                    response.headers["X-Ollobu-Fallback"] = status["fallback"]
                await response.prepare(r)
                while chunk is not None:
                    if r.transport is None or r.transport.is_closing():
                        return response
                    choice = chunk["choices"][0]
                    if choice.get("finish_reason") not in (None, "stop"):
                        # Do not let a token limit look like a fully delivered answer.
                        # The stream consumer rejects EOF without a [DONE] marker.
                        await response.write_eof()
                        return response
                    text = choice["text"]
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
                            "content": CALL_FR if conversation else DIRECT_FR if direct else instruction(
                                "fr",
                                "neutral",
                                live=os.getenv("VOICE_LOW_LATENCY") == "1",
                            ),
                        },
                        {"role": "user", "content": "Bonjour."},
                    ],
                    instruct=profile.instruct,
                    assistant_history_think=profile.assistant_history_think, lfm=profile.lfm,
                )
            )
            try:
                next(tokens, None)
            finally:
                tokens.close()

        # V24 reads the verified GGUF into RAM and builds public-prefix
        # snapshots before the worker can report healthy. A cold start is
        # distinct from a live request; keep live limits and fail readiness
        # if this bounded startup budget is exceeded.
        if os.getenv("VOICE_V24_CPU_FAST") == "1":
            await models.run("llm", warm_one, timeout=90)
        else:
            await models.run("llm", warm_one)

    if os.getenv("MODEL_WARMUP") == "1":
        app.on_startup.append(warm)

    app.router.add_post("/v1/chat/completions", chat)
    if os.getenv("VOICE_LOW_LATENCY") == "1":
        app.router.add_post("/internal/draft", chat)
