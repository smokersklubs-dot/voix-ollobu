"""Loopback wire check. Real v1 and Flite, Python peer, simulated DSP receipts."""
import asyncio
import json
import os
import secrets
import struct
from unittest.mock import patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from engine.server import app_for
from .host_ticket import issue_preview


TEXT = "We can continue after a short break, or we can finish here for today."
VOICE = "flite-slt"


def check(ok):
    if not ok:
        raise AssertionError("Unexpected preview protocol or WAV")


def inspect_wav(data):
    check(46 <= len(data) <= 96044 and len(data) % 2 == 0)
    header = struct.unpack_from("<4sI4s4sIHHIIHH4sI", data)
    rate = header[7]
    check(8000 <= rate <= 48000 and (len(data)-44)//2 <= rate)
    check(header == (b"RIFF", len(data)-8, b"WAVE", b"fmt ", 16, 1, 1,
                     rate, 2*rate, 2, 16, b"data", len(data)-44))
    samples = struct.iter_unpack("<h", memoryview(data)[44:])
    return max(abs(value[0]) for value in samples)


async def preview(client, key, interrupt):
    request = {"botId": "unity", "consent": True, "mode": "preview", "text": TEXT}
    settings = dict(service_key=key, allowed_bot="unity", approved_text=TEXT)
    for invalid in ({"mode": "call"}, {"botId": "other"}, {"consent": False}, {"text": "Other"}):
        try:
            await issue_preview(client, request={**request, **invalid}, **settings)
        except PermissionError:
            continue
        raise AssertionError("Unauthorized preview request")
    ticket = await issue_preview(client, request=request, **settings)
    check(len(ticket) == 43)
    ws = await client.ws_connect("/v1/voice/unity")
    try:
        await ws.send_json(dict(type="hello", sampleRate=16000, mode="preview",
                                voice=VOICE, lang="en", style="neutral", speed=1, ticket=ticket))
        ready = await ws.receive_json()
        check(ready["type"] == "ready" and ready["mode"] == "preview"
              and ready["manualAck"] and ready["voice"] == VOICE)
        await ws.send_json({"type": "preview", "text": TEXT})
        last = peak = turn = credits = 0
        stopped = False
        while True:
            event = await ws.receive_json()
            kind = event["type"]
            if kind == "metrics":
                continue
            if kind == "barge_in":
                check(stopped and event["ack"] == 1 and event["turn"] > turn and credits == 0)
                await ws.send_json({"type": "bye"})
                return {"interrupted": True, "confirmed": True, "played": credits}
            if kind == "drained":
                check(not stopped and credits == last and credits > 0 and peak > 0
                      and event["renderConfirmed"] and event["turn"] == turn)
                await ws.send_json({"type": "bye"})
                return {"wav": last, "simulatedPlayed": credits, "drained": True}
            check(kind == "audio" and event["mime"] == "audio/wav" and event["voice"] == VOICE)
            frame = await ws.receive()
            check(frame.type == WSMsgType.BINARY)
            if stopped:
                continue
            check(event["id"] == last+1 and event["turn"] > 0 and turn in (0, event["turn"]))
            peak = max(peak, inspect_wav(frame.data))
            turn, last = event["turn"], event["id"]
            await ws.send_json({"type": "rendered", "id": last})
            if interrupt:
                stopped = True
                await ws.send_json({"type": "interrupt", "ack": 1})
            else:
                await ws.send_json({"type": "played", "id": last})
                credits += 1
    finally:
        await ws.close()


async def run():
    key = secrets.token_urlsafe(32)
    with patch.dict(os.environ, VOICE_REQUIRE_SCOPE="1", VOICE_STT_URL="",
                    VOICE_KOKORO_URL="", VOICE_DIRECT_URL="", VOICE_LLM_URL=""):
        app = app_for({"test": key}, ":memory:")
        async with TestClient(TestServer(app, host="127.0.0.1")) as client:
            async with asyncio.timeout(25):
                result = [await preview(client, key, stop) for stop in (False, True)]
                print(json.dumps({"peer": "python", "unity": False, "hardware": False, "runs": result}))


if __name__ == "__main__":
    asyncio.run(run())
