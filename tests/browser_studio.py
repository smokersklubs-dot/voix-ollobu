"""E2E réel sur boucle locale, Chromium, micro WAV synthétique et sortie Web Audio.

Exécuter pour un compte de test dédié. Le test écrit les préférences du bot
browser-test et ne supprime aucune autre donnée du compte.

VOICE_TEST_KEY=... python tests/browser_studio.py
VOICE_TEST_URL par défaut http://127.0.0.1:8765
CHROMIUM_PATH facultatif, sinon navigateur installé via Playwright.
Autre paire ou langue avec un WAV de test synthétique local uniquement
VOICE_TEST_LANG=fr VOICE_TEST_PAIR=ff_siwis,espeak-fr-m VOICE_TEST_WAV=/tmp/bonjour.wav
VOICE_TEST_STYLE=neutral|warm|calm|lively
VOICE_TEST_OBSERVE_SYNTHETIC=1 imprime les textes affichés avant l’interruption.
Réserver cette option aux phrases publiques synthétiques des tests.
"""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright


def synthetic_mic(directory):
    wav = Path(directory) / "micro.wav"
    source = os.getenv("VOICE_TEST_WAV")
    if source:
        sample = Path(source).resolve(strict=True)
        if not sample.is_file() or sample.suffix.lower() != ".wav":
            raise ValueError("Échantillon WAV requis.")
        args = ["-protocol_whitelist", "file", "-f", "wav", "-i", str(sample)]
    else:
        args = ["-f", "lavfi", "-i", "flite=text='Hello there. How are you today?':voice=slt"]
    # Lead-in for the SDK handshake, then let the server observe the end of speech.
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", *args,
        "-af", "adelay=1500,apad=pad_dur=30", "-ar", "48000", "-ac", "1",
        "-c:a", "pcm_s16le", str(wav)
    ], check=True, timeout=15)
    return wav


