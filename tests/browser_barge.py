"""Inject two synthetic local WAVs via Web Audio, without access to a physical mic.

Run against a loopback-only test server with a disposable account.
VOICE_TEST_KEY=... VOICE_TEST_WAV=/tmp/fr.wav VOICE_TEST_OVERLAP=/tmp/fr2.wav \
    python tests/browser_barge.py
"""
import base64
import json
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


def synthetic_sample(var):
    source = Path(os.environ[var]).resolve(strict=True)
    if source.suffix.lower() != ".wav" or not source.is_file() or source.stat().st_size > 2_000_000:
        raise ValueError("Court WAV synthétique requis.")
    return base64.b64encode(source.read_bytes()).decode("ascii")


def run():
    base = os.getenv("VOICE_TEST_URL", "http://127.0.0.1:8765")
    if urlparse(base).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Serveur de test local requis.")
    settings = dict(
        key=os.environ["VOICE_TEST_KEY"],
        lang=os.getenv("VOICE_TEST_LANG", "fr"),
        voice=os.getenv("VOICE_TEST_PAIR", "ff_siwis").split(",")[0],
        samples=[synthetic_sample("VOICE_TEST_WAV"), synthetic_sample("VOICE_TEST_OVERLAP")],
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=["--autoplay-policy=no-user-gesture-required"])
        page = browser.new_page()
        page.goto(base)
        result = page.evaluate("""
        async ({key,lang,voice,samples}) => {
          const {VoiceClient} = await import('/sdk/voice.mjs');
          const input = new AudioContext();
          const source = input.createMediaStreamDestination();
          const sounds = await Promise.all(samples.map(s =>
            input.decodeAudioData(Uint8Array.from(atob(s),x=>x.charCodeAt(0)).buffer)));
          function speak(index) {
            const node = input.createBufferSource();
            node.buffer = sounds[index];
            node.connect(source);
            node.start();
          }
          // This page uses an injected test track. No permissions or real recording.
          navigator.mediaDevices.getUserMedia = async () => source.stream;
          const {promise,resolve,reject} = Promise.withResolvers();
          let started = false, firstTurn, firstRender, overlapping = false, onset, cut;
          let lastOutput, lateEvents = 0, secondRender = false, partials = 0;
          const finals = new Set();
          const timeout = setTimeout(()=>reject(Error("No second playback confirmation")),90000);
          const client = new VoiceClient({
            botId:'browser-barge', key, lang, voice, mode:'call', consent:true,
            autoReconnect:false,
            onEvent(e){
              const {type,turn,atMs} = e;
              if (type === 'notice' || type === 'error') reject(Error(e.key || e.code));
              if (type === 'listening' && !started) { started=true; speak(0); }
              if (type === 'partial') partials++;
              if (type === 'final') finals.add(turn);
              if (type === 'rendered' && firstTurn === undefined) {
                firstTurn = turn;
                firstRender = atMs;
                setTimeout(()=>{ overlapping = true; speak(1); },150);
              }
              if (type === 'level' && e.source === 'output' && turn === firstTurn) lastOutput = atMs;
              if (type === 'level' && e.source === 'input' && overlapping && !onset && e.level > .015)
                onset = atMs;
              if (type === 'barge_in') {
                if (!onset || !lastOutput) reject(Error("Interruption outside measured overlap"));
                cut = atMs;
              }
              if (cut && turn === firstTurn && ['level','rendered','reply','partial','final','played'].includes(type))
                lateEvents++;
              if (cut && type === 'rendered' && turn > firstTurn) secondRender = true;
              if (type === 'drained') {
                if (!cut || !secondRender || !e.renderConfirmed || finals.size !== 2 ||
                    lateEvents || lastOutput < onset) {
                  reject(Error("Unconfirmed overlap, stale event or missing second render"));
                } else resolve({
                  lang,voice,turns:finals.size,partials,lateEvents,
                  onsetAfterFirstRenderMs: Math.round(onset-firstRender),
                  lastOutputAfterOnsetMs: Math.round(lastOutput-onset),
                  bargeInAfterOnsetMs: Math.round(cut-onset),
                  secondTurnDrained:true
                });
              }
            }
          });
          try { await input.resume(); await client.start(); return await promise; }
          finally { clearTimeout(timeout); client.close(); await input.close(); }
        }
        """, settings)
        result["chromium"] = browser.version
        browser.close()
        print(json.dumps(result))


if __name__ == "__main__":
    run()
