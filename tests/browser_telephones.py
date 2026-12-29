"""Private HTTPS loopback with two isolated Chromium cookie jars.

The laboratory certificate and synthetic audio are generated for this test only.
No physical telephone, trusted phone certificate or acoustic path is asserted.
"""

import asyncio
import base64
import json
import os
import socket
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright, expect

from engine.qwen_profiles import PROFILES, check_dialogue, selected
from scripts.acceptance import launch, request
from scripts.telephones import Pairing, configure, tls_config
from tests.browser_studio_local import Fixtures

SIGNAL = """async clip=>{
  const ctx=new AudioContext();
  await ctx.resume();
  navigator.mediaDevices.getUserMedia=async()=>{
    const target=ctx.createMediaStreamDestination();
    window.say=async()=>{
      if (clip) {
        const source=ctx.createBufferSource();
        source.buffer=await ctx.decodeAudioData(Uint8Array.from(atob(clip),c=>c.charCodeAt(0)).buffer);
        source.connect(target);
        source.start(ctx.currentTime+.2);
      } else {
        const tone=ctx.createOscillator(),gain=ctx.createGain();
        gain.gain.value=.15;
        tone.connect(gain).connect(target);
        tone.start(ctx.currentTime+.2);
        tone.stop(ctx.currentTime+.8);
      }
    };
    return target.stream;
  };
}"""


async def test_device(browser, profile, origin, code, sample, voice):
    # This exception applies only to the local, throwaway test certificate.
    ctx = await browser.new_context(**profile, ignore_https_errors=True)
    page = await ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(12000)
    try:
        await page.goto(origin + "/telephone")
        await expect(page.locator("#pairButton")).to_be_enabled()
        await expect(page.locator("#key")).not_to_be_visible()
        await expect(page.locator("#phoneReport")).not_to_be_visible()
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await page.fill("#pairCode", code)
        await page.click("#pairButton")
        await expect(page.locator("#pairGranted")).to_be_visible()
        await expect(page.locator("#key")).to_have_value("")
        await expect(page.locator("#phoneReport")).to_be_visible()
        await expect(page.locator("#copyPhoneReport")).to_be_disabled()
        assert not await page.evaluate("document.cookie")
        assert code not in page.url
        await page.check("#consent")
        await page.select_option("#lang", "fr" if sample else "en")
        await page.select_option("#voice", voice)
        await page.click("#routePanel summary")
        await page.select_option("#routeDevice", "simulator")
        await page.select_option("#routePath", "speaker")
        await expect(page.locator("#routeSave")).to_be_disabled()
        await expect(page.locator("#routeUseful")).to_be_disabled()
        await page.evaluate(SIGNAL, sample)
        await page.click("#start")
        await expect(page.locator("#signal")).to_have_text("Micro confirmé")
        await page.evaluate("say()")
        await expect(page.locator("#callTrace")).to_have_attribute(
            "data-state", "confirmed", timeout=35000
        )
        await expect(page.locator("#phoneCount")).to_have_text("1 tour mesuré")
        await expect(page.locator("#phoneMedian")).to_have_text("—")
        await expect(page.locator("#routePath")).to_be_disabled()
        await page.click("#routeUseful")
        await expect(page.locator("#routeUseful")).to_be_disabled()
        await page.select_option("#routeHeard", "pass")

        await page.click("#phoneDetails summary")
        await expect(page.locator("#phoneRest")).to_have_text("1")
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        await page.click("#phoneDetails summary")
        if sample:
            await expect(page.locator("#history")).to_contain_text("Paris")
        await page.click("#start")
        await page.click('button[data-mode="dictation"]')
        await page.click("#start")
        await expect(page.locator("#signal")).to_have_text("Micro confirmé")
        await page.evaluate("say()")
        await expect(page.locator("#draft")).not_to_have_value("", timeout=20000)
        await page.click("#start")
        await page.fill("#draft", "Édition privée.")
        await page.click("#revoke")
        await expect(page.locator("#pairStatus")).to_contain_text("révoqué")
        await expect(page.locator("#draft")).to_have_value("")
        await expect(page.locator("#start")).to_be_disabled()
        await expect(page.locator("#phoneReport")).to_be_visible()
        await expect(page.locator("#phoneCount")).to_have_text("1 tour mesuré")
        await expect(page.locator("#phoneDrafts")).to_have_text("1")
        await expect(page.locator("#copyPhoneReport")).to_be_enabled()
        revoked = not await ctx.cookies()
        assert revoked
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        async with page.expect_download() as downloading:
            await page.click("#export")
        file = await (await downloading.value).path()
        raw = file.read_text()
        assert all(
            word not in raw
            for word in (code, "Paris", "privée", origin, "test1", "test2", "Hello")
        )
        result = json.loads(raw)
        assert (
            not result["hardwareVerified"]
            and result["review"]["physicalDevice"] == "unverified"
        )
        assert result["sessions"]["call"] == 1 and result["sessions"]["dictation"] == 1
        assert (
            result["playback"]["drainedWithAck"] == 1
            and result["capture"]["drafts"] == 1
        )
        assert result["capture"]["receipts"] == 2
        onset = result["timings"]["call"]["onsetMs"]
        assert onset["count"] == 1 and onset["minMs"] == onset["maxMs"] > 0
        last = await page.locator("#phoneLast").inner_text()
        assert int("".join(c for c in last if c.isdigit())) == onset["minMs"]
        await expect(page.locator("#phoneFast")).to_have_text(
            "1 / 1" if onset["minMs"] < 800 else "0 / 1"
        )
        animation = result["animation"]
        await expect(page.locator("#phoneVisemes")).to_have_text(
            str(animation["distinctVisemes"])
        )
        assert animation["restAfterPlayback"] == 1
        assert 0 <= animation["distinctVisemes"] <= 8
        check = await asyncio.to_thread(
            subprocess.run,
            ["node", "tests/device-matrix.mjs", "--require-mobile", str(file)],
            capture_output=True,
            check=False,
        )
        excluded = check.returncode == 2 and json.loads(check.stdout)["excluded"] == 1
        assert excluded
        async with page.expect_download() as downloading:
            await page.click("#routeSave")
        routes = await (await downloading.value).path()
        raw = routes.read_text()
        assert all(
            word not in raw
            for word in (code, "Paris", "privée", origin, "test1", "test2", "Hello")
        )
        records = json.loads(raw)
        assert records["device"] == "simulator" and records["automated"]
        assert records["speaker"]["bins"] == [[onset["minMs"], 1, 1, 0]]
        assert records["speaker"]["observations"]["sessions"]["dictation"] == 0
        assert records["bluetooth"]["bins"] == []
        review = await asyncio.to_thread(
            subprocess.run,
            ["node", "scripts/mobile_review.mjs", str(routes)],
            capture_output=True,
            check=False,
        )
        assert (
            review.returncode == 2
            and "simulation" in json.loads(review.stdout)["blockers"]
        )
        assert not errors, errors
        return {
            "hardwareVerified": result["hardwareVerified"],
            "emulated": result["platform"],
            "voice": voice,
            "captureReceipts": result["capture"]["receipts"],
            "confirmedCalls": result["playback"]["drainedWithAck"],
            "onsetMs": onset["minMs"],
            "distinctVisemes": animation["distinctVisemes"],
            "restAfterPlayback": animation["restAfterPlayback"],
            "phonemeFrames": animation["phoneme"],
            "acousticFrames": animation["acoustic"],
            "drafts": result["capture"]["drafts"],
            "cookieRevoked": revoked,
            "reportExcludedFromHardware": excluded,
        }
    finally:
        await ctx.close()


