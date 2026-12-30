"""Two independent emulated devices, two declared routes. No physical assertions."""

import asyncio
import json
import subprocess

from playwright.async_api import expect

from tests.browser_telephones import SIGNAL, run


async def scenario(browser, profile, origin, code, sample, voice):
    ctx = await browser.new_context(**profile, ignore_https_errors=True)
    page = await ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(12000)
    try:
        await page.goto(origin + "/telephone")
        await expect(page.locator("#pairButton")).to_be_enabled()
        await page.fill("#pairCode", code)
        await page.click("#pairButton")
        await expect(page.locator("#pairGranted")).to_be_visible()
        await page.check("#consent")
        await page.select_option("#lang", "fr" if sample else "en")
        await page.select_option("#voice", voice)
        await page.click("#routePanel summary")
        await page.select_option("#routeDevice", "simulator")
        await page.evaluate(SIGNAL, sample)
        for key in ("speaker", "bluetooth"):
            await page.select_option("#routePath", key)
            await expect(page.locator("#routeUseful")).to_be_disabled()
            await expect(page.locator("#routeHeard")).to_be_disabled()
            await page.click("#start")
            await expect(page.locator("#signal")).to_have_text("Micro confirmé")
            await expect(page.locator("#routePath")).to_be_disabled()
            await page.evaluate("say()")
            await expect(page.locator("#routeUseful")).to_be_enabled(timeout=35000)
            await page.click("#routeUseful" if key == "speaker" else "#routeWrong")
            await expect(page.locator("#routeUseful")).to_be_disabled()
            await page.select_option(
                "#routeHeard", "pass" if key == "speaker" else "fail"
            )
            await page.click("#start")
            await expect(page.locator("#routePath")).to_be_enabled()
            assert await page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )
        await page.click("#revoke")
        await expect(page.locator("#pairStatus")).to_contain_text("révoqué")
        async with page.expect_download() as downloading:
            await page.click("#routeSave")
        routes = await (await downloading.value).path()
        raw = routes.read_text()
        assert all(
            word not in raw
            for word in (code, "Paris", "privée", origin, "test1", "test2", "Hello")
        )
        records = json.loads(raw)
        assert not records["hardwareVerified"] and records["automated"]
        assert records["speaker"]["heard"] == "pass"
        assert records["bluetooth"]["heard"] == "fail"
        review = await asyncio.to_thread(
            subprocess.run,
            ["node", "scripts/mobile_review.mjs", str(routes)],
            capture_output=True,
            check=False,
        )
        data = json.loads(review.stdout)
        assert review.returncode == 2 and "simulation" in data["blockers"]
        assert [x["count"] for x in data["rows"]] == [1, 1]
        assert [x["useful"] for x in data["rows"]] == [1, 0]
        assert [x["poor"] for x in data["rows"]] == [0, 1]
        assert "output-failed" in data["rows"][1]["reasons"]
        assert not errors, errors
        return data
    finally:
        await ctx.close()


if __name__ == "__main__":
    asyncio.run(run(scenario))
