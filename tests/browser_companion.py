"""Local Web Audio graph, fixture transcription, FR/EN synthesis and isolated preferences."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright

from engine.providers import Providers
from engine.server import app_for


class Fixture(Providers):
    calls = 0

    async def transcribe(self, pcm, lang, preview=False):
        assert len(pcm) > 4000 and not preview
        self.calls += 1
        return "Bonjour.", "fr"


SCRIPT = """
async ({key,other}) => {
  const {VoiceClient}=await import('/sdk/voice.mjs');
  const {createCompanionDriver}=await import('/sdk/companion-driver.mjs');
  const {createDeviceCheck}=await import('/sdk/device-check.mjs');
  function assert(ok,message) { if (!ok) throw Error(message); }
  async function prefs(credential,bot='local-test') {
    const response=await fetch('/v1/me/'+bot,{headers:{Authorization:'Bearer '+credential}});
    assert(response.ok,'preferences');
    return response.json();
  }
  async function run(mode) {
    const isCall=mode==='call';
    const check=createDeviceCheck();
    let began=false,rendered=false,opened=false,heard=false,settled=false,receipt=false;
    let bad=false,lastFrameTime=-1;
    const completion=Promise.withResolvers();
    const driver=createCompanionDriver({
      botId:'local-test',profile:'calm',
      onFrame(f) {
        check.frame(f);
        if (f.state==='hearing' && receipt) heard=true;
        if (f.mouthOpen>0) {
          if (!rendered || !Number.isFinite(f.contextTime) || f.contextTime<lastFrameTime) bad=true;
          lastFrameTime=f.contextTime;
          opened=true;
        }
      }
    });
    const timer=setTimeout(()=>completion.reject(Error('Missing render receipt')),17000);
    const client=new VoiceClient({
      key,consent:true,botId:'local-test',mode,lang:isCall?'fr':'en',
      voice:isCall?'espeak-fr-f':'flite-slt',profile:isCall?'calm':'focused',
      onEvent(e){
        if (e.type==='ready') began=e.account==='test-A' && e.profile===(isCall?'calm':'focused');
        if (e.type==='rendered') rendered=true;
        if (e.type==='listening') receipt=true;
        if (e.type==='configured') {
          settled=e.profile==='bright';
          driver.setProfile(e.profile);
        }
        check.handle(e);
        driver.handle(e);
        if (e.type==='drained' && e.renderConfirmed) completion.resolve();
        if (e.type==='error' || e.type==='notice') completion.reject(Error('Service refused '+e.type));
      }
    });
    try {
      await client.start();
      assert(began,'Ticket account or profile');
      if (isCall) client.configure({profile:'bright'});
      else client.preview('A short voice test.');
      await completion.promise;
      assert(opened && !bad,'No render-backed mouth opening');
      assert(driver.current().mouthOpen===0,'Mouth still open');
      if (isCall) assert(settled && heard && driver.current().profile==='bright','Profile or speech states');
    } finally {clearTimeout(timer);client.close();driver.dispose();}
    const data=check.report();
    const raw=JSON.stringify(data);
    assert(![key,other,'test-A','local-test','Bonjour','short voice'].some(x=>raw.includes(x)),'Private field in report');
    assert(data.playback.signals>0 && data.playback.rendered===data.playback.played,'Missing output');
    if (isCall) assert(data.animation.phoneme>0,'Expected IPA from eSpeak worker');
    else assert(data.animation.energy>0 && data.animation.phoneme===0 && data.capture.frames===0,'Flite energy only');
    assert(data.animation.acoustic===0 && !data.hardwareVerified,'Unsupported evidence');
    return {animation:data.animation,playback:data.playback,receipts:data.capture.receipts,
      signalMs:data.timings[mode].webSignalMs.minMs};
  }
  const call=await run('call');
  assert((await prefs(key)).profile==='bright','Profile not saved');
  assert(!(await prefs(other)).profile && !(await prefs(key,'other-bot')).profile,'Profile escaped account or bot');
  const preview=await run('preview');
  assert((await prefs(key)).profile==='bright','Preview changed preference');
  return {call,preview};
}
"""


async def main():
    with socket.socket() as sock, tempfile.TemporaryDirectory() as work:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        keys = {"test-A": secrets.token_hex(24), "test-B": secrets.token_hex(24)}
        with patch.dict(os.environ, VOICE_ORIGINS=url, VOICE_STT_URL="",
                        VOICE_KOKORO_URL="", VOICE_LLM_URL="", VOICE_PARTIALS="0"):
            providers = Fixture()
            providers.stt = "fixture"
            runner = web.AppRunner(app_for(keys, ":memory:", providers), access_log=None)
            await runner.setup()
            site = web.SockSite(runner, sock)
            await site.start()
            try:
                mic = Path(work) / "in.wav"
                subprocess.run([
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "flite=text=We are testing the voice:voice=rms",
                    "-af", "adelay=1200,apad=pad_dur=6", "-ac", "1", "-ar", "48000", str(mic)
                ], check=True)
                async with async_playwright() as pw:
                    browser = await pw.chromium.launch(
                        executable_path=os.getenv("CHROMIUM_PATH"),
                        args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                              f"--use-file-for-fake-audio-capture={mic}%noloop",
                              "--autoplay-policy=no-user-gesture-required"],
                    )
                    page = await browser.new_page()
                    await page.goto(url + "/healthz")
                    result = await page.evaluate(SCRIPT, {"key": keys["test-A"], "other": keys["test-B"]})
                    assert providers.calls == 1
                    print(json.dumps({"chromium": browser.version, "stt": providers.stt, **result}))
                    await browser.close()
            finally:
                await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