async def run(scenario=test_device):
    real = os.getenv("TELEPHONE_MODELS") == "1"
    android = "Galaxy S24" if os.getenv("TELEPHONE_GALAXY") == "1" else "Pixel 7"
    dialogue = None
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ))
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        cert, key = folder / "lab.pem", folder / "lab.key"
        await asyncio.to_thread(
            subprocess.run,
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=localhost",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
                "-keyout",
                str(key),
                "-out",
                str(cert),
            ],
            capture_output=True,
            check=True,
        )
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        origin = f"https://127.0.0.1:{sock.getsockname()[1]}"
        configure(origin)
        os.environ["VOICE_PARTIALS"] = "0"
        sample = ""
        if real:
            worker = "http://127.0.0.1:8789"
            with socket.socket() as test:
                test.bind(("127.0.0.1", 8789))
            os.environ.update(
                VOICE_STT_URL=worker,
                VOICE_KOKORO_URL=worker,
                VOICE_LLM_URL=worker,
                MODEL_WARMUP="1",
                WHISPER_THREADS="3",
                MODEL_THREADS="3",
                MODELS_PORT="8789",
                MODELS_BIND="127.0.0.1",
                VOICE_KITTEN_FR="pico",
                WHISPER_FR_SMALL="1",
                WHISPER_ADAPT="1",
                WHISPER_AUDIO_CTX="512",
                VOICE_QWEN="1",
                MODEL_DIR="models",
            )
            launch(stack, "engine.inference", dict(os.environ), worker + "/health")
            health = json.loads(request(worker + "/health"))
            check_dialogue(health)
            dialogue = health["dialogue"]
            sample = base64.b64encode(
                request(
                    worker + "/v1/audio/speech",
                    {
                        "input": "Quelle est la capitale de la France ?",
                        "voice": "ff_siwis",
                        "response_format": "wav",
                    },
                )
            ).decode()
        else:
            os.environ.pop("VOICE_KOKORO_URL")
        lab = Pairing(origin)
        runner = web.AppRunner(lab.app(None if real else Fixtures()), access_log=None)
        await runner.setup()
        results = []
        try:
            await web.SockSite(
                runner, sock, ssl_context=tls_config("127.0.0.1", cert, key)
            ).start()
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=["--autoplay-policy=no-user-gesture-required"],
                )
                try:
                    for code, name, voice in zip(
                        list(lab.codes),
                        ["iPhone 13", android],
                        ["ff_amelie", "fm_theo"],
                        strict=True,
                    ):
                        profile = dict(pw.devices[name])
                        if name == "Pixel 7":
                            profile["viewport"] = {"width": 320, "height": 740}
                        row = await scenario(
                            browser,
                            profile,
                            origin,
                            code,
                            sample,
                            voice if real else "flite-slt",
                        )
                        results.append(
                            {
                                **row,
                                "profile": name,
                                "width": profile["viewport"]["width"],
                            }
                        )
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()
        print(
            json.dumps(
                {
                    "chromium": browser.version,
                    "tls": "localhost test certificate",
                    "physical": False,
                    "dialogue": dialogue,
                    "models": f"Whisper + {PROFILES[selected()].label} + Kitten Pico"
                    if real
                    else "fixture STT and dialogue + Flite",
                    "microphone": "synthetic",
                    "measurement": {
                        "clock": "SDK performance.now()",
                        "lastInputRmsAtLeast": 0.008,
                        "firstOutputRmsAtLeast": 0.015,
                        "acousticDelayMeasured": False,
                    },
                    "runs": results,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    asyncio.run(run())
