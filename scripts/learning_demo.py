"""VOIX V5. Real local dictation, synthetic feedback and reversible correction."""

import argparse
import asyncio
import hashlib
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import tempfile
from contextlib import ExitStack, closing
from pathlib import Path
from time import monotonic
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from engine.audio import pcm_info
from engine.audio import wav as wrap_wav
from engine.levels import balance, voice_gain
from engine.server import app_for
from scripts.acceptance import launch, request

BOT = "atelier"
PACKAGING = "Prépare la commande Dupont."
BRIDGE = "Nous passons près du pont."
HOLDOUT = "Cinq cents boîtes rigides avec dorure pour Dupont."
RATE = 16000
FRAME = 640  # 20 ms, signed 16-bit mono


def synthesize(worker, text, voice="ff_siwis"):
    wav = request(
        worker + "/v1/audio/speech",
        {"input": text, "voice": voice, "response_format": "wav"},
    )
    return microphone(wav)


def microphone(wav):
    pcm = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            "pipe:0",
            "-ar",
            str(RATE),
            "-ac",
            "1",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=wav,
        capture_output=True,
        check=True,
        timeout=20,
    ).stdout
    return bytes(6 * FRAME) + pcm + bytes(50 * FRAME + (-len(pcm)) % FRAME)


async def dictate(http, headers, pcm):
    async with http.post(
        "/v1/tickets",
        headers=headers,
        json={"botId": BOT, "mode": "dictation", "consent": True},
    ) as response:
        response.raise_for_status()
        ticket = (await response.json())["ticket"]
    async with http.ws_connect("/v1/voice/" + BOT) as ws:
        await ws.send_json(
            {
                "type": "hello",
                "mode": "dictation",
                "lang": "fr",
                "voice": "ff_siwis",
                "ticket": ticket,
                "sampleRate": RATE,
            }
        )
        ready = await ws.receive_json()
        assert ready["type"] == "ready" and ready["stt"] == "whisper.cpp"
        assert ready["mode"] == "dictation"
        start = monotonic()
        for index in range(0, len(pcm), FRAME):
            await asyncio.sleep(max(0, start + index / (2 * RATE) - monotonic()))
            await ws.send_bytes(pcm[index : index + FRAME])
        draft = None
        captured = False
        while True:
            event = await ws.receive_json(timeout=30)
            kind = event["type"]
            if kind == "capture_ready":
                captured = True
            elif kind == "draft":
                assert captured and draft is None and event["lang"] == "fr"
                draft = event
            elif kind == "metrics":
                assert draft is not None
                return {
                    "draft": draft["text"],
                    "sttMs": event["sttMs"],
                    "pauseMs": event["pauseMs"],
                }, draft.get("learningId")
            else:
                assert kind in {"listening", "vad", "partial"}, kind


async def learning(http, headers, action=None, **fields):
    endpoint = "/v1/learning/" + BOT
    operation = (
        http.get(endpoint, headers=headers)
        if action is None
        else http.post(endpoint, headers=headers, json={"action": action, **fields})
    )
    async with operation as result:
        result.raise_for_status()
        return await result.json()


def proposal(report):
    return next(
        p
        for p in report["proposals"]
        if p["kind"] == "correction" and p["mode"] == "dictation" and p["lang"] == "fr"
    )


def check_storage(db):
    # Check live SQLite rows before erasure, without exporting identifiers.
    for file in (Path(db), Path(db + ".learning.db")):
        assert file.is_file()
        with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as conn:
            data = "\n".join(conn.iterdump()).casefold()
            for word in (
                "prépare",
                "commande du pont",
                "commande dupont",
                "passons près",
                "rigides",
            ):
                assert word not in data, "Unexpected input text persisted"


