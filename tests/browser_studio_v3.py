"""Diagnostic UI with the real MediaStream track, voice SDK, worker and export.

Use only the dedicated local test server with synthetic data. The test saves
profile preferences for the disposable browser-diagnostic companion.
"""

import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from browser_studio import synthetic_mic
from playwright.sync_api import expect, sync_playwright


def run():
    base = os.getenv("VOICE_TEST_URL", "http://127.0.0.1:8765")
    key = os.environ["VOICE_TEST_KEY"]
    if urlparse(base).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Serveur de test local requis.")
    lang = os.getenv("VOICE_TEST_LANG", "en")
    voice = os.getenv("VOICE_TEST_PAIR", "flite-slt,flite-rms").split(",")[0]
    errors, running = [], {}
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-audio-capture={synthetic_mic(folder)}%noloop",
            ],
        )
        context = browser.new_context(
            viewport={"width": 390, "height": 844}, permissions=["microphone"]
        )
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(base)
        expect(page.locator("#health")).to_have_attribute("data-online", "true")
        page.fill("#key", key)
        page.fill("#botId", "browser-diagnostic")
        page.check("#consent")
        page.select_option("#lang", lang)
        page.click("#catalog summary")
        expect(page.locator("#results li").nth(29)).to_be_attached()
        running["catalogCount"] = page.locator("#results li").count()
        assert running["catalogCount"] >= 30
        page.fill("#query", voice)
        expect(page.locator("#results li")).to_have_count(1)
        page.click("#results button")
        expect(page.locator("#voice")).to_have_value(voice)
        page.select_option("#profile", "bright")
        page.check("#analyze")
        expect(page.locator("#portrait")).to_have_attribute("data-evidence", "none")
        page.click("#start")
        expect(page.locator("#diagResult")).to_have_attribute(
            "data-status", "running", timeout=9000
        )
        expect(page.locator("#diagResult")).to_have_attribute(
            "data-status", "waiting", timeout=15000
        )
        expect(page.locator("#portrait")).to_have_attribute(
            "data-evidence", re.compile(r"^(energy|phoneme|acoustic)$"), timeout=60000
        )
        expect(page.locator("#diagResult")).to_have_attribute("data-status", "waiting")
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        expect(page.locator("#diagResult")).to_have_attribute(
            "data-status", "result", timeout=60000
        )
        expect(page.locator("#diagResult")).to_contain_text("dBFS")
        expect(page.locator("#portrait")).to_have_attribute("data-evidence", "none")
        running["releasedAfterPlayback"] = True
        page.click("#start")
        page.click("#review summary")
        expect(page.locator("#checks select[name=naturalness]")).to_have_value(
            "unverified"
        )
        with page.expect_download() as job:
            page.click("#export")
        path = Path(folder) / "report.json"
        job.value.save_as(path)
        raw = path.read_text()
        assert key not in raw and "browser-diagnostic" not in raw
        for line in page.locator(".words").all_text_contents():
            if len(line) > 10:
                assert line not in raw
        report = json.loads(raw)
        assert not report["hardwareVerified"] and all(
            v == "unverified" for v in report["review"].values()
        )
        assert report["animation"]["open"] > 0
        assert report["playback"]["drainedWithAck"] >= 1
        assert report["state"]["closed"] == 1
        running["animation"] = report["animation"]
        running["export"] = report["schema"]
        page.select_option("#profile", "auto")
        page.click("#load")
        expect(page.locator("#profile")).to_have_value("bright")
        page.fill("#botId", "different")
        expect(page.locator("#profile")).to_have_value("auto")
        expect(page.locator("#diagResult")).to_be_hidden()
        expect(page.locator("#export")).to_be_disabled()
        expect(page.locator("#analyze")).not_to_be_checked()
        page.set_viewport_size({"width": 320, "height": 700})
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        assert not errors, errors
        running["profileRestored"] = True
        browser.close()
        print(json.dumps(running))


if __name__ == "__main__":
    run()
