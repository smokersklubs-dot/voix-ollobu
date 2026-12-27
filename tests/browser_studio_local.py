"""Small browser regression fixture. No neural models or real user credentials.

The microphone WAV, VAD, local Flite synthesis, WebSocket, worker, playback,
companion and UI are real. Recognition and model responses are test doubles.
The script deliberately does not publish their timings as model benchmarks.
"""

import asyncio
import json
import os
import secrets
import socket
import sys
from pathlib import Path

from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.server import app_for


class Fixtures:
    stt = "fixture"
    llm = "fixture"
    supports_style = True

    async def transcribe(self, pcm, lang, preview=False):
        assert len(pcm) > 4000 and lang == "en"
        return "Hello there. How are you today?", lang

    async def answer(self, text, lang, history, *, style):
        assert style in ("neutral", "calm", "warm", "lively")
        yield "Hello! It's a beautiful day to try a new voice."


async def main():
    key = secrets.token_urlsafe(32)
    os.environ.pop("VOICE_KOKORO_URL", None)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        os.environ["VOICE_ORIGINS"] = url
        runner = web.AppRunner(
            app_for({"local-test": key}, ":memory:", Fixtures()), access_log=None
        )
        await runner.setup()
        try:
            await web.SockSite(runner, sock).start()
            env = {k: v for k, v in os.environ.items() if not k.startswith("VOICE_")}
            env.update(
                VOICE_TEST_URL=url, VOICE_TEST_KEY=key, VOICE_TEST_STYLE="warm",
                VOICE_TEST_MULTIPART="1",
            )
            for script in ("browser_studio", "browser_studio_v3"):
                proc = await asyncio.create_subprocess_exec(
                    sys.executable,
                    str(ROOT / "tests" / (script + ".py")),
                    env=env,
                    stdout=asyncio.subprocess.PIPE,
                )
                try:
                    output, _ = await asyncio.wait_for(proc.communicate(), timeout=120)
                finally:
                    if proc.returncode is None:
                        proc.terminate()
                        await proc.wait()
                if proc.returncode:
                    raise RuntimeError(f"Failure in {script}")
                data = json.loads(output)
                print(
                    json.dumps(
                        {
                            "test": script,
                            "doubles": ["STT", "LLM"],
                            "checks": {
                                k: v for k, v in data.items() if not k.endswith("Ms")
                            },
                        }
                    )
                )
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
