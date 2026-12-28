"""Two independent SDK calls. Only fixed synthetic questions reach the microphone."""

import argparse
import asyncio
import base64
import hashlib
import json
import os
import secrets
from pathlib import Path
from unittest.mock import patch

from aiohttp import ClientSession, ClientTimeout, web
from playwright.async_api import async_playwright

from engine.audio import pcm_info

CASES = (
    (
        "de",
        "km_kit_de_jonas",
        "kf_kit_de_lena",
        "Welches Gemüse passt gut zu einer Suppe?",
    ),
    (
        "es",
        "ef_kit_es_lucia",
        "em_kit_es_javier",
        "¿Qué fruta me recomiendas para el desayuno?",
    ),
)

# Same real-time capture, SDK clock and RMS gates as browser_free/browser_status.
# Use a fresh page per question. Never request native microphone permission.
SCRIPT = """
async ({key,lang,voice,clip}) => {
  const {VoiceClient}=await import('/sdk/voice.mjs');
  const mic=new AudioContext(), stream=mic.createMediaStreamDestination();
  Object.defineProperty(navigator.mediaDevices, "getUserMedia", {value:async()=>stream.stream});
  await mic.resume();
  const audio=await mic.decodeAudioData(Uint8Array.from(atob(clip),c=>c.charCodeAt(0)).buffer);
  const gate=Promise.withResolvers(), rendered=new Set(), played=new Set();
  const row={captureConfirmed:false,renderConfirmed:false,recognized:"",answer:""};
  let end;
  const timer=setTimeout(()=>gate.resolve("timeout"),65000);
  const client=new VoiceClient({key,botId:"world",mode:"call",lang,voice,consent:true,
      autoReconnect:false,style:"neutral",onEvent(e){
    const {type,atMs:t}=e;
    if(type==="ready") row.providers={stt:e.stt,llm:e.llm,tts:e.tts,voice:e.voice};
    if(["notice","error","interrupted","fallback","control"].includes(type)){
      const code=e.key||e.code;
      gate.resolve(/^[a-zA-Z0-9._-]{1,60}$/.test(code||"")?type+"."+code:type);
      return;
    }
    if(type==="listening"&&!row.captureConfirmed){
      row.captureConfirmed=true;
      const source=mic.createBufferSource();
      source.buffer=audio;
      source.connect(stream);
      source.start(mic.currentTime+.25);
    }
    if(type==="level"&&e.source==="input"&&e.level>=.008)end=t;
    if(end===undefined)return;
    const elapsed=Math.round(t-end);
    if(type==="vad"&&!e.speaking)row.vadMs=elapsed;
    if(type==="final"){row.recognized=e.text;row.sttMs=elapsed;row.finalLang=e.lang}
    if(type==="reply"){
      if(e.lang!==lang)gate.resolve("wrongReplyRoute");
      row.replyMs??=elapsed;
      row.answer=[row.answer,e.text].filter(Boolean).join(" ");
    }
    if(type==="rendered")rendered.add(e.id);
    if(type==="played")played.add(e.id);
    if(type==="level"&&e.source==="output"&&e.level>=.015){
      row.onsetMs??=elapsed;
      row.lastActiveMs=elapsed;
    }
    if(type==="drained"){
      row.drainedMs=elapsed;
      row.renderConfirmed=e.renderConfirmed===true && played.size>0 &&
        played.size===rendered.size && [...played].every(id=>rendered.has(id));
      gate.resolve(row.renderConfirmed?null:"unconfirmedPlayback");
    }
  }});
  try {
    client.start().catch(()=>gate.resolve("startFailed"));
    const error=await gate.promise;
    if(error)row.error=error;
    return {...row,rendered:rendered.size,played:played.size};
  }finally{clearTimeout(timer);client.close();await mic.close()}
}
"""


def verify(row):
    if row.get("error"):
        return
    if row.get("providers") != {
        "stt": "whisper.cpp",
        "llm": "local",
        "tts": "kitten",
        "voice": row["voice"],
    }:
        row["error"] = "unexpectedProviders"
    elif not row.get("captureConfirmed") or not row.get("renderConfirmed"):
        row["error"] = "unconfirmedAudio"
    elif not row["recognized"].strip() or not row["answer"].strip():
        row["error"] = "emptyText"
    elif row["finalLang"] != row["lang"]:
        row["error"] = "wrongTranscriptRoute"
    elif not all(row["worker"].get(stage) for stage in ("whisper", "qwen", "kitten")):
        row["error"] = "missingModelRequest"
    else:
        timeline = [
            row.get(k)
            for k in ("sttMs", "replyMs", "onsetMs", "lastActiveMs", "drainedMs")
        ]
        if not all(type(t) is int and t > 0 for t in timeline) or timeline != sorted(
            timeline
        ):
            row["error"] = "invalidTimeline"


