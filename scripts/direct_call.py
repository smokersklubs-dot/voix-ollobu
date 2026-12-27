"""Synthetic, cancellable LFM call through the actual demo, engine and audio worklet."""

import asyncio
import base64
import json
import os
import secrets
from contextlib import ExitStack
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from scripts.direct import question
from scripts.acceptance import launch

URL = "http://127.0.0.1:8765"
MODEL = "http://127.0.0.1:8766"


def main():
    key = secrets.token_urlsafe(32)
    sample = base64.b64encode(asyncio.run(question())).decode()
    opts = dict(
        os.environ,
        MODELS_BIND="127.0.0.1",
        MODELS_PORT="8766",
        VOICE_DIRECT_DIR=os.environ["VOICE_DIRECT_DIR"],
        MODEL_WARMUP="0",
        VOICE_QWEN="0",
        VOICE_DB=":memory:",
        VOICE_BIND="127.0.0.1",
        VOICE_ORIGINS=URL,
        VOICE_KEYS_JSON=json.dumps({"bench": key}),
        VOICE_DIRECT_URL=MODEL,
        VOICE_STT_URL="",
        VOICE_KOKORO_URL="",
        VOICE_LLM_URL="",
    )
    with ExitStack() as stack:
        launch(stack, "engine.inference", opts, MODEL + "/health")
        launch(stack, "engine.server", opts, URL + "/healthz")
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=[
                "--autoplay-policy=no-user-gesture-required",
                "--use-fake-device-for-media-stream",
            ],
        )
        stack.callback(browser.close)
        page = browser.new_page()
        page.goto(URL)
        expect(page.locator("#health")).to_have_attribute("data-online", "true")
        page.fill("#key", key)
        page.fill("#botId", "direct-test")
        page.check("#consent")
        page.select_option("#lang", "en")
        page.check("#direct")
        expect(page.locator("#start")).to_be_enabled()
        page.evaluate(
            """async raw=>{
          const ctx = new AudioContext();
          await ctx.resume();
          const dest = ctx.createMediaStreamDestination();
          const data = await ctx.decodeAudioData(Uint8Array.from(atob(raw),c=>c.charCodeAt(0)).buffer);
          navigator.mediaDevices.getUserMedia = async () => dest.stream;
          window.ask=()=>{
            const audio=ctx.createBufferSource();
            audio.buffer=data;
            audio.connect(dest);
            audio.start();
          };
          const {VoiceClient}=await import('/sdk/voice.mjs');
          const emit=VoiceClient.prototype._event;
          window.trace=[];
          VoiceClient.prototype._event=function(e){
            if (['vad','signal','barge_in','partial','final','reply','error','notice','drained','ready'].includes(e.type)) {
              trace.push({type:e.type,ms:Math.round(performance.now()),turn:e.turn,
                          speaking:e.speaking,renderConfirmed:e.renderConfirmed,direct:e.direct});
            }
            return emit.call(this,e);
          };
        }""",
            sample,
        )

        def wait_event(expression, timeout=30000):
            for _ in range(timeout // 100):
                if page.evaluate(expression):
                    return
                page.wait_for_timeout(100)
            raise AssertionError(page.evaluate("trace"))

        page.click("#start")
        expect(page.locator("#state")).to_have_text("À l’écoute", timeout=6000)
        page.evaluate("ask()")
        wait_event("trace.some(e=>e.type==='vad' && e.speaking===false)")
        page.wait_for_timeout(1450)
        page.click("#interrupt")
        wait_event("trace.some(e=>e.type==='barge_in')")
        page.wait_for_timeout(400)
        page.evaluate("ask()")
        wait_event(
            "trace.some(e=>['drained','error','notice'].includes(e.type))",
            timeout=60000,
        )
        trace = page.evaluate("trace")
        page.click("#start")
        assert trace[0].get("direct") and trace[-1].get("renderConfirmed"), trace
        assert not any(
            e["type"] in ["partial", "reply", "final", "notice", "error"] for e in trace
        ), trace
        signals = [e for e in trace if e["type"] == "signal"]
        ends = [e for e in trace if e["type"] == "vad" and not e["speaking"]]
        assert (
            len(signals) == 1
            and len(ends) == 2
            and signals[0]["turn"] == ends[1]["turn"] > ends[0]["turn"]
        ), trace
        report = dict(
            chromium=browser.version,
            trace=trace,
            firstTurnCancelled=True,
            signalAfterVadMs=signals[0]["ms"] - ends[1]["ms"],
        )
        raw = json.dumps(report, indent=2)
        print(raw)
        Path("docs/v3/direct-call.json").write_text(raw + "\n")


if __name__ == "__main__":
    main()
