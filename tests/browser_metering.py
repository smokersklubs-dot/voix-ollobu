"""Private SDK allowance checks on Chromium, loopback HTTP/WS and Flite."""

import asyncio
import json
import os
import secrets
import socket
import tempfile
from pathlib import Path
from unittest.mock import patch

from aiohttp import ClientSession, web
from playwright.async_api import async_playwright

from engine.server import app_for
from engine.workspace import Workspace
from examples.private_sdk.broker import install_ticket_broker
from tests.test_metering import START, plan

CASES = {
    "north": ("flite-slt", "The order is ready."),
    "south": ("flite-rms", "Your parcel is on its way."),
}
PREVIEW = """async ([voice,text]) => {
  const {VoiceClient,createTicketProvider}=await import('/sdk/index.mjs');
  const trace=[];
  let resolve,reject;
  const drained=new Promise((ok,no)=>{resolve=ok;reject=no});
  const client=new VoiceClient({botId:'desk',mode:'preview',lang:'en',voice,
    getTicket:createTicketProvider(),consent:true,onEvent(e){
      if(e.type==='error'||e.type==='notice')reject(new Error('Preview failed'));
      if(e.type==='drained')resolve();
      trace.push(e.type);
    }});
  try {
    await client.start();
    client.preview(text);
    await drained;
  } finally {client.close()}
  return {voice,rendered:trace.filter(x=>x==='rendered').length,
    played:trace.filter(x=>x==='played').length, drained:trace.includes('drained'),
    microphone:trace.includes('listening')};
}"""


async def main():
    keys = {tenant: secrets.token_urlsafe(32) for tenant in CASES}
    cookies = {tenant: secrets.token_urlsafe(32) for tenant in CASES}
    members = {
        name: {
            "tenant": name,
            "bot": "desk",
            "role": "operator",
            "order": "sample",
            "status": "packed",
            "plan": plan(
                monthly_sessions=1, monthly_preview_chars=len(line), modes=["preview"]
            ),
        }
        for name, (_, line) in CASES.items()
    }

    async def authorize(request, bot, mode):
        if (bot, mode) != ("desk", "preview"):
            return None
        return next(
            (keys[k] for k, v in cookies.items() if request.cookies.get("sid") == v),
            None,
        )

    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        db = str(Path(temp) / "usage.db")
        env = {k: v for k, v in os.environ.items() if not k.startswith("VOICE_")}
        env["VOICE_ORIGINS"] = url
        with patch.dict(os.environ, env, clear=True):
            app = app_for(keys, db, host=Workspace(members, clock=lambda: START))
            install_ticket_broker(app, origin=url, engine=url, authorize=authorize)
            runner = web.AppRunner(app, access_log=None)
            await runner.setup()
            await web.SockSite(runner, sock).start()
            try:
                async with async_playwright() as pw, ClientSession() as http:
                    browser = await pw.chromium.launch(
                        executable_path=os.getenv("CHROMIUM_PATH"),
                        args=["--autoplay-policy=no-user-gesture-required"],
                    )

                    async def exercise(key):
                        context = await browser.new_context()
                        try:
                            await context.add_cookies(
                                [
                                    {
                                        "name": "sid",
                                        "value": cookies[key],
                                        "url": url,
                                        "httpOnly": True,
                                        "sameSite": "Strict",
                                    }
                                ]
                            )
                            page = await context.new_page()
                            await page.goto(url + "/?noMic=1")
                            result = await page.evaluate(PREVIEW, CASES[key])
                            assert result["rendered"] == result["played"] > 0
                            assert result["drained"] and not result["microphone"]
                            result["nextTicket"] = await page.evaluate("""async () =>
                                (await fetch('/api/voice/ticket',{method:'POST',
                                headers:{'content-type':'application/json'},
                                body:JSON.stringify({botId:'desk',mode:'preview',consent:true})})).status""")
                            assert result["nextTicket"] == 429
                            async with http.get(
                                url + "/v1/usage/desk",
                                headers={"Authorization": "Bearer " + keys[key]},
                            ) as response:
                                assert response.status == 200
                                report = await response.json()
                            result["sessions"] = report["sessions"]["used"]
                            result["characters"] = report["previewCharacters"]["used"]
                            assert result["sessions"] == 1
                            assert result["characters"] == len(CASES[key][1])
                            return result
                        finally:
                            await context.close()

                    try:
                        async with asyncio.timeout(45):
                            results = await asyncio.gather(
                                *(exercise(key) for key in CASES)
                            )
                        print(
                            json.dumps(
                                {
                                    "chromium": browser.version,
                                    "hardware": False,
                                    "transport": "HTTP WS loopback",
                                    "syntheticText": True,
                                    "tenants": results,
                                },
                                indent=2,
                            )
                        )
                    finally:
                        await browser.close()
            finally:
                await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
