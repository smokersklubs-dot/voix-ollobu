"""Loopback studio and listening room. Synthetic tones only, no mic or model."""

import asyncio
import hashlib
import json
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


def quality_reports():
    medium = Path("docs/v18/bilan-medium.json")
    large = Path("docs/v18/bilan-large.json")
    if not (medium.is_file() and large.is_file()):
        return []
    first, second = (json.loads(f.read_text(encoding="utf-8")) for f in (medium, large))
    return [first["reference"], first["candidate"], second["candidate"]]


async def check_gpu_import(page):
    # Synthetic local diagnostic. Reuse the Windows format, never the user's files.
    from tests.test_v19_pc_report import fixture

    async def load(report):
        await page.set_input_files("#gpuFile", {
            "name": "gpu-test.json",
            "mimeType": "application/json",
            "buffer": json.dumps(report).encode("ascii"),
        })

    cards = page.locator("#gpuResults .gpuCard")
    status = page.locator("#gpuStatus")
    await load(fixture())
    await expect(cards).to_have_count(3)
    await expect(status).to_contain_text("1 / 3")
    await expect(cards.first.locator("dd").nth(2)).to_have_text("1 / 9")
    await expect(cards.last).to_contain_text("Modèle absent")
    await layout(page)
    await page.click("#gpuClear")
    await expect(cards).to_have_count(0)
    await load(fixture())
    await expect(cards).to_have_count(3)
    await load({"schema": "incorrect"})
    await expect(status).to_contain_text("incompatible")
    await expect(cards).to_have_count(0)
    await expect(page.locator("#gpuResults")).to_be_hidden()



async def check_tuning(page):
    path = Path("docs/v20/bilan.json")
    if not path.is_file():
        await expect(page.locator("#tuningLink")).to_be_hidden()
        return
    profiles = json.loads(path.read_text(encoding="utf-8"))["profiles"]
    await page.click("#tuningLink")
    lab = page.locator("#tuningLab")
    await expect(lab).to_be_in_viewport()
    await expect(lab).not_to_contain_text(re.compile("undefined|NaN"))
    rows = page.locator("#tuningRows tr")
    await expect(rows).to_have_count(len(profiles))
    await expect(rows.first.locator("th")).to_have_text("Témoin")
    for button, scope in (("tuningQwen", "llm"), ("tuningAll", "all")):
        toggle = page.locator("#" + button)
        await toggle.click()
        await expect(toggle).to_have_attribute("aria-pressed", "true")
        rendered = await rows.evaluate_all("""rows => rows.map(row =>
            [...row.querySelectorAll('td')].map(td =>
                (td.querySelector('strong') || td).textContent))""")
        expected = await page.evaluate("""groups => groups.map(group => {
            const count = n => group.attempts ? n+' / '+group.attempts : '—';
            const ms = n => n == null ? '—' : n.toLocaleString('fr-FR');
            return [count(group.correct), count(group.usefulBelow800),
                    ms(group.p50Ms), ms(group.p95Ms)];
        })""", [p[scope] for p in profiles.values()])
        assert sorted(rendered) == sorted(expected)
        await layout(page)
    await page.click("#gpuJump")
    await expect(page.locator("#gpuTitle")).to_be_in_viewport()
    await expect(page.locator("#gpuHelp p").first).to_contain_text("Diagnostic-GPU.cmd")
    await page.click(".rail [data-nav=home]")


async def check_latency(page):
    path = Path("docs/v19/bilan.json")
    lab = page.locator("#latencyLab")
    if not path.is_file():
        await expect(lab).to_be_hidden()
        return
    report = json.loads(path.read_text(encoding="utf-8"))
    await expect(lab).to_be_visible()
    await expect(lab).not_to_contain_text(re.compile("undefined|NaN"))
    await expect(lab.locator(".stage")).to_have_count(3)
    await expect(lab.locator(".stageTrack")).to_have_count(6)
    for button, scope in (("scopeQwen", "llm"), ("scopeAll", "all")):
        toggle = page.locator("#" + button)
        await toggle.click()
        await expect(toggle).to_have_attribute("aria-pressed", "true")
        for role, selector in (("reference", "#countBefore"), ("candidate", "#countAfter")):
            group = report[role][scope]
            expected = f"{group['usefulBelow800']} / {group['attempts']}" if group["attempts"] else "—"
            await expect(page.locator(selector)).to_have_text(expected)
        await layout(page)
    await expect(page.locator("#gapToTarget")).to_contain_text("39 sur 41")
    await page.click("#latencyMethod summary")
    await expect(page.locator("#latencyMethod p").last).to_be_visible()
    await page.click("#latencyMethod summary")



