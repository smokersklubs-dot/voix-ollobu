"""Private first-clause audio, valid only for the exact accepted voice request."""
import asyncio
import contextlib


class AudioAhead:
    """Bounded, disposable speculation. Never writes to a client or cache."""

    def __init__(self, clauses, prepare):
        self.tokens = asyncio.Queue(maxsize=24)
        self.audio = asyncio.Queue(maxsize=4)
        self.collecting = True
        self.closed = False
        self.taken = False
        self.key = None
        self.characters = 0
        self.task = asyncio.create_task(self._run(clauses, prepare))

    def offer(self, token):
        if not self.collecting or self.closed:
            return
        self.characters += len(token)
        if self.characters > 1800 or self.tokens.full():
            self.cancel()
            return
        self.tokens.put_nowait(token)

    def finish(self):
        if self.collecting and not self.closed:
            if self.tokens.full():
                self.cancel()
            else:
                self.tokens.put_nowait(None)

    async def _tokens(self):
        while not self.closed:
            token = await self.tokens.get()
            if token is None or self.closed:
                return
            yield token

    async def _run(self, clauses, prepare):
        try:
            async with contextlib.aclosing(clauses(self._tokens())) as stream:
                text = await anext(stream, None)
            self.collecting = False
            while not self.tokens.empty():
                self.tokens.get_nowait()
            if text is None or self.closed:
                return
            candidate = prepare(text)
            if candidate is None:
                return
            self.key, source = candidate
            async with contextlib.aclosing(source) as stream:
                async for block in stream:
                    if self.closed:
                        return
                    await self.audio.put(block)
            await self.audio.put(None)
        except asyncio.CancelledError:
            raise
        except Exception:
            if not self.closed and self.key is not None:
                await self.audio.put(False)
        finally:
            self.collecting = False

    def take(self, key):
        # If the clause has not become available yet, the normal path wins.
        # A changed text, voice, speed, style or glossary invalidates the audio.
        if self.closed or self.taken:
            return None
        if key != self.key or self.key is None:
            self.cancel()
            return None
        self.taken = True
        return self._read()

    async def _read(self):
        try:
            while not self.closed:
                block = await self.audio.get()
                if self.closed or block is False:
                    raise RuntimeError("Private audio interrupted")
                if block is None:
                    return
                yield block
        finally:
            self.cancel()

    def cancel(self):
        if self.closed:
            return
        self.closed = True
        self.collecting = False
        self.task.cancel()
        for queue in (self.tokens, self.audio):
            while not queue.empty():
                queue.get_nowait()
        self.audio.put_nowait(False)


async def prefer_ahead(ahead, ordinary, *, on_use=None):
    """Retry ordinary synthesis only before the first speculative audio block."""
    sent = False
    if ahead is not None:
        try:
            async with contextlib.aclosing(ahead) as stream:
                async for block in stream:
                    if not sent and on_use is not None:
                        on_use()
                    sent = True
                    yield block
            if sent:
                return
        except Exception:
            if sent:
                raise
    async with contextlib.aclosing(ordinary()) as stream:
        async for block in stream:
            yield block
