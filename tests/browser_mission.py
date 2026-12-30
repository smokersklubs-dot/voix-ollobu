"""Authenticated review, mission completion and consent on the real studio UI."""

import base64
import os

from playwright.async_api import expect

from scripts.acceptance import request


async def verify(browser, url, key, worker):
    page = await browser.new_page(viewport={"width": 390, "height": 850})
    await page.goto(url)
    await expect(page.locator("#health")).to_have_attribute("data-online", "true")
    await page.fill("#key", key)
    await page.fill("#botId", "support")
    await page.check("#consent")
    await page.select_option("#lang", "fr")
    await page.select_option("#voice", "ff_amelie")
    await page.click("#desk summary")
    await page.click('[data-action="remember"]')
    await expect(page.locator("#deskList")).to_contain_text("Mémoire activée")
    await page.evaluate("""async()=>{
      const ctx=new AudioContext(), target=ctx.createMediaStreamDestination();
      navigator.mediaDevices.getUserMedia=async()=>target.stream;
      await ctx.resume();
      window.speak=async clip=>{
       const b=ctx.createBufferSource();
       b.buffer=await ctx.decodeAudioData(Uint8Array.from(atob(clip),c=>c.charCodeAt(0)).buffer);
       b.connect(target);
       b.start(ctx.currentTime+.3);
      }
    }""")
    await page.click("#start")
    await expect(page.get_by_text("À l’écoute", exact=True).first).to_be_visible(
        timeout=9000
    )
    try:
        for question, proof in (
            ("Où est ma commande ?", "Reprise disponible"),
            ("Prépare un rappel.", "À confirmer"),
        ):
            pcm = request(
                worker + "/v1/audio/speech",
                {"input": question, "voice": "ff_siwis", "response_format": "wav"},
            )
            await page.evaluate(
                "clip=>window.speak(clip)", base64.b64encode(pcm).decode()
            )
            await expect(page.locator("#deskList")).to_contain_text(
                proof, timeout=24000
            )
        await page.click("#start")
        await expect(page.locator("#deskList")).not_to_contain_text("Tâche ouverte")
        await page.click('[data-action="approve"]')
        await expect(page.locator("#deskList")).to_contain_text("Tâche ouverte")
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if os.getenv("MISSION_SCREEN"):
            await page.locator("#desk").screenshot(path=os.environ["MISSION_SCREEN"])
        await page.click('[data-action="complete"]')
        await expect(page.locator("#deskList")).to_contain_text("Terminée")
        await page.click('[data-action="forget"]')
        await expect(page.locator('[data-action="remember"]')).to_be_visible()
        await page.fill("#key", "")
        await expect(page.locator("#deskList")).to_be_empty()
        print(
            "mission-audio-ok: 2 voiced turns, rendered, review, approve, complete, forget, clear",
            flush=True,
        )
    finally:
        if await page.locator("#key").input_value():
            print(
                (await page.inner_text("#history"))[:220],
                (await page.inner_text("#deskList"))[:280],
            )
        await page.close()
