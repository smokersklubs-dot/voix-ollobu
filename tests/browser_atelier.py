"""Loopback studio and listening room. Synthetic tones only, no mic or model."""

import asyncio
import hashlib
import os
import re
import secrets
import socket
import wave
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect

from engine.server import app_for
from scripts.atelier import portable
from tests.test_atelier import Atelier


def longer_clips(fixture):
    # Leave enough playback time for observing the clock and pausing on CI.
    for row in fixture.index.values():
        path = fixture.clips / row["file"]
        with wave.open(str(path), "rb") as wav:
            samples = wav.readframes(wav.getnframes())
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(samples * 5)
        row["durationMs"] = 5000
        row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    fixture.write_index(fixture.index)


async def layout(page):
    assert await page.evaluate(
        "Math.max(document.body.scrollWidth, document.documentElement.scrollWidth) <= innerWidth"
    ), page.viewport_size


async def check_dialogue(page):
    if not Path("docs/v17/bilan.json").is_file():
        await expect(page.locator("#dialogue")).to_be_hidden()
        return
    await expect(page.locator("#dialogue")).to_be_visible()
    await expect(page.locator("#dialogueRows tr")).to_have_count(7)
    await expect(page.locator("#reference")).to_contain_text("V17")
    fast, total = map(int, (await page.locator("#fast").text_content()).split("/"))
    await expect(page.locator("#underBudget .under")).to_have_count(fast)
    await expect(page.locator("#underBudget span")).to_have_count(total)
    await expect(page.locator("#dialogueRows tr").nth(1).locator("td").last).to_have_text(
        await page.locator("#fast").text_content()
    )


async def check(browser, url, width):
    page = await browser.new_page(viewport={"width": width, "height": 844})
    page.set_default_timeout(10000)
    unexpected = []
    page.on("pageerror", lambda exc: unexpected.append(type(exc).__name__))
    page.on("websocket", lambda _: unexpected.append("WebSocket"))
    page.on(
        "request",
        lambda req: (
            unexpected.append("Accès protégé")
            if req.method != "GET" or "authorization" in req.headers
            else None
        ),
    )
    await page.expose_function("unexpectedMic", lambda: unexpected.append("Micro"))
    await page.add_init_script("""
        navigator.mediaDevices.getUserMedia = async () => {
          await window.unexpectedMic();
          throw new Error('Test sans micro');
        };
    """)
    response = await page.goto(url + "/atelier?noMic=1")
    assert (
        response.status == 200
        and "microphone=()" in response.headers["permissions-policy"]
    )
    voices = page.locator("#voices .voice")
    await expect(voices).to_have_count(4)
    await expect(page.locator("#voiceName")).to_have_text("Amélie")
    await expect(page.locator("#micState")).to_have_text("Micro fermé")
    await layout(page)
    for i, name in [(1, "Théo"), (2, "Heart"), (3, "Xiaobei"), (0, "Amélie")]:
        await voices.nth(i).click()
        await expect(page.locator("#voiceName")).to_have_text(name)
        await expect(voices.nth(i)).to_have_attribute("aria-pressed", "true")

    state = page.locator("#playerState")
    elapsed = page.locator("#elapsed")
    await expect(state).to_have_text("Lecture en cours")
    await expect(elapsed).to_have_text(re.compile(r"^0+:0[1-4]$"))
    running = await state.inner_text()
    await page.click("#play")
    await expect(state).to_have_text(re.compile("pause", re.IGNORECASE))
    assert running != await state.inner_text()
    await expect(page.locator("#error")).to_be_hidden()
    for tab in ("compare", "metrics", "plan", "live"):
        await page.click(f'.rail button[data-nav="{tab}"]')
        await expect(page.locator("#" + tab)).to_be_visible()
        if tab == "metrics":
            await check_dialogue(page)
        await layout(page)
    await expect(page.locator("#liveVoice")).to_have_value("ff_amelie")
    await page.select_option("#liveMode", "preview")
    await page.click("#openStudio")
    await expect(page.locator("#health")).to_have_attribute("data-online", "true")
    assert page.url == url + "/?noMic=1"
    await expect(page.locator("#key")).to_have_value("")
    await expect(page.locator("#consent")).not_to_be_checked()
    await expect(page.locator("#start")).to_be_disabled()
    await expect(page.locator('[data-mode="preview"]')).to_have_attribute(
        "aria-pressed", "true"
    )
    await expect(page.locator("#notice")).to_contain_text("indisponible")
    await expect(page.locator("#voice")).to_have_value("")
    await layout(page)
    await page.click("#atelierLink")
    await expect(voices).to_have_count(4)
    assert page.url == url + "/atelier?noMic=1"
    assert not unexpected, unexpected
    await page.close()