def run():
    base = os.getenv("VOICE_TEST_URL", "http://127.0.0.1:8765")
    key = os.environ["VOICE_TEST_KEY"]
    origin = urlparse(base)
    if origin.hostname not in {"127.0.0.1", "localhost", "::1"} or not key:
        raise ValueError("Réserver cette recette à un compte de test sur la boucle locale.")
    lang = os.getenv("VOICE_TEST_LANG", "en")
    if lang != "en" and not os.getenv("VOICE_TEST_WAV"):
        raise ValueError("Fournir le WAV synthétique dans la langue choisie.")
    voice_a, voice_b = os.getenv("VOICE_TEST_PAIR", "flite-slt,flite-rms").split(",")
    assert voice_a != voice_b
    phrase = {"fr": "Bonjour, quelle belle journée.", "zh": "今天天气真好。",
              "en": "Today is a beautiful day."}[lang]
    style = os.getenv("VOICE_TEST_STYLE", "neutral")
    names = {"neutral": "Neutre", "warm": "Chaleureux", "calm": "Calme", "lively": "Dynamique"}
    failures, observations = [], {"lang": lang, "voices": [voice_a, voice_b], "style": style}
    with tempfile.TemporaryDirectory() as work, sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                  f"--use-file-for-fake-audio-capture={synthetic_mic(work)}%noloop"])
        observations["chromium"] = browser.version

        def open_studio(mic=False, width=1280):
            context = browser.new_context(viewport={"width": width, "height": 844})
            context.grant_permissions(["microphone"] if mic else [], origin=base)
            p = context.new_page()
            p.on("pageerror", lambda e: failures.append(str(e)))
            # Keep the actual HTTP origin. Fulfilling the page in a route handler
            # changes its address space in Chromium and can block the loopback WS.
            # The fake device is synthetic, Chromium still enforces the permission.
            response = p.goto(base if mic else base.rstrip("/") + "/?noMic=1")
            if not mic:
                assert "microphone=()" in response.headers["permissions-policy"]
            expect(p.locator("#health")).to_have_attribute("data-online", "true", timeout=12000)
            expect(p.locator("#start")).to_be_disabled()
            p.fill("#key", key)
            p.fill("#botId", "browser-test")
            expect(p.locator("#start")).to_be_disabled()
            p.check("#consent")
            p.select_option("#lang", lang)
            p.select_option("#voice", voice_a)
            p.select_option("#style", style)
            expect(p.locator("#styleDetail")).not_to_have_text("")
            expect(p.locator("#start")).to_be_enabled()
            assert p.evaluate("document.body.scrollWidth <= innerWidth")
            return p

        page = open_studio(width=390)
        expect(page.locator("#outLevel")).to_have_text("—")
        page.click("#start")
        expect(page.locator("#notice")).to_contain_text("refusé")
        expect(page.locator("#state")).to_have_text("Micro fermé")
        observations["denied"] = True

        # A/B must work without ever requiring microphone access.
        page.click('[data-mode="preview"]')
        expect(page.locator("#micChannel")).to_be_hidden()
        page.select_option("#voiceB", voice_b)
        page.fill("#phrase", phrase)
        for ix, button in enumerate(["#start", "#auditionB"], start=1):
            page.click(button)
            expect(page.locator("#state")).to_have_text("Lecture confirmée", timeout=15000)
            expect(page.locator("#notice")).to_be_hidden()
            for field in ("localMs", "firstAudioMs", "renderAckMs", "signalMs"):
                value = page.locator(f'tr[data-field="{field}"] td').nth(ix-1)
                expect(value).to_have_text(re.compile(r"^\d+ ms$"))
                observations[f"preview{ix}_{field}"] = int(value.inner_text().split()[0])
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        page.fill("#phrase", (phrase + " ") * 3)
        page.click("#start")
        expect(page.locator("#state")).to_have_text("Voix A", timeout=15000)
        expect(page.locator("#outLevel")).to_contain_text("dBFS")
        page.click("#start")
        expect(page.locator("#state")).to_have_text("Écoute comparative")
        expect(page.locator("#outLevel")).to_have_text("—")
        expect(page.locator("#start")).to_have_text("Écouter A")
        observations["previewStopped"] = True
        page.context.close()

        page = open_studio(mic=True)
        page.click("#start")
        expect(page.locator("#state")).to_have_text("À l’écoute", timeout=8000)
        expect(page.locator("#history p.reply")).not_to_have_count(0, timeout=40000)
        for field in ("sttMs", "firstTokenMs", "firstReplyMs", "firstAudioMs", "renderAckMs", "localMs", "signalMs", "inputToSignalMs"):
            value = page.locator(f'tr[data-field="{field}"] td').first
            expect(value).to_have_text(re.compile(r"^\d+ ms$"), timeout=15000)
            observations["call_" + field] = int(value.inner_text().split()[0])
        expect(page.locator("#notice")).to_be_hidden()
        expect(page.locator("#history .response-style").first).to_have_text(names[style])
        if os.getenv("VOICE_TEST_OBSERVE_SYNTHETIC") == "1":
            observations["syntheticDisplayed"] = {
                "transcript": page.locator("#history p:not(.reply) .words").all_text_contents(),
                "replyBeforeInterrupt": page.locator("#history p.reply .words").all_text_contents(),
            }
        multipart = os.getenv("VOICE_TEST_MULTIPART") == "1"
        if multipart:
            # The local fixture issues two replies for the same turn.
            expect(page.locator("#history p.reply .words")).to_have_text(
                "Hello! It's a beautiful day to try a new voice."
            )
        page.click("#interrupt")
        expect(page.locator("#cut")).to_have_text("Interruption confirmée")
        if multipart:
            expect(page.locator("#history p.reply")).to_have_count(1)
            expect(page.locator("#history p.reply[data-cut] .cut-label")).to_have_text(
                "Tour interrompu · lecture incomplète"
            )
            observations["multipartCut"] = True
        expect(page.locator("#outLevel")).to_have_text("—")
        page.click("#mute")
        expect(page.locator("#state")).to_have_text("Micro coupé")
        page.click("#mute")
        expect(page.locator("#state")).to_have_text("À l’écoute", timeout=8000)
        page.select_option("#voice", voice_b)
        for test_style in ("lively", "calm", "warm"):
            page.select_option("#style", test_style)
            expect(page.locator("#persona")).to_have_attribute("data-ack", "true")
            expect(page.locator("#style")).to_have_value(test_style)
        page.locator("#speed").press("ArrowUp")
        expect(page.locator("#voice")).to_have_value(voice_b)
        page.click("#start")
        page.select_option("#voice", voice_a)
        page.select_option("#style", "neutral")
        page.locator("#speed").press("ArrowDown")
        page.click("#load")
        expect(page.locator("#state")).to_have_text("Réglages chargés")
        expect(page.locator("#voice")).to_have_value(voice_b)
        expect(page.locator("#style")).to_have_value("warm")
        expect(page.locator("#speed")).to_have_value("1.05")
        observations["voiceSwitch"] = True
        page.context.close()

        page = open_studio(mic=True, width=390)
        page.click('[data-mode="dictation"]')
        expect(page.locator("#persona")).to_be_hidden()
        expect(page.locator("#outChannel")).to_be_hidden()
        page.fill("#draft", "Début modifié.")
        page.click("#start")
        expect(page.locator("#draft")).to_have_value(re.compile(r"^Début modifié\. .+"), timeout=40000)
        page.click("#start")
        page.fill("#draft", "Texte à relire.")
        page.click('[data-mode="call"]')
        expect(page.locator("#history p")).to_have_count(0)
        page.click('[data-mode="dictation"]')
        expect(page.locator("#draft")).to_have_value("Texte à relire.")
        page.fill("#botId", "autre")
        expect(page.locator("#draft")).to_have_value("")
        expect(page.locator("#consent")).not_to_be_checked()
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        observations["dictation"] = True
        page.context.close()
        browser.close()
        assert not failures, failures
    print(json.dumps(observations, ensure_ascii=False))


if __name__ == "__main__":
    run()
