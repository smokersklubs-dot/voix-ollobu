"""Loopback A/B of delayed interruption over the real v1 socket and Web Audio.

CHROMIUM_PATH=/path/to/chromium python -m tests.browser_duplex_delay

Only the two user bursts are simulated in Web Audio. Transcription and dialogue
are fixtures. Real server VAD, local Flite synthesis, WebSocket, SDK and worklet.
No physical microphone, external endpoint, model download or persistent account.
"""
import asyncio
import json
import os
import secrets
import socket
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright

from engine.server import app_for


class Fixture:
    stt = llm = "fixture"

    def __init__(self):
        self.calls = 0

    async def transcribe(self, pcm, lang, preview=False):
        assert len(pcm) > 16000 and not preview
        self.calls += 1
        return ("Order one." if self.calls % 2 else "Order two."), lang

    async def answer(self, text, lang, history):
        if text == "Order one.":
            yield "Let me read you the details of this order and the full list of supplies."
        else:
            assert text == "Order two."
            yield "Ready."


ACK_DELAY_MS = 320
send = web.WebSocketResponse.send_json


async def delayed(socket, message, *args, **kwargs):
    if message["type"] != "barge_in":
        return await send(socket, message, *args, **kwargs)
    # Model buffered downlink text arriving on either side of the delayed
    # confirmation. Only this test process patches the transport.
    old = {"type": "reply", "turn": message["turn"] - 1}
    await asyncio.sleep(.120)
    await send(socket, {**old, "text": "late-before"})
    await asyncio.sleep((ACK_DELAY_MS - 120) / 1000)
    await send(socket, message, *args, **kwargs)
    await send(socket, {**old, "text": "late-after"})


SCENARIO = """
async ({key, localBargeIn}) => {
  const {VoiceClient} = await import('/sdk/voice.mjs');
  const mic = new AudioContext();
  const stream = mic.createMediaStreamDestination();
  navigator.mediaDevices.getUserMedia = async () => stream.stream;
  function burst(frequency) {
    const tone = mic.createOscillator(), gain = mic.createGain();
    tone.frequency.value = frequency;
    gain.gain.value = .15;
    tone.connect(gain).connect(stream);
    tone.start();
    tone.stop(mic.currentTime + .46);
  }
  const {promise,resolve,reject} = Promise.withResolvers();
  let firstTurn, onset, pause, cut, postOnsetPeak = 0, inject = false;
  let started = false, finals = 0, lateBefore = 0, lateAfter = 0;
  let firstOutputAfterCut = 0, secondPlayed = false, secondSignal = false;
  const fail = code => reject(new Error(code));
  const timeout = setTimeout(()=>fail('timeout'),20000);
  const client = new VoiceClient({
    key,botId:'duplex',consent:true,mode:'call',lang:'en',voice:'flite-slt',
    localBargeIn,autoReconnect:false,
    onEvent(e){
      const {type,turn,atMs:t} = e;
      if (type==='error'||type==='notice') fail(e.code||e.key);
      if (type==='listening'&&!started) {started=true;burst(220)}
      if (type==='final') ++finals;
      if (type==='signal') {
        if (firstTurn===undefined) {
          firstTurn=turn;
          setTimeout(()=>{inject=true;burst(310)},180);
        } else if (turn>firstTurn) secondSignal=true;
      }
      if (type==='level'&&e.source==='input'&&inject&&e.level>.04) onset??=t;
      if (type==='playbackPaused') pause??=t;
      if (type==='playbackResumed') fail('Unexpected release');
      if (type==='barge_in') cut=t;
      if (type==='reply'&&e.text==='late-before') ++lateBefore;
      if (type==='reply'&&e.text==='late-after') ++lateAfter;
      if (type==='level'&&e.source==='output'&&turn===firstTurn) {
        if (cut) ++firstOutputAfterCut;
        else if (onset && t-onset>=110) postOnsetPeak=Math.max(postOnsetPeak,e.level);
      }
      if (type==='played'&&cut&&turn>firstTurn) secondPlayed=true;
      if (type==='drained') {
        if (!onset||!cut||!secondSignal||!secondPlayed||!e.renderConfirmed) fail('No second playback');
        else resolve({localBargeIn,finals,secondPlayed,firstOutputAfterCut,lateBefore,lateAfter,
          pauseAfterFirstInputEventMs:pause ? Math.round(pause-onset):null,
          confirmationAfterFirstInputEventMs:Math.round(cut-onset),
          maxOutputRmsFrom110msToConfirmation:postOnsetPeak});
      }
    }
  });
  try {await mic.resume();await client.start();return await promise}
  finally {clearTimeout(timeout);client.close();await mic.close()}
}
"""


async def run():
    token = secrets.token_urlsafe(32)
    fixture = Fixture()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        config = {
            "VOICE_ORIGINS": url,
            "VOICE_PARTIALS": "0",
            "VOICE_EARLY_STT": "0",
        }
        with patch.dict(os.environ, config):
            app = app_for({"test": token}, ":memory:", fixture)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            await web.SockSite(runner, sock).start()
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=["--autoplay-policy=no-user-gesture-required"],
                )
                runs = []
                try:
                    with patch.object(web.WebSocketResponse, "send_json", delayed):
                        for enabled in (False, True):
                            page = await browser.new_page()
                            await page.goto(url + "/?noMic=1")
                            params = {"key": token, "localBargeIn": enabled}
                            runs.append(await page.evaluate(SCENARIO, params))
                            await page.close()
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()
    print(json.dumps({"chromium": browser.version, "ackDelayMs": ACK_DELAY_MS, "runs": runs}))
    baseline, guarded = runs
    for result in runs:
        assert result["finals"] == 2 and result["secondPlayed"]
        assert result["firstOutputAfterCut"] == result["lateAfter"] == 0
        assert result["confirmationAfterFirstInputEventMs"] >= ACK_DELAY_MS
    assert baseline["pauseAfterFirstInputEventMs"] is None
    assert baseline["lateBefore"] == 1 and guarded["lateBefore"] == 0
    assert baseline["maxOutputRmsFrom110msToConfirmation"] > 0
    assert guarded["maxOutputRmsFrom110msToConfirmation"] == 0
    assert 0 <= guarded["pauseAfterFirstInputEventMs"] < 110


if __name__ == "__main__":
    asyncio.run(run())
