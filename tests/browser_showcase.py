"""Exercise the actual local listening room, with optional V2 clips."""

import argparse
import json
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def verify(file, screenshot=None):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            ctx = browser.new_context(offline=True)
            page = ctx.new_page()
            errors, external = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "request",
                lambda r: (
                    external.append(r.url)
                    if r.url.startswith(("http:", "https:"))
                    else None
                ),
            )
            page.goto(file.resolve().as_uri())
            page.set_default_timeout(5000)
            assert page.locator(".voice").count() == 15
            for width in (320, 375, 720, 1280):
                page.set_viewport_size(dict(width=width, height=1000))
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                ), width
            if screenshot:
                page.screenshot(path=screenshot, full_page=True)

            def until(expression):
                deadline = time.monotonic() + 6
                while not page.evaluate(expression):
                    assert time.monotonic() < deadline, (
                        expression,
                        page.locator("#notice").inner_text(),
                    )
                    page.wait_for_timeout(30)

            playing = "!sound.paused && sound.currentTime > 0 && sound.duration > 0"
            for num, button in enumerate(page.locator(".profile").all()):
                button.click()
                until(playing + " && voice === clips[" + str(num) + "]")
            page.click("#play")
            assert page.evaluate("sound.paused")
            page.click('[data-set="atelier"]')
            page.click('[data-set="raw"]')
            page.click("#play")
            until(playing + " && sound.src===voice.samples.atelier.raw")
            page.click('[data-set="balanced"]')
            until(playing + " && sound.src===voice.samples.atelier.balanced")
            page.click('[data-set="expressive"]')
            until(playing + " && sound.src===voice.samples.atelier.expressive")
            until("sound.ended")
            # Check all media in this file, not just selected voices.
            total = page.evaluate("""async () => {
                let n=0;
                for (const clip of clips) for (const s of Object.values(clip.samples)) {
                    for (const url of [s.raw,s.balanced,s.expressive]) {
                        const a=new Audio();
                        const duration=await new Promise((ok,fail)=>{
                            a.oncanplay=()=>ok(a.duration); a.onerror=()=>fail('WAV');a.src=url;
                        });
                        if(Math.abs(duration-s.duration)>0.006)throw Error('durée');
                        n++;
                    }
                }
                return n;
            }""")
            assert total == 90
            page.set_viewport_size(dict(width=375, height=740))
            page.click('[data-set="female"]')
            assert page.locator(".profile").count() == 6
            page.locator(".heart").first.click()
            page.click('[data-set="male"]')
            assert page.locator(".profile").count() == 9
            page.locator(".heart").first.click()
            page.click('[data-set="fav"]')
            assert page.locator(".profile").count() == 2
            with page.expect_download() as save:
                page.click("#export")
            data = json.loads(save.value.path().read_bytes())
            assert [v["id"] for v in data["voices"]] == ["ff_amelie", "fm_theo"]
            world_count = page.evaluate("world.length")
            if world_count:
                assert page.locator("#lang option").count() == 7
                for index in range(world_count):
                    lang = page.evaluate("world[" + str(index) + "].lang")
                    page.select_option("#lang", lang)
                    page.select_option("#speaker", str(index))
                    page.click("#listen")
                    until(
                        playing
                        + " && old==='lab' && sound.src===world["
                        + str(index)
                        + "].audio"
                    )
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
            for b in page.locator("#older button").all():
                b.click()
                until(playing + " && old && sound.src===reference[old]")
            assert not page.locator("#notice").inner_text()
            assert not errors and not external, (errors, external)
            print(
                json.dumps(
                    dict(
                        browser=browser.version,
                        wav=total,
                        worldPlayed=world_count,
                        playedVoices=15,
                        oldClips=page.locator("#older button").count(),
                        exported=len(data["voices"]),
                        externalRequests=len(external),
                        minWidth=320,
                        hardware=False,
                    )
                )
            )
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--screenshot")
    args = parser.parse_args()
    verify(args.file, args.screenshot)
