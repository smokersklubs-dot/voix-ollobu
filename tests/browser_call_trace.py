"""One real loopback call, using synthetic input + Flite and STT/LLM test doubles.

Run with CHROMIUM_PATH=/path/to/chromium python -m tests.browser_call_trace.
Trace timings from this regression test are not model benchmarks.
"""

import asyncio
import os
import re
import secrets
import socket
import tempfile
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright, expect

from tests.browser_studio import synthetic_mic
from tests.browser_studio_local import Fixtures, app_for


async def run(url, key, mic):
    errors = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-audio-capture={mic}%noloop",
            ],
        )
        page = await browser.new_page(
            viewport={"width": 1280, "height": 1100}, permissions=["microphone"]
        )
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(url)
        await expect(page.locator("#health")).to_have_attribute("data-online", "true")
        panel = page.locator("#callTrace")
        rows = panel.locator("li")
        await expect(rows).to_have_count(7)
        await expect(rows.first.locator("b")).to_have_text("—")
        await page.fill("#key", key)
        await page.check("#consent")
        await page.select_option("#lang", "en")
        await page.select_option("#voice", "flite-slt")
        await page.click("#start")
        await expect(panel).to_have_attribute("data-state", "confirmed", timeout=25000)
        await expect(rows.last.locator("b")).to_have_text("Confirmé")
        for i, field in enumerate(
            ("sttMs", "firstTokenMs", "firstReplyMs", "firstAudioMs", "localMs"), 1
        ):
            value = await rows.nth(i).locator("b").inner_text()
            assert re.fullmatch(r"\d+ ms", value), (field, value)
            assert (
                value
                == await page.locator(f'[data-field="{field}"] td').first.inner_text()
            )
        for attr, field in [("signal", "signalMs"), ("total", "inputToSignalMs")]:
            value = await panel.locator(f"[data-{attr}]").inner_text()
            assert re.fullmatch(r"\d+ ms", value)
            assert (
                value
                == await page.locator(f'[data-field="{field}"] td').first.inner_text()
            )
        await expect(
            page.locator('[data-field="replyToAudioMs"] td').first
        ).to_have_text(re.compile(r"^\d+ ms$"))
        assert key not in await panel.inner_text()
        for width in (1280, 390, 320):
            await page.set_viewport_size({"width": width, "height": 1040})
            assert await page.evaluate("document.body.scrollWidth <= innerWidth")
            if target := os.getenv("VOICE_TRACE_SCREENSHOTS"):
                await panel.screenshot(path=Path(target) / f"trace-fixture-{width}.png")
        await page.click("#callTrace summary")
        await expect(rows.last).to_be_hidden()
        await page.click("#callTrace summary")
        await page.click("#interrupt")
        await expect(panel.locator("summary")).to_contain_text("Interruption confirmée")
        await expect(rows.last.locator("b")).to_have_text("—")
        await page.click("#start")
        for mode in ("preview", "dictation"):
            await page.click(f'[data-mode="{mode}"]')
            await expect(panel).to_be_hidden()
        await page.click('[data-mode="call"]')
        await expect(rows.first.locator("b")).to_have_text("—")
        await expect(panel.locator("[data-total]")).to_have_text("—")
        # Exercise only the UI shortcut, with metadata served locally. Do not
        # initiate a preview with a model that the fixture has not installed.
        await page.click('[data-mode="preview"]')
        await expect(page.locator("#frenchPair")).to_be_hidden()

        async def sample_catalog(route):
            response = await route.fetch()
            data = await response.json()
            for code, gender in (("ff_amelie", "female"), ("fm_theo", "male")):
                data["voices"].append(
                    {
                        "id": code,
                        "name": code,
                        "gender": gender,
                        "provider": "kitten",
                        "available": True,
                        "lang": "fr",
                        "pack": "pico",
                    }
                )
            await route.fulfill(response=response, json=data)

        await page.route("**/v1/voices", sample_catalog)
        await page.reload()
        await expect(page.locator("#health")).to_have_attribute("data-online", "true")
        await page.click('[data-mode="preview"]')
        await page.select_option("#lang", "en")
        await page.click("#frenchPair")
        await expect(page.locator("#voice")).to_have_value("ff_amelie")
        await expect(page.locator("#voiceB")).to_have_value("fm_theo")
        await expect(page.locator("#lang")).to_have_value("fr")
        await expect(page.locator("#start")).to_be_disabled()
        await expect(page.locator("#auditionB")).to_be_disabled()
        assert await page.evaluate("document.body.scrollWidth <= innerWidth")
        assert not errors, errors
        await browser.close()


async def main():
    key = secrets.token_urlsafe(32)
    for k in list(os.environ):
        if k.startswith("VOICE_") and k != "VOICE_TRACE_SCREENSHOTS":
            del os.environ[k]
    with socket.socket() as sock, tempfile.TemporaryDirectory() as work:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        os.environ["VOICE_ORIGINS"] = url
        runner = web.AppRunner(
            app_for({"local-test": key}, ":memory:", Fixtures()), access_log=None
        )
        await runner.setup()
        try:
            await web.SockSite(runner, sock).start()
            await run(url, key, synthetic_mic(work))
        finally:
            await runner.cleanup()
    print(
        "7 étapes validées sur Chromium, STT/LLM simulés, voix Flite et rendu Web Audio."
    )


if __name__ == "__main__":
    asyncio.run(main())
