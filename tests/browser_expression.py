"""Private Kitten Pico → WebSocket → Chromium render, secondary mobile checks elsewhere."""

import asyncio
import json
import os
import secrets
import socket
from contextlib import asynccontextmanager
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright

from engine.inference import create
from engine.server import app_for

SCRIPT = """
async key => {
  const {VoiceClient}=await import('/sdk/voice.mjs');
  const {createCompanionDriver}=await import('/sdk/companion-driver.mjs');
  async function run(voice,cut) {
    const done=Promise.withResolvers(), rendered=new Set(), played=new Set();
    const timer=setTimeout(()=>done.reject(Error('No playback proof')),18000);
    let interrupted=false, sent=false, motion=0, last=-1, accents=0, bad=false, hints=0, marks=0;
    const poses=new Set();
    const gesture=cut?'celebrate':'question';
    const driver=createCompanionDriver({botId:voice,profile:'gentle',reducedMotion:false,onFrame(f) {
      if (f.predicted) {
        ++hints;
        poses.add(f.viseme);
        if (f.evidence!=='phoneme'||!f.viseme||!rendered.has(f.id)||f.level<=.018||interrupted) bad=true;
      }
      if (!f.mouthOpen) return;
      if (interrupted || !rendered.has(f.id) || !Number.isFinite(f.contextTime) ||
          f.contextTime<last || (!f.predicted && (f.evidence!=='energy' || f.viseme!==null)) ||
          f.gesture!==gesture) bad=true;
      if (f.accent>.05) accents++;
      last=f.contextTime;
      motion++;
    }});
    const client=new VoiceClient({botId:voice,voice,key,consent:true,lang:'fr',mode:'preview',
        style:cut?'lively':'warm', onEvent(e){
      if (e.type==='rendered') rendered.add(e.id);
      if (e.type==='played') played.add(e.id);
      if (e.type==='phoneme') {
        if (!e.predicted || !rendered.has(e.id) || e.endMs<=e.positionMs || interrupted) bad=true;
        ++marks;
      }
      driver.handle(e);
      if (e.type==='notice'||e.type==='error'||e.type==='listening') done.reject(Error(e.type));
      if (e.type==='interrupted') interrupted=true;
      if (cut && e.type==='level' && motion>=9 && accents && !sent) {
        sent=true;
        client.interrupt();
        if (driver.current().mouthOpen || driver.current().browLift) bad=true;
      }
      if (e.type==='barge_in' && interrupted) setTimeout(()=>done.resolve(),350);
      if (!cut && e.type==='drained' && e.renderConfirmed) done.resolve();
    }});
    try {
      await client.start();
      client.preview(cut?'Bravo, tu as réussi du premier coup !':'Tu veux que je te montre les deux versions ?');
      await done.promise;
      if (bad || !motion || !accents || driver.current().mouthOpen || interrupted!==cut ||
          (!cut && (rendered.size!==played.size || hints<4 || !marks || poses.size<3))) throw Error('Motion and rendered sound disagree');
      return {voice,gesture,interrupted,rendered:rendered.size,played:played.size,motion,accents,hints,marks,poses:[...poses]};
    } finally {clearTimeout(timer);client.close();driver.dispose();}
  }
  const results=[];
  for(const voice of ['ff_amelie','fm_theo']) for(const cut of [true,false]) results.push(await run(voice,cut));
  return results;
}
"""


@asynccontextmanager
async def local(factory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        runner = web.AppRunner(factory(url), access_log=None)
        await runner.setup()
        try:
            await web.SockSite(runner, sock).start()
            yield url
        finally:
            await runner.cleanup()


async def main():
    key = secrets.token_hex(24)

    def service(url):
        with patch.dict(os.environ, VOICE_ORIGINS=url):
            return app_for({"expression": key}, ":memory:")

    with patch.dict(
        os.environ,
        VOICE_KITTEN_FR="pico",
        MODEL_WARMUP="0",
        VOICE_LOCAL="1",
        VOICE_KOKORO="1",
        VOICE_KOKORO_IDS="",
        VOICE_KOKORO_LANGS="fr",
    ):
        async with local(lambda _: create()) as models:
            with patch.dict(os.environ, VOICE_KOKORO_URL=models):
                async with local(service) as base, async_playwright() as pw:
                    browser = await pw.chromium.launch(
                        executable_path=os.getenv("CHROMIUM_PATH"),
                        args=["--autoplay-policy=no-user-gesture-required"],
                    )
                    try:
                        page = await browser.new_page()
                        await page.goto(base + "/healthz")
                        result = await page.evaluate(SCRIPT, key)
                        print(
                            json.dumps(
                                {
                                    "chromium": browser.version,
                                    "hardwareVerified": False,
                                    "previews": result,
                                }
                            )
                        )
                    finally:
                        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