async def check_file(browser, path):
    page = await browser.new_page(viewport={"width": 360, "height": 760})
    problems = []
    page.on("pageerror", lambda exc: problems.append(type(exc).__name__))
    page.on(
        "request",
        lambda r: problems.append("network") if r.url.startswith("http") else None,
    )
    await page.goto(path.as_uri())
    await expect(page.locator("#voiceName")).to_have_text("Amélie")
    await page.click(".rail [data-nav=compare]")
    await page.click("#both")
    await expect(page.locator("#abStatus")).to_contain_text(
        "Fin de la lecture de Théo", timeout=25000
    )
    await page.click("#swap")
    await page.locator("#ab .outline").first.click()
    await expect(page.locator("#voiceName")).to_have_text("Théo")
    await page.click(".rail [data-nav=metrics]")
    await check_dialogue(page)
    await layout(page)
    await page.set_input_files("#importFile", Path("docs/v16/rendu.json").resolve())
    await expect(page.locator("#source")).to_have_text("Bilan importé")
    await expect(page.locator("#reference")).to_contain_text("Bilan importé")
    await page.set_input_files(
        "#importFile",
        {"name": "invalid.json", "mimeType": "application/json", "buffer": b"{}"},
    )
    await expect(page.locator("#importStatus")).to_contain_text("valide")
    await expect(page.locator("#source")).to_have_text("Bilan importé")
    await page.click("#resetData")
    await expect(page.locator("#source")).to_contain_text("V16")
    await check_dialogue(page)
    await page.click(".rail [data-nav=live]")
    await page.fill("#origin", "https://example.invalid/?key=forbidden")
    await page.click("#openStudio")
    await expect(page.locator("#liveStatus")).to_contain_text("refusée")
    await page.click(".rail [data-nav=plan]")
    await page.locator("#checklist input").first.check()
    async with page.expect_download() as downloaded:
        await page.click("#exportPlan")
    assert (await downloaded.value).suggested_filename == "Ollobu-recette-V16.json"
    assert not problems, problems
    await page.close()


async def run(clips):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        with patch.dict(
            os.environ,
            VOICE_ATELIER_DIR=str(clips),
            VOICE_ORIGINS=url,
            VOICE_KOKORO_URL="",
            VOICE_KITTEN_FR="0",
        ):
            runner = web.AppRunner(
                app_for({"bench": secrets.token_urlsafe(32)}, ":memory:"),
                access_log=None,
            )
            await runner.setup()
            try:
                await web.SockSite(runner, sock).start()
                async with async_playwright() as pw:
                    api = await pw.request.new_context(base_url=url)
                    assert (await api.get("/demo/atelier.html")).status == 404
                    assert (
                        await api.get(
                            "/atelier", headers={"X-Forwarded-For": "127.0.0.1"}
                        )
                    ).status == 404
                    await api.dispose()
                    browser = await pw.chromium.launch(
                        executable_path=os.getenv("CHROMIUM_PATH"),
                        args=["--disable-dev-shm-usage"],
                    )
                    for width in (390, 1440):
                        await check(browser, url, width)
                    target = clips.parent / "test-portable.html"
                    target.write_text(portable(clips), encoding="utf-8")
                    await check_file(browser, target)
                    await browser.close()
            finally:
                await runner.cleanup()


if __name__ == "__main__":
    fixture = Atelier()
    try:
        fixture.setUp()
        longer_clips(fixture)
        asyncio.run(run(fixture.clips))
    finally:
        fixture.doCleanups()
    print(
        "Atelier vérifié à 390 et 1440 px, lecture locale et retour du studio sans micro."
    )