async def exercise(folder, sample, control, holdout, balanced):
    keys = {k: secrets.token_urlsafe(32) for k in ("a", "b")}
    a, b = ({"Authorization": "Bearer " + token} for token in keys.values())
    db = str(folder / "test.sqlite")
    observations = []
    statuses = []

    def app():
        return TestClient(TestServer(app_for(keys, db)))

    async def record(http, phase, account=a, signal=sample, consent=True):
        row, event_id = await dictate(http, account, signal)
        assert bool(event_id) is consent
        row.update(phase=phase, account="A" if account is a else "B")
        observations.append(row)
        return row["draft"], event_id

    async with app() as http:
        original, _ = await record(http, "off", consent=False)
        assert "commande du pont" in original.lower(), (
            "This signal did not trigger the intended homophone error",
            original,
        )
        initial = await learning(http, a)
        assert not initial["enabled"] and not initial["recent"]
        assert (await learning(http, a, "enable"))["enabled"]
        assert (await learning(http, b, "enable"))["enabled"]
        for i in range(3):
            text, observation_id = await record(http, "observe")
            assert text == original
            state = await learning(
                http, a, "feedback", id=observation_id, correction="dupont"
            )
            if i < 2:
                assert not any(p["kind"] == "correction" for p in state["proposals"])
        p = proposal(state)
        assert p["status"] == "pending" and p["proofs"] == 3
        statuses.append(p["status"])
        assert not (await learning(http, b))["recent"]
        accepted = proposal(await learning(http, a, "accept", id=p["id"]))
        assert accepted["status"] == "accepted"
        statuses.append(accepted["status"])
        assert (await record(http, "accepted"))[0] == original
        trial = proposal(await learning(http, a, "apply", id=p["id"]))
        assert trial["status"] == "trial"
        statuses.append(trial["status"])

    # Restart the WebSocket server and reopen the same temporary database.
    async with app() as http:
        assert proposal(await learning(http, a))["status"] == "trial"
        (text_a, _), (text_b, _) = await asyncio.gather(
            record(http, "trial"), record(http, "control", b)
        )
        assert text_b == original
        assert text_a == original.replace("du pont", "Dupont")
        assert not (await learning(http, b))["proposals"]
        for _ in range(2):
            assert (await record(http, "trial"))[0] == text_a
        current = proposal(await learning(http, a))
        assert current["before"]["turns"] >= 3 and current["after"]["turns"] >= 3
        assert current["before"]["corrections"] == 3
        assert current["after"]["corrections"] == 0
        neutral, _ = await record(http, "bridge", signal=control)
        assert "du pont" in neutral.lower() and "Dupont" not in neutral
        raw, _ = await record(http, "holdout_control", b, holdout)
        corrected, _ = await record(http, "holdout", a, holdout)
        assert raw == "500 boîtes rigides avec dorure pour du pont.", raw
        assert corrected == "500 boîtes rigides avec dorure pour Dupont.", corrected
        # Keep the exact legacy check above. The new playback gain can alter
        # recognition, so compare the same second stimulus across accounts.
        heard, _ = await record(http, "balanced_control", b, balanced)
        learned, _ = await record(http, "balanced_trial", a, balanced)
        assert heard.endswith("pour du pont."), heard
        assert learned == heard.removesuffix("du pont.") + "Dupont.", learned
        check_storage(db)
        back = proposal(await learning(http, a, "rollback", id=p["id"]))
        assert back["status"] == "rolled_back"
        statuses.append(back["status"])
        assert (await record(http, "rollback"))[0] == original
        await learning(http, a, "erase")
        erased = await learning(http, a)
        assert (
            not erased["enabled"] and not erased["recent"] and not erased["proposals"]
        )
        assert len((await learning(http, b))["recent"]) == 3

    return {
        "protocol": "synthetic ff_siwis + ff_amelie, real STT and WebSocket, scripted feedback",
        "recognizer": "whisper.cpp small Q5_1 FR, 3 threads",
        "dictation": True,
        "clock": "sttMs from VAD decision; no audio playback",
        "pcm": [
            {
                "phrase": phrase,
                "voice": voice,
                "sha256": hashlib.sha256(wave).hexdigest(),
                "durationMs": len(wave) // 32,
            }
            for phrase, wave, voice in (
                (PACKAGING, sample, "ff_siwis"),
                (BRIDGE, control, "ff_siwis"),
                (HOLDOUT, holdout, "ff_amelie"),
            )
        ],
        "balancedHoldout": {
            "sha256": hashlib.sha256(balanced).hexdigest(),
            "unchangedExceptName": True,
            "exactAfterCorrection": learned
            == "500 boîtes rigides avec dorure pour Dupont.",
        },
        "events": observations,
        "statuses": statuses,
        "proofsAtAcceptance": p["proofs"],
        "before": current["before"],
        "after": current["after"],
        "serverRestartedDuringTrial": True,
        "concurrentControlIsolated": True,
        "accountEraseIsolated": True,
        "syntheticPhrasesAbsentInSQLiteRows": True,
    }


async def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--port", type=int, default=8769)
    args = parser.parse_args()
    worker = f"http://127.0.0.1:{args.port}"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("VOICE_", "WHISPER_", "MODEL"))
    }
    env.update(
        MODELS_BIND="127.0.0.1",
        MODELS_PORT=str(args.port),
        MODEL_DIR="models",
        WHISPER_FR_SMALL="1",
        WHISPER_THREADS="3",
        WHISPER_ADAPT="1",
        WHISPER_AUDIO_CTX="512",
        MODEL_THREADS="3",
        MODEL_WARMUP="1",
        VOICE_KITTEN_FR="pico",
        VOICE_KITTEN_LEVELS="0",  # capture the unaltered reference first
        VOICE_KOKORO_URL=worker,
        VOICE_KOKORO_LANGS="fr",
        VOICE_STT_URL=worker,
        VOICE_PARTIALS="1",
        VOICE_REQUIRE_SCOPE="1",
        OMP_NUM_THREADS="3",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", args.port))
    with ExitStack() as stack, patch.dict(os.environ, env, clear=True):
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        launch(stack, "engine.inference", env, worker + "/health")
        signal = synthesize(worker, PACKAGING)
        bridge = synthesize(worker, BRIDGE)
        source = request(
            worker + "/v1/audio/speech",
            {"input": HOLDOUT, "voice": "ff_amelie", "response_format": "wav"},
        )
        raw, rate = pcm_info(source, 24000)
        with patch.dict(os.environ, VOICE_KITTEN_LEVELS="1"):
            adjusted = balance(raw, voice_gain("ff_amelie"))
        assert raw != adjusted and len(raw) == len(adjusted)
        holdout, balanced = microphone(source), microphone(wrap_wav(adjusted, rate))
        async with asyncio.timeout(150):
            result = await exercise(folder, signal, bridge, holdout, balanced)
    report = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as file:
            file.write(report)
    print(report, end="")


if __name__ == "__main__":
    asyncio.run(main())