async def exercise(browser, client, base, models, key, row, counts):
    stage = "stimulus"
    try:
        # Same local Mini graph as the response, different stock speaker. Keep
        # only a digest of the synthetic input, never a WAV or a session key.
        async with client.post(
            models + "/v1/audio/speech",
            json={
                "input": row["question"],
                "voice": row["inputVoice"],
                "response_format": "wav",
            },
            allow_redirects=False,
        ) as response:
            response.raise_for_status()
            wav = await response.read()
        pcm, rate = pcm_info(wav, 24000)
        row.update(
            sha256=hashlib.sha256(wav).hexdigest(), inputMs=round(500 * len(pcm) / rate)
        )
        counts.clear()  # Exclude synthesis of the input from the call evidence.
        stage = "browser"
        page = await browser.new_page()
        page.on("pageerror", lambda _: row.setdefault("error", "pageError"))
        try:
            await page.goto(base + "/healthz")
            row.update(
                await page.evaluate(
                    SCRIPT,
                    {
                        "key": key,
                        "lang": row["lang"],
                        "voice": row["voice"],
                        "clip": base64.b64encode(wav).decode("ascii"),
                    },
                )
            )
        finally:
            await page.close()
        stage = "proof"
        row["worker"] = dict(counts)
        verify(row)
    except Exception as exc:  # noqa: BLE001 - never expose arbitrary provider diagnostics
        # Playwright exceptions can include the page parameters. Never serialize
        # an exception message, trace, arbitrary event or request body.
        row["error"] = stage + "." + type(exc).__name__
        if stage == "stimulus" and isinstance(getattr(exc, "status", None), int):
            row["httpStatus"] = exc.status
    finally:
        if stage == "browser":
            row["worker"] = dict(counts)
        row["failed"] = "error" in row


async def run(report):
    # Load native modules only after selecting the local paths and thread count.
    from engine.inference import create
    from engine.server import app_for
    from tests.browser_expression import local

    key = secrets.token_urlsafe(34)
    counts = {}
    stages = {
        "/inference": "whisper",
        "/v1/chat/completions": "qwen",
        "/v1/audio/speech": "kitten",
    }

    @web.middleware
    async def audit(request, handler):
        response = await handler(request)
        stage = stages.get(request.path)
        if stage and response.status == 200:
            counts[stage] = counts.get(stage, 0) + 1
        return response

    def worker(_):
        app = create()
        app.middlewares.append(audit)
        return app

    def service(url):
        with patch.dict(os.environ, VOICE_ORIGINS=url):
            return app_for({"world": key}, ":memory:")

    async with local(worker) as models:
        os.environ.update(
            VOICE_STT_URL=models, VOICE_LLM_URL=models, VOICE_KOKORO_URL=models
        )
        async with (
            local(service) as base,
            ClientSession(timeout=ClientTimeout(total=40)) as client,
            async_playwright() as pw,
        ):
            browser = await pw.chromium.launch(
                executable_path=os.getenv("CHROMIUM_PATH"),
                args=[
                    "--autoplay-policy=no-user-gesture-required",
                    "--disable-dev-shm-usage",
                ],
            )
            report["browser"] = browser.version
            try:
                for row in report["runs"]:
                    row.pop("notAttempted")
                    try:
                        async with asyncio.timeout(115):
                            await exercise(
                                browser, client, base, models, key, row, counts
                            )
                    except TimeoutError:
                        row.update(failed=True, error="outerTimeout")
                    print(row["lang"], row.get("error", "rendered"), flush=True)
            finally:
                await browser.close()


def main(path):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("MODEL", "VOICE_", "WHISPER_"))
    }
    env.update(
        MODEL_DIR="models",
        MODEL_WARMUP="0",
        MODEL_THREADS="3",
        VOICE_WORLD_DIR=os.getenv("VOICE_WORLD_DIR", "models/world"),
        VOICE_WORLD="de,es",
        VOICE_WORLD_KITTEN="1",
        VOICE_SUPERTONIC="0",
        VOICE_KITTEN_FR="mini",
        VOICE_LAZY_KOKORO="1",
        VOICE_KOKORO_IDS=",".join(c[2] for c in CASES),
        VOICE_LOCAL="1",
        VOICE_KOKORO="1",
        VOICE_QWEN="1",
        VOICE_LLM_THREADS="6",
        VOICE_PARTIALS="0",
        VOICE_EARLY_STT="0",
        WHISPER_FILE="ggml-small-q5_1.bin",
        WHISPER_THREADS="6",
        WHISPER_AUDIO_CTX="512",
        OMP_NUM_THREADS="3",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )
    report = {
        "scope": "Two synthetic SDK calls on loopback. Real-time Web Audio. No model warmup. Shared serial worker.",
        "hardwareVerified": False,
        "semanticsVerified": False,
        "spokenLanguageVerified": False,
        "models": ["Whisper small Q5_1", "Qwen3 0.6B Q8_0", "KittenTTS 2 Mini"],
        "runs": [
            {
                "lang": lang,
                "inputVoice": source,
                "voice": voice,
                "question": text,
                "notAttempted": True,
                "failed": True,
            }
            for lang, source, voice, text in CASES
        ],
    }
    # Exclusive creation preserves any earlier evidence, even on a failed run.
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
        "w",
        encoding="utf-8",
    ) as out:
        try:
            with patch.dict(os.environ, env, clear=True):
                asyncio.run(run(report))
        except Exception as exc:  # noqa: BLE001 - never expose arbitrary provider diagnostics
            report["error"] = type(exc).__name__
        finally:
            json.dump(report, out, ensure_ascii=False, indent=2)
            out.write("\n")
    if "error" in report or any(r["failed"] for r in report["runs"]):
        raise SystemExit(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    main(parser.parse_args().report)
