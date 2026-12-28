"""Studio consent, owner changes, feedback and rollback on real HTTP/WS.

Run with CHROMIUM_PATH=/path/to/chromium python -m tests.browser_learning.
By default the decoder is a fixture. VOICE_LEARN_REAL=1 loads local Whisper
and Siwis for the same flow, with no external API or private microphone.
"""

import asyncio
import json
import os
import secrets
import socket
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
from playwright.async_api import async_playwright, expect

from engine.audio import wav
from engine.server import app_for
from scripts.acceptance import launch
from scripts.learning_demo import BOT, PACKAGING, dictate, synthesize
from tests.browser_studio import synthetic_mic
from tests.test_service import AUDIO, QUIET, Stub


class Decoder(Stub):
    stt = "whisper.cpp"

    async def transcribe(self, pcm, lang, preview=False):
        return "Prépare la commande du pont.", lang


async def scenario(http, keys, sample, pictures, mic):
    auth = {"Authorization": "Bearer " + keys["a"]}
    errors, changes = [], []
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
            viewport={"width": 430, "height": 1024}, permissions=["microphone"]
        )
        page.set_default_timeout(6000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: (
                changes.append(r.post_data_json)
                if r.method == "POST" and "/v1/learning/" in r.url
                else None
            ),
        )
        await page.goto(str(http.make_url("/")))
        await expect(page.locator("#health")).to_have_attribute("data-online", "true")
        await page.fill("#key", keys["a"])
        await page.fill("#botId", BOT)
        await page.click('[data-mode="dictation"]')
        panel = page.locator("#learning")

        async def click(label, where=panel):
            await where.get_by_role("button", name=label, exact=True).click()
            await expect(panel).to_have_attribute("aria-busy", "false")

        async def screenshot(name):
            visible = await panel.inner_text()
            assert not any(key in visible for key in keys.values())
            assert await page.evaluate("document.body.scrollWidth <= innerWidth")
            if pictures:
                await panel.screenshot(path=pictures / f"{name}.png")

        await page.click("#openLearning")
        await expect(page.locator("#learningConsent")).not_to_be_checked()
        await expect(page.locator("#enableLearning")).to_be_disabled()
        await screenshot("01-consent")
        await page.check("#learningConsent")
        await click("Activer l’apprentissage")
        await expect(page.locator("#consent")).not_to_be_checked()
        for _ in range(3):
            result, oid = await dictate(http, auth, sample)
            assert oid and "du pont" in result["draft"].lower(), result
        await click("Actualiser")
        await expect(panel.locator(".learn-choice")).to_have_count(3)
        await screenshot("02-journal")
        for idx in range(3):
            item = panel.locator("article").nth(idx)
            await click("Satisfait" if idx else "Insatisfait", item)
            await item.locator(".learn-choice").click()
            await expect(item).to_contain_text("Correction signalée")
        await panel.locator('[data-view="ideas"]').click()
        correction = panel.locator("article").filter(has_text="Dupont")
        await expect(correction).to_contain_text("3 observations")
        for width in (320, 390, 812, 1280, 430):
            await page.set_viewport_size({"width": width, "height": 1024})
            assert await page.evaluate("document.body.scrollWidth <= innerWidth")
        await screenshot("03-propositions")
        await click("Refuser", panel.locator("article").filter(has_text="Lexique"))
        await click("Valider", correction)
        await expect(correction).to_have_attribute("data-phase", "accepted")
        await screenshot("04-accepte")
        result, _ = await dictate(http, auth, sample)
        assert "du pont" in result["draft"].lower(), result
        await click("Lancer l’essai", correction)
        await expect(correction).to_have_attribute("data-phase", "trial")
        await screenshot("05-essai")
        for _ in range(5):
            result, _ = await dictate(http, auth, sample)
            assert "Dupont" in result["draft"], result
        await click("Actualiser")
        await screenshot("06-mesures")
        await click("Garder", correction)
        await expect(correction).to_have_attribute("data-phase", "kept")
        await click("Revenir en arrière", correction)
        await expect(correction).to_have_attribute("data-phase", "rolled_back")
        result, _ = await dictate(http, auth, sample)
        assert "du pont" in result["draft"].lower(), result
        await (
            panel.locator("details")
            .filter(has_text="Décisions passées")
            .locator("summary")
            .click()
        )
        await screenshot("07-annulation")
        await click("Actualiser")
        await panel.locator('[data-view="report"]').click()
        await panel.locator('[data-view="monthly"]').click()
        await expect(panel.locator("dd").first).to_have_text("10")
        await screenshot("08-bilan")

        # Abort a legitimate but slow response after switching accounts.
        received, release = asyncio.Event(), asyncio.Event()

        async def delay(route):
            response = await route.fetch()
            received.set()
            await release.wait()
            await route.fulfill(response=response)

        path = "**/v1/learning/" + BOT
        await page.route(path, delay, times=1)
        await page.click("#learningRefresh")
        await asyncio.wait_for(received.wait(), 4)
        await page.fill("#key", keys["b"])
        release.set()
        await page.click("#openLearning")
        await expect(page.locator("#enableLearning")).to_be_disabled()
        await expect(panel.locator("article")).to_have_count(0)
        await page.fill("#key", keys["a"])
        await page.click("#openLearning")
        await expect(panel.locator("article").first).to_be_visible()
        await page.fill("#botId", "other")
        await expect(panel.locator("article")).to_have_count(0)
        await page.click("#openLearning")
        await expect(page.locator("#enableLearning")).to_be_disabled()
        await page.fill("#botId", BOT)
        await page.click("#openLearning")
        await page.click("#forgetLearning")
        await click("Tout effacer ici")
        await expect(page.locator("#enableLearning")).to_be_disabled()
        await expect(panel.locator("article")).to_have_count(0)
        # A fresh explicit opt-in plus synthetic mic exercises the browser
        # driver end-to-end. The draft must not be sent in feedback.
        await page.check("#learningConsent")
        await click("Activer l’apprentissage")
        await page.check("#consent")
        await page.select_option("#lang", "fr")
        await page.click("#start")
        await expect(panel.locator("article")).to_have_count(1, timeout=18000)
        assert await page.input_value("#draft")
        await expect(page.locator("#history p")).to_have_count(0)
        await page.click("#start")
        async with page.expect_response("**/v1/me/atelier?lang=fr") as pref:
            await page.click("#load")
        assert (await (await pref.value).json())["lang"] == "fr"
        await page.click("#forgetLearning")
        await click("Tout effacer ici")
        await expect(page.locator("#enableLearning")).to_be_disabled()
        assert await page.evaluate("localStorage.length + sessionStorage.length") == 0
        assert all(
            set(d) <= {"action", "id", "satisfied", "correction"} for d in changes
        )
        assert not errors, errors
        await browser.close()
        return [d["action"] for d in changes]


