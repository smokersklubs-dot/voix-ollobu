"""One private, disposable stream for the bundled text-only worker.

No socket writes to the user, memory, learning or tools. An opt-in private
audio observer may prepare a clause, but Session.run is the only consumer
after the final VAD and transcript have been accepted.
"""

import asyncio
import contextlib
import time

from . import controls
from .dialogue import follow_up, unfinished


def persona(opts):
    return {
        "bright": "lively",
        "focused": "neutral",
        "calm": "calm",
        "gentle": "warm",
    }.get(opts.get("profile"), opts["style"])


def eligible(text, lang):
    return bool(
        lang == "fr"
        and 3 <= len(text) <= 180
        and not controls.match(text, lang)
        and not unfinished(text, lang)
    )


def clear_question(text, history, *, short):
    """Conservative eligibility for a shorter silence after a verified transcript."""
    if not eligible(text, "fr") or any(c in text for c in ",…:;") or any(c.isdigit() for c in text):
        return False
    if short:
        return bool(follow_up(text, history))
    if not text.endswith("?") or text.count("?") != 1:
        return False
    bare = text[:-1].strip()
    words = bare.casefold().replace("’", "'").split()
    if len(words) < 4 or unfinished(bare, "fr"):
        return False
    if words[0] not in {"qui", "quand", "où", "pourquoi", "comment", "combien",
                        "quel", "quelle", "quelles", "quels", "que"}:
        return False
    return not any(word in {"euh", "heu", "hum", "attends", "pardon", "enfin", "mais", "ou"}
                   for word in words)


class Draft:
    def __init__(self, epoch, text, lang, source, *, audio=None):
        self.identity = (epoch, text, lang)
        self.started = time.monotonic()
        self.first = None
        self.queue = asyncio.Queue(maxsize=24)
        self.closed = False
        self.accepted = False
        self.audio = audio
        self.task = asyncio.create_task(self._produce(source))

    async def _produce(self, source):
        try:
            async with contextlib.aclosing(source):
                async for token in source:
                    if self.closed:
                        return
                    if token.strip() and self.first is None:
                        self.first = time.monotonic()
                    if self.audio is not None:
                        self.audio.offer(token)
                    await self.queue.put(token)
            if self.audio is not None:
                self.audio.finish()
            await self.queue.put(None)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - extension errors fall back before any output
            if self.audio is not None:
                self.audio.cancel()
            if not self.closed:
                await self.queue.put(False)

    async def read(self, fallback):
        seen = False
        while not self.closed:
            token = await self.queue.get()
            if self.closed:
                return
            if token is False or token is None:
                if not seen:
                    # An optional worker extension can be missing. Reuse the
                    # ordinary inference route once, only before any output.
                    async with contextlib.aclosing(fallback()) as stream:
                        async for part in stream:
                            if self.closed:
                                return
                            yield part
                elif token is False:
                    raise RuntimeError("Réponse locale interrompue")
                return
            if not seen and not token.strip():
                continue
            seen = True
            self.accepted = True
            yield token

    def cancel(self):
        if self.closed:
            return
        self.closed = True
        if self.audio is not None:
            self.audio.cancel()
        self.task.cancel()
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait(None)
