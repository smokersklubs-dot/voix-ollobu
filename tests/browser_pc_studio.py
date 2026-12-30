"""Exercise real studio controls and account boundaries without any GPU or mic."""

import asyncio
import os
import secrets
import socket
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect

from engine.server import app_for
from scripts.pc_agent import connection, link_pc, unlink_pc


async def main():
    key, second = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        with patch.dict(
            os.environ,
            VOICE_PC_AGENT="1",
            VOICE_PC_AUDIO="1",
            VOICE_ORIGINS=url,
            VOICE_LLM_URL="http://127.0.0.1:8766",
        ):
            runner = web.AppRunner(
                app_for({"first": key, "other": second}, ":memory:"), access_log=None
            )
        await runner.setup()
        try:
            await web.SockSite(runner, sock).start()
            async with async_playwright() as pw, connection() as service:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=["--disable-dev-shm-usage"],
                )
                page = await browser.new_page(viewport={"width": 390, "height": 820})
                errors = []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.set_default_timeout(5000)
                await page.goto(url)
                await page.fill("#key", key)
                await page.click("#pcPanel summary")
                await page.click("#pcPair")
                code = page.locator("#pcCode")
                await expect(code).to_be_visible()
                invitation = await code.text_content()
                link = await link_pc(service, url, invitation, "Bureau")
                await page.click("#pcRefresh")
                await expect(page.locator("#pcUse")).to_be_enabled()
                assert (
                    not await page.is_checked("#pcUse")
                    and not await code.text_content()
                )
                await expect(page.locator("#pcSound")).to_be_disabled()
                await page.check("#pcUse")
                await expect(page.locator("#pcSound")).to_be_enabled()
                await page.check("#pcSound")
                await page.fill("#key", second)
                await expect(page.locator("#pcUse")).to_be_hidden()
                await page.click("#pcRefresh")
                await expect(page.locator("#pcStatus")).to_contain_text("Aucun PC")
                await page.fill("#key", key)
                await page.click("#pcRefresh")
                await expect(page.locator("#pcStatus")).to_contain_text("Bureau")
                assert not await page.is_checked("#pcUse")
                assert not await page.is_checked("#pcSound")
                await page.click("#pcForget")
                await expect(page.locator("#pcStatus")).to_contain_text("Aucun PC")
                assert not await unlink_pc(service, link)
                assert not errors, errors
                await browser.close()
        finally:
            await runner.cleanup()
    print(
        "Association, changement de compte, consentement et révocation vérifiés dans Chromium."
    )


if __name__ == "__main__":
    asyncio.run(main())
