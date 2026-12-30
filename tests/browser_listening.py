"""Offline smoke test on the standalone page produced by compare_intonation."""

import argparse
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def verify(page):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, executable_path=os.getenv("CHROMIUM_PATH")
        )
        p = browser.new_page(viewport={"width": 1024, "height": 845})
        errors = []
        p.on("pageerror", lambda err: errors.append(str(err)))

        # Browser wait_for_function uses eval, disabled by this offline page.
        def wait(expression, timeout):
            for _ in range(timeout // 50):
                if p.evaluate(expression):
                    return
                p.wait_for_timeout(50)
            raise AssertionError(expression)

        p.goto(page.resolve().as_uri())
        if p.evaluate("clips.some(clip=>clip.version==='v8')"):
            versions = ["V7", "V8"]
            intents = ["Choix", "Reprise", "Horaire", "Confirmation"]
        else:
            versions = ["V6", "V7"]
            intents = ["Féliciter", "Rassurer", "Questionner", "Hésiter"]
        for width in (1024, 390, 320):
            p.set_viewport_size({"width": width, "height": 844})
            assert p.evaluate("document.body.scrollWidth <= innerWidth")
        p.get_by_role("button", name="À l’aveugle").click()
        titles = p.locator(".playerHead b")
        assert titles.all_text_contents() == ["A", "B"]
        p.get_by_role("button", name="Révéler").click()
        assert sorted(x[-2:] for x in titles.all_text_contents()) == versions
        p.get_by_role("button", name="Mélanger").click()
        for voice in ["Amélie", "Théo"]:
            p.get_by_role("button", name=voice).click()
            for intent in intents:
                p.get_by_role("button", name=intent, exact=True).click()
                for idx in (0, 1):
                    p.locator(".play").nth(idx).click()
                    wait(
                        f"players[{idx}].currentTime>.06 && !players[{idx}].paused && players[{1 - idx}].paused",
                        timeout=3000,
                    )
                p.locator(".play").nth(1).click()
                wait("players.every(p=>p.paused)", timeout=2000)
        p.get_by_role("button", name=intents[0], exact=True).click()
        assert p.locator("#export").is_disabled()
        for i in [0, 1]:
            p.locator(".play").nth(i).click()
            wait(f"players[{i}].ended", timeout=6500)
        p.locator('[data-vote="0"]').click()
        with p.expect_download() as downloaded:
            p.locator("#export").click()
        result = json.loads(Path(downloaded.value.path()).read_text())
        assert result["format"] == "ollobu-preferences/1"
        assert len(result["votes"]) == 1
        vote = result["votes"][0]
        assert vote["blind"] and vote["preferred"].upper() in versions
        assert set(vote) == {"voice", "intention", "blind", "preferred"}
        p.locator("#clear").click()
        assert p.locator("#export").is_disabled()
        assert not errors, errors
        print(
            "16 WAV, lecture exclusive, comparaison à l’aveugle, vote et export vérifiés"
        )
        browser.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("page", type=Path)
    verify(cli.parse_args().page)
