"""Outbound PC worker. Only the local, pinned Ollama model may receive prompts.

The PC operator installs Ollama and its model separately. This adapter cannot
pull models, choose a host, run commands, send tools or fetch a cloud model.
Use a dedicated aiohttp session with no credentials, cookies or HTTP proxies.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import aclosing

import aiohttp
from aiohttp.http_exceptions import LineTooLong

from .dialogue import spoken_prefix
from .qwen import prompt_for

_ORIGIN = "http://127.0.0.1:11434"
_MODEL = "qwen3:0.6b"
# Full manifest digest of registry.ollama.ai/v2/library/qwen3/manifests/0.6b.
# Record and review future model changes explicitly. This is the Q4_K_M release.
_DIGEST = "7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435"
_MANIFESTS = {
    _MODEL: _DIGEST,
    "qwen3:1.7b": "8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7",
    "qwen3:4b-instruct": "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0",
}
SUPPORTED = tuple(_MANIFESTS)
_PROBE = aiohttp.ClientTimeout(total=0.75, connect=0.3)
_WARM = aiohttp.ClientTimeout(total=35, connect=1)
_GENERATE = aiohttp.ClientTimeout(total=20, connect=0.5, sock_read=4)
_ERRORS = (
    aiohttp.ClientError,
    LineTooLong,
    OSError,
    RuntimeError,
    ValueError,
    RecursionError,
)


async def _local_only(request, handler):
    # Check the resolved request, including session defaults, before any I/O.
    if (
        request.proxy is not None
        or str(request.url.origin()) != _ORIGIN
        or request.headers.get("Host") != request.url.raw_authority
        or any(
            h in request.headers
            for h in ("Authorization", "Proxy-Authorization", "Cookie")
        )
    ):
        raise RuntimeError("Unsafe local transport")
    return await handler(request)


def manifest_digest(model):
    """Pinned Ollama manifest, distinct from the server GGUF digest."""
    return _MANIFESTS[model]


def pc_prompt(model, messages):
    # Instruct 2507 starts its direct response at the assistant header.
    # Hybrid models need their explicit empty thinking block.
    if model not in SUPPORTED:
        raise ValueError("Unsupported local model")
    return prompt_for(messages, instruct=model == "qwen3:4b-instruct")


def _prompt(model, messages, draft):
    if (
        type(draft) is not bool
        or not isinstance(messages, list)
        or not 2 <= len(messages) <= 8
        or not all(
            isinstance(item, dict)
            and set(item) == {"role", "content"}
            and isinstance(item["content"], str)
            for item in messages
        )
        or messages[0]["role"] != "system"
        or messages[-1]["role"] != "user"
        or any(item["role"] == "system" for item in messages[1:])
    ):
        raise ValueError("Invalid request")
    raw = pc_prompt(model, messages)
    prefix = (
        spoken_prefix(messages[-1]["content"]) if draft and len(messages) == 2 else ""
    )
    return raw + prefix, prefix


class OllamaGPU:
    """One local generation at a time, with admission controlled by /api/ps."""

    def __init__(self, http: aiohttp.ClientSession, model: str = _MODEL):
        if not isinstance(model, str) or model not in _MANIFESTS:
            raise ValueError("Unsupported local model")
        self._model = model
        self.http = http
        self._warmed = False
        self._lane = asyncio.Lock()
        self._residency = None

    @property
    def model(self):
        return self._model

    @property
    def residency(self):
        """Last fully verified /api/ps allocation (size, size_vram), in bytes."""
        return self._residency if self._warmed else None

    def _request(self, method, path, timeout, body=None):
        return self.http.request(
            method,
            _ORIGIN + path,
            json=body,
            timeout=timeout,
            allow_redirects=False,
            read_bufsize=16384,
            auto_decompress=False,
            headers={"Accept-Encoding": "identity"},
            middlewares=(_local_only,),
        )

    async def _status(self, *, running: bool) -> str:
        self._residency = None
        path = "/api/ps" if running else "/api/tags"
        async with self._request("GET", path, _PROBE) as res:
            if res.status != 200 or res.content_type != "application/json":
                return "unavailable"
            data = bytearray()
            async for chunk in res.content.iter_chunked(16384):
                data.extend(chunk)
                if len(data) > 1024 * 1024:
                    return "unavailable"
        doc = json.loads(data)
        if (
            not isinstance(doc, dict)
            or not isinstance(doc.get("models"), list)
            or "error" in doc
        ):
            return "unavailable"
        matches = [
            m
            for m in doc["models"]
            if isinstance(m, dict) and m.get("name") == self.model
        ]
        if not matches:
            return "absent"
        if len(matches) != 1:
            return "incompatible"
        model = matches[0]
        digest = manifest_digest(self.model)
        if (
            model.get("model") != self.model
            or model.get("digest") not in (digest, "sha256:" + digest)
            or model.get("remote_host")
            or model.get("remote_model")
        ):
            return "incompatible"
        size = model.get("size")
        vram = model.get("size_vram")
        if (
            type(size) is int
            and size > 0
            and (not running or (type(vram) is int and vram == size))
        ):
            if running:
                self._residency = (size, vram)
            return "verified"
        return "incompatible"

    async def installation(self) -> str:
        """Distinguish a missing model from a mismatched tag and an offline daemon."""
        try:
            return await self._status(running=False)
        except _ERRORS:
            return "unavailable"

    async def _present(self, *, running: bool) -> bool:
        return await self._status(running=running) == "verified"

    async def ready(self) -> bool:
        """Probe a warmed instance. An evicted or partially loaded model is unavailable."""
        try:
            return self._warmed and await self._present(running=True)
        except _ERRORS:
            return False

    async def warm(self) -> bool:
        """Use only a public greeting to wake the model and prove GPU residency."""
        if self._lane.locked():
            return False
        async with self._lane:
            self._warmed = False
            try:
                if not await self._present(running=False):
                    return False
                prompt = pc_prompt(
                    self.model,
                    [
                        {"role": "system", "content": "Answer with a single word."},
                        {"role": "user", "content": "Hello."},
                    ],
                )
                async for _ in self._stream(prompt, warm=True):
                    pass
                self._warmed = await self._present(running=True)
            except _ERRORS:
                return False
            return self._warmed

    async def _stream(self, prompt, *, warm=False) -> AsyncIterator[str]:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "raw": True,
            "truncate": False,
            "think": False,
            "stream": True,
            "keep_alive": "5m",
            "options": {
                "num_ctx": 4096,
                "num_predict": 8 if warm else 96,
                "temperature": 0.32,
                "seed": 17,
                "stop": ["<|im_end|>", "<|im_start|>"],
            },
        }
        async with self._request(
            "POST", "/api/generate", _WARM if warm else _GENERATE, payload
        ) as res:
            if res.status != 200 or res.content_type != "application/x-ndjson":
                raise RuntimeError("Invalid generation response")
            seen = False
            chars = total = 0
            async for line in res.content:
                total += len(line)
                if len(line) > 16384 or total > 131072:
                    raise ValueError("Response too long")
                row = json.loads(line)
                if (
                    not isinstance(row, dict)
                    or "error" in row
                    or row.get("model") != self.model
                    or type(row.get("done")) is not bool
                    or not isinstance(row.get("response"), str)
                    or row.get("thinking")
                    or row.get("tool_calls")
                    or row.get("remote_host")
                    or row.get("remote_model")
                ):
                    raise ValueError("Invalid generation event")
                part = row["response"]
                chars += len(part)
                # Raw Qwen tags can be split across events. Never forward the
                # start of a tag, a reasoning trace or an untrusted tool call.
                if (
                    chars > 1024
                    or "<" in part
                    or any(
                        (ord(c) < 32 and c not in "\n\t\r")
                        or 0xD800 <= ord(c) <= 0xDFFF
                        for c in part
                    )
                ):
                    raise ValueError("Invalid text")
                seen = seen or bool(part.strip())
                if row["done"] and (
                    not seen
                    or (
                        row.get("done_reason") not in (None, "stop")
                        and not (warm and row.get("done_reason") == "length")
                    )
                ):
                    raise RuntimeError("Incomplete response")
                if part:
                    yield part
                if row["done"]:
                    return
            raise RuntimeError("Incomplete response")

    async def tokens(self, messages, draft: bool = False) -> AsyncIterator[str]:
        """Emit deltas, preserving the existing French draft prefix exactly once."""
        if self._lane.locked():
            raise RuntimeError("GPU busy")
        async with self._lane:
            try:
                prompt, prefix = _prompt(self.model, messages, draft)
                # A warm instance can outlive a tag replacement. Reject it
                # before dispatch even if the old model is still in /api/ps.
                if (
                    not self._warmed
                    or not await self._present(running=False)
                    or not await self.ready()
                ):
                    raise RuntimeError("GPU unavailable")
                async with aclosing(self._stream(prompt)) as stream:
                    async for part in stream:
                        if prefix and part.strip():
                            part = prefix + " " + part.lstrip()
                            prefix = ""
                        yield part
                if not await self.ready():
                    raise RuntimeError("GPU evicted")
            except _ERRORS:
                # The Ollama error body may contain input data.
                raise RuntimeError("Local GPU generation unavailable") from None
