"""VOIX-20. Chromium with a virtual microphone, real SDK, worklet and local WS.
OS events are injected where the browser has no physical device. No speech,
model, mobile hardware or acoustic timings are inferred from this test.
"""

import asyncio
import json
import os
import secrets
import socket

from aiohttp import web
from playwright.async_api import async_playwright

from engine.server import app_for
from tests.browser_studio_local import Fixtures


async def run(browser, url, key, profile):
    context = await browser.new_context(**profile)
    await context.grant_permissions(["microphone"], origin=url)
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    await page.goto(url)
    await page.evaluate("""async key => {
      const {VoiceClient}=await import('/sdk/voice.mjs');
      const {createDeviceCheck}=await import('/sdk/device-check.mjs');
      window.check=createDeviceCheck();
      const session=window.client = new VoiceClient({
        botId:'mobile-test',key,consent:true,lang:'en',voice:'flite-slt',
        onEvent:e=>check.handle(e)
      });
      window.report=()=>check.report();
      window.route=()=>navigator.mediaDevices.dispatchEvent(new Event('devicechange'));
      window.visibility=hidden=>{
        Object.defineProperty(document,'visibilityState',{
          configurable:true,value:hidden?'hidden':'visible'
        });
        document.dispatchEvent(new Event('visibilitychange'));
      };
      window.track=()=>session.stream.getAudioTracks()[0];
      await session.start();
    }""", key)

    async def wait(expression):
        async with asyncio.timeout(8):
            while not await page.evaluate(expression):
                await asyncio.sleep(.035)

    await wait("client.listening && report().capture.receipts===1")
    assert await page.evaluate("client.pauseWhenHidden")
    # Real Web Audio suspension and SDK auto-resume, no track or socket mocks.
    await page.evaluate("client.ctx.suspend()")
    await wait("client.listening && report().recovery.resumedCalls===1")
    await page.evaluate("route()")
    await wait("report().recovery.devices>=1")
    assert await page.evaluate("""() => {
      window.before=report().capture.frames;
      visibility(true);
      return !client.listening && !track().enabled && !client.ws;
    }""")
    await page.wait_for_timeout(175)
    assert await page.evaluate("report().capture.frames===before")
    await page.evaluate("visibility(false)")
    await wait("client.listening && report().recovery.resumedAfterBackground===1")
    # Exercise browser networking and its online/offline events on loopback.
    await context.set_offline(True)
    await wait("client.phase==='reconnecting' && !client.listening && !track().enabled")
    await context.set_offline(False)
    await wait("client.listening && report().recovery.resumedCalls===3")
    await page.evaluate("client.mute(true); visibility(true); visibility(false)")
    await wait("client.phase==='ready' && report().sessions.call===5")
    assert await page.evaluate("!client.listening && !track().enabled")
    await page.evaluate("client.mute(false)")
    await wait("client.listening && report().recovery.resumedAfterBackground===2")
    await page.evaluate("window.dispatchEvent(new Event('pagehide'))")
    await wait("client.phase==='closed' && track().readyState==='ended'")
    data = await page.evaluate("report()")
    assert not errors, errors
    assert data["state"]["errors"] == 0 and data["state"]["closed"] == 1
    assert data["recovery"]["resumedAfterNetwork"] == 1
    assert not data["hardwareVerified"] and data["review"]["physicalDevice"] == "unverified"
    assert key not in json.dumps(data)
    await context.close()
    return dict(captureReceipts=data["capture"]["receipts"], recovery=data["recovery"])


async def main():
    key = secrets.token_urlsafe(32)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        os.environ["VOICE_ORIGINS"] = url
        runner = web.AppRunner(
            app_for({"local-test": key}, ":memory:", Fixtures()), access_log=None
        )
        await runner.setup()
        try:
            await web.SockSite(runner, sock).start()
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
                )
                results = []
                for name in ("iPhone 13", "Pixel 7"):
                    profile = pw.devices[name].copy()
                    profile.pop("default_browser_type", None)
                    result = await run(browser, url, key, profile)
                    results.append(dict(
                        chromium=browser.version, emulated=name, hardware=False, **result
                    ))
                await browser.close()
                print(json.dumps(results, indent=2))
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
