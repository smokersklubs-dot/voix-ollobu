"""Private CPU test. Live studio, local workers, real Chromium software playback."""

import asyncio
import json
import os
import secrets
from unittest.mock import patch

from playwright.async_api import async_playwright

from engine import world
from engine.inference import create
from engine.server import app_for
from tests.browser_expression import local

SCRIPT = """
async ({key,lang,voice,line}) => {
 const {VoiceClient}=await import('/sdk/voice.mjs');
 const gate=Promise.withResolvers(), rendered=new Set(),played=new Set();
 const timer=setTimeout(()=>gate.reject(new Error("No playback proof")),25000);
 let marks=0;
 const client=new VoiceClient({botId:"world",key,lang,voice,consent:true,mode:"preview",
 style:"warm",autoReconnect:false,onEvent(e){
   if (e.type==="rendered")rendered.add(e.id);
   if (e.type==="played")played.add(e.id);
   if (e.type==="phoneme" && e.predicted)marks++;
   if (['error','notice','listening','fallback','interrupted'].includes(e.type))
     gate.reject(new Error(e.key||e.type));
   if (e.type==='drained' && e.renderConfirmed)gate.resolve();
 }});
 try{
   await client.start();
   client.preview(line);
   await gate.promise;
   if(!played.size||played.size!==rendered.size||[...played].some(id=>!rendered.has(id)))
      throw new Error("Missing render");
   return {lang,voice,rendered:rendered.size,played:played.size,predictedMarks:marks};
 }finally{clearTimeout(timer);client.close()}
}
"""


async def main():
    key = secrets.token_urlsafe(34)

    def service(url):
        with patch.dict(os.environ, VOICE_ORIGINS=url):
            return app_for({"world": key}, ":memory:")

    with patch.dict(
        os.environ,
        VOICE_WORLD="all",
        VOICE_KITTEN_FR="all",
        VOICE_WORLD_KITTEN="1",
        VOICE_SUPERTONIC="1",
        VOICE_CREATIONS="1",
        VOICE_LOCAL="1",
        VOICE_KOKORO="1",
        VOICE_KOKORO_IDS="",
        VOICE_FR_NACRE="1",
        VOICE_KOKORO_MIX="1",
        VOICE_KOKORO_LANGS="fr,en,zh",
        VOICE_QWEN="0",
        MODEL_WARMUP="0",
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
                        errors = []
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        await page.goto(base + "/?noMic=1")
                        await page.locator("#lang option[value=ar]").wait_for(
                            state="attached"
                        )
                        await page.locator("[data-mode=call]").click()
                        assert await page.locator(
                            "#lang option[value=ar]"
                        ).is_disabled()
                        await page.locator("[data-mode=preview]").click()
                        langs = await page.locator("#lang option:enabled").evaluate_all(
                            "os=>os.map(o=>o.value)"
                        )
                        assert set(langs) - {"auto"} == set(world.LANGS), langs
                        results = []
                        for voice in [
                            "sf_st_ar_f1",
                            "kf_kit_de_lena",
                            "ff_seve",
                            "fm_silex",
                        ]:
                            lang = world.PROFILES[voice]["lang"]
                            await page.select_option("#lang", lang)
                            await page.select_option("#voice", voice, timeout=5000)
                            line = world.LANGS[lang][2]
                            results.append(
                                await page.evaluate(
                                    SCRIPT,
                                    {
                                        "key": key,
                                        "lang": lang,
                                        "voice": voice,
                                        "line": line,
                                    },
                                )
                            )
                        assert not errors, errors
                        print(
                            json.dumps(
                                {
                                    "chromium": browser.version,
                                    "hardwareVerified": False,
                                    "previewLanguages": len(set(langs) - {"auto"}),
                                    "previews": results,
                                },
                                indent=2,
                            )
                        )
                    finally:
                        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
