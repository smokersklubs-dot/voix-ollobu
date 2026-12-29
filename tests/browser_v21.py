"""Offline UI regression for V21. Test tones and illustrative scores only."""

import json
import os
import shutil
from types import SimpleNamespace
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from scripts import atelier
from scripts.score_v18 import _summary
from tests.test_atelier import Atelier


def fixture_page(fixture, *, emotions=True):
    # Exercise the production bundler with synthetic scores, including exactly 800 ms.
    shutil.copyfile(atelier.ROOT / "docs/v16/rendu.json", fixture.bench)
    for source in (atelier.ROOT / "demo").glob("atelier*.*"):
        target = fixture.root / "demo" / source.name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(source, target)

    def profile(hits):
        rows = [({"onsetMs": 700 if i < hits else 800}, "correct") for i in range(10)]
        return dict(modelId="qwen3:1.7b", backend="cpu", fallback=None, note="private-note",
                    all=_summary(rows + [({"onsetMs": 650}, "correct")] * 10), llm=_summary(rows))

    report = dict(physical=False, semanticsVerified=False, routesPreserved=True,
                  allRendered=True, require95Met=False,
                  profiles={"temoin": profile(8), "candidat": profile(9)})
    path = fixture.root / "docs/v21/mesures/bilan.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report), encoding="utf-8")
    payload = json.loads(atelier.bundle(fixture.clips, fixture.bench))
    assert payload["v21"]["emotions"] == []
    assert "private-note" not in json.dumps(payload)
    pairs = [
        dict(voice=voice, style=style, text="La commande est prête.",
             neutral=payload["clips"][0]["audio"], expressive=payload["clips"][1]["audio"])
        for voice in ("ff_amelie", "fm_theo")
        for style in ("warm", "calm", "lively")
    ]
    pairs.append(dict(pairs[0], style="context-neutral", selectedStyle="neutral",
                      question="Mon paiement a échoué.", expressive=pairs[0]["neutral"]))
    stub = SimpleNamespace(comparisons=lambda: pairs)
    with patch.dict("sys.modules", {"scripts.emotions_v21": stub}):
        return atelier.portable(fixture.clips, root=fixture.root, with_emotions=emotions)


def check(browser, path, width):
    page = browser.new_page(viewport={"width": width, "height": 860})
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda r: errors.append("network") if r.url.startswith("http") else None)
    page.goto(path.as_uri())
    page.click("#v21Link")
    candidate = page.locator("#v21Cards .v21Card").last
    expect(candidate).to_contain_text("19 / 20")
    expect(candidate).to_contain_text("Objectif atteint")
    expect(page.locator("#v21Conclusion")).to_contain_text("Objectif global non atteint")
    page.click("#v21Qwen")
    expect(candidate).to_contain_text("9 / 10")
    expect(candidate).not_to_contain_text("Objectif atteint")
    page.click("#v21All")
    expect(candidate).to_contain_text("19 / 20")
    page.click("#emotionJump")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    audio = page.locator("#emotionAudio")
    status = page.locator("#emotionStatus")
    vote = page.locator('[data-choice="expressive"]')
    expect(vote).to_be_disabled()
    page.click("#emotionNeutral")
    expect(status).to_contain_text("Lecture en cours")
    page.click("#emotionExpressive")
    expect(page.locator("#emotionNeutral")).to_have_attribute("aria-pressed", "false")
    expect(status).to_contain_text("Lecture terminée")
    expect(vote).to_be_disabled()
    page.click("#emotionNeutral")
    expect(vote).to_be_enabled()
    vote.click()
    expect(vote).to_have_attribute("aria-pressed", "true")
    page.select_option("#emotionVoice", "fm_theo")
    expect(vote).to_be_disabled()
    expect(vote).to_have_attribute("aria-pressed", "false")
    page.click("#emotionNeutral")
    page.select_option("#emotionStyle", "calm")
    assert audio.evaluate("a=>a.paused && !a.hasAttribute('src')")
    page.select_option("#emotionVoice", "ff_amelie")
    expect(vote).to_be_disabled()
    page.select_option("#emotionStyle", "warm")
    expect(vote).to_have_attribute("aria-pressed", "true")
    page.select_option("#emotionStyle", "context-neutral")
    expect(page.locator("#emotionContext")).to_contain_text("Mon paiement")
    expect(page.locator("#emotionTakeLabel")).to_have_text("B · Neutre")
    expect(vote).to_be_disabled()
    page.select_option("#emotionStyle", "warm")
    expect(page.locator("#emotionContext")).to_be_hidden()
    expect(vote).to_have_attribute("aria-pressed", "true")
    page.click("#emotionReset")
    expect(vote).to_have_attribute("aria-pressed", "false")
    vote.click()
    page.click("#emotionExpressive")
    page.click(".rail [data-nav=home]")
    assert audio.evaluate("a=>a.paused && !a.hasAttribute('src')")
    page.reload()
    page.click("#v21Link")
    expect(vote).to_be_disabled()
    expect(vote).to_have_attribute("aria-pressed", "false")
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    fixture = Atelier()
    try:
        fixture.setUp()
        path = fixture.root / "v21.html"
        path.write_text(fixture_page(fixture), encoding="utf-8")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"),
                                         args=["--disable-dev-shm-usage"])
            for width in (360, 1440):
                check(browser, path, width)
            path.write_text(fixture_page(fixture, emotions=False), encoding="utf-8")
            page = browser.new_page()
            page.goto(path.as_uri())
            page.click("#v21Link")
            expect(page.locator("#emotionLab")).to_be_hidden()
            expect(page.locator("#emotionJump")).to_be_hidden()
            browser.close()
    finally:
        fixture.doCleanups()
    print("Atelier V21 vérifié à 360 et 1440 px, avec des signaux de test locaux.")