async def main():
    real = os.getenv("VOICE_LEARN_REAL") == "1"
    pictures = os.getenv("VOICE_LEARN_PICTURES")
    if pictures:
        pictures = Path(pictures)
        pictures.mkdir(parents=True, exist_ok=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("VOICE_", "MODEL", "WHISPER_"))
    }
    with ExitStack() as stack, patch.dict(os.environ, env, clear=True):
        if real:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = str(sock.getsockname()[1])
            worker = "http://127.0.0.1:" + port
            os.environ.update(
                MODELS_BIND="127.0.0.1",
                MODELS_PORT=port,
                MODEL_DIR="models",
                WHISPER_FR_SMALL="1",
                WHISPER_THREADS="3",
                WHISPER_ADAPT="1",
                WHISPER_AUDIO_CTX="512",
                MODEL_THREADS="3",
                MODEL_WARMUP="1",
                VOICE_KOKORO_URL=worker,
                VOICE_KOKORO_LANGS="fr",
                VOICE_STT_URL=worker,
                VOICE_PARTIALS="1",
                VOICE_REQUIRE_SCOPE="1",
                OMP_NUM_THREADS="3",
                OPENBLAS_NUM_THREADS="1",
                MKL_NUM_THREADS="1",
            )
            launch(stack, "engine.inference", dict(os.environ), worker + "/health")
            sample = synthesize(worker, PACKAGING)
        else:
            sample = QUIET * 5 + AUDIO * 30 + QUIET * 38
            os.environ.update(
                VOICE_KOKORO_URL="http://127.0.0.1:8766", VOICE_KOKORO_LANGS="fr"
            )
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        audio = folder / "draft.wav"
        audio.write_bytes(wav(sample))
        with patch.dict(os.environ, {"VOICE_TEST_WAV": str(audio)}):
            mic = synthetic_mic(folder)
        keys = {k: secrets.token_urlsafe(32) for k in ("a", "b")}
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        os.environ["VOICE_ORIGINS"] = "http://127.0.0.1:" + str(sock.getsockname()[1])
        app = app_for(keys, ":memory:", None if real else Decoder())
        server = TestServer(app, socket_factory=lambda *args: sock)
        async with TestClient(server) as http:
            actions = await scenario(http, keys, sample, pictures, mic)
    print(json.dumps({"whisper": real, "actions": actions}))


if __name__ == "__main__":
    asyncio.run(main())