async def check_quality(page):
    rows = quality_reports()
    if not rows:
        await expect(page.locator("#quality")).to_be_hidden()
        return
    await expect(page.locator("#quality")).to_be_visible()
    await expect(page.locator("#quality .badge")).to_contain_text("95 %")
    cards = page.locator("#qualityGrid .qualityCard")
    await expect(cards).to_have_count(3)
    campaign = Path("docs/v18/campagne.json")
    if campaign.is_file():
        await expect(page.locator("#series")).to_be_visible()
        totals = json.loads(campaign.read_text(encoding="utf-8"))["models"]
        for name, count in (("repeat", 16), ("extra", 9), ("all", 41)):
            await page.select_option("#series", name)
            await expect(cards.first.locator(".line span")).to_contain_text(f"/ {count}")
        for i, model in enumerate(totals):
            row = model["all"]
            await expect(cards.nth(i).locator(".line span")).to_have_text(
                f"{row['usefulBelow800']} / 41"
            )
            llm = model["llm"]
            await expect(cards.nth(i).locator("dd").nth(1)).to_have_text(
                f"{llm['usefulBelow800']} / {llm['attempts']}"
            )
        await page.select_option("#series", "first")
    for i, row in enumerate(rows):
        card = cards.nth(i)
        total = row["all"]
        await expect(card.locator(".line span")).to_have_text(f"{total['usefulBelow800']} / 16")
        await expect(card.locator("dd").first).to_have_text(f"{total['correct']} / 16")
        if row["fallback"]:
            await expect(card).to_contain_text("Repli sur CPU")
        await expect(card).not_to_contain_text("undefined")


async def check_dialogue(page):
    await check_quality(page)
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
    await check_tuning(page)
    if Path("docs/v19/bilan.json").is_file():
        await page.click("#latencyLink")
        await check_latency(page)
        await page.click(".rail [data-nav=home]")
    else:
        await expect(page.locator("#latencyLink")).to_be_hidden()
    if quality_reports():
        await expect(page.locator("#modelsLink")).to_be_visible()
    else:
        await expect(page.locator("#modelsLink")).to_be_hidden()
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
            await check_gpu_import(page)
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


async def check_replays(page):
    await page.click("#replayLink")
    await expect(page.locator("#replayLab")).to_be_visible()
    await expect(page.locator("#replaySelect option")).to_have_count(16)
    await expect(page.locator("#replayCards .replayCard")).to_have_count(2)
    await expect(page.locator("#replayQuestion")).to_contain_text("capitale")
    buttons = page.locator(".replayPlay")
    await buttons.first.click()
    await expect(page.locator("#replayStatus")).to_contain_text("Lecture en cours")
    await buttons.last.click()
    await expect(page.locator("#replayStatus")).to_contain_text("Réponse directe")
    await expect(buttons.first).to_have_attribute("aria-pressed", "false")
    await expect(buttons.last).to_have_attribute("aria-pressed", "true")
    await page.select_option("#replaySelect", "3")
    await expect(page.locator("#replayQuestion")).to_contain_text("Misérables")
    assert await page.locator("#replayAudio").evaluate("a=>a.paused && !a.hasAttribute('src')")
    await buttons.first.click()
    await expect(page.locator("#replayStatus")).to_contain_text("Lecture en cours")
    await layout(page)
    await page.click(".rail [data-nav=home]")
    assert await page.locator("#replayAudio").evaluate("a=>a.paused && !a.hasAttribute('src')")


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
    await check_tuning(page)
    if Path("docs/v20/bilan.json").is_file():
        await check_replays(page)
    await page.click(".rail [data-nav=compare]")
    await page.click("#both")
    await expect(page.locator("#abStatus")).to_contain_text(
        "Fin de la lecture de Théo", timeout=25000
    )
    await page.click("#swap")
    await page.locator("#ab .outline").first.click()
    await expect(page.locator("#voiceName")).to_have_text("Théo")
    await page.click("#modelsLink" if quality_reports() else ".rail [data-nav=metrics]")
    await check_latency(page)
    await check_dialogue(page)
    await check_gpu_import(page)
    await layout(page)
    await page.set_input_files("#importFile", Path("docs/v16/rendu.json").resolve())
    await expect(page.locator("#source")).to_have_text("Bilan importé")
    await expect(page.locator("#reference")).to_contain_text("Bilan importé")
    await check_quality(page)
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
                    if Path("docs/v20/bilan.json").is_file():
                        from scripts.score_v20 import examples
                        from scripts.atelier_replays import render

                        # Only use the known test tones. No model or personal audio in CI.
                        def tone(voice, text):
                            return (clips / (voice + ".wav")).read_bytes()[44:]

                        samples = render(examples(Path("docs/v20")), tone)
                        with patch("scripts.atelier_replays.replays", return_value=samples):
                            target.write_text(portable(clips, with_replays=True), encoding="utf-8")
                    else:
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
