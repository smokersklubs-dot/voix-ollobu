"""Private SDK flow on real loopback HTTP/WS with a synthetic, revocable session."""

import asyncio
import json
import os
import secrets
import socket
from contextlib import ExitStack
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright

from engine.server import app_for
from examples.private_sdk.broker import install_ticket_broker
from scripts.acceptance import launch

# No account identifier, long-lived key or cookie value is passed to the SDK.
PREVIEW = """async voice=>{
 const {VoiceClient,createTicketProvider}=await import('/sdk/index.mjs');
 const provider=createTicketProvider();
 const trace=[];
 let issued, resolve, reject, recordCode, closed;
 const disconnected=new Promise(ok=>{recordCode=ok});
 const play=new Promise((ok,no)=>{resolve=ok;reject=no});
 const client=new VoiceClient({botId:'atelier',mode:'preview',lang:voice==='flite-slt'?'en':'fr',
   voice,consent:true,getTicket:async(body,signal)=>{
     issued=await provider(body,signal);
     return issued;
   },onEvent(e){
     if (e.type==='level') return;
     trace.push(e.type);
     if (e.type==='error') recordCode(e.code);
     if (e.type==='error'||e.type==='notice') reject(new Error('preview rejected'));
     if (e.type==='drained') resolve();
   }});
 try {
   await client.start();
   client.preview(voice==='flite-slt'?'Shall we try the new voice?':'On reprend là où tu t’es arrêté ?');
   await play;
   await window.testLogout();
   closed=await disconnected;
   if(client.phase!=='closed') throw new Error('SDK still connected');
 } finally {client.close()}
 const replay=await new Promise((ok,no)=>{
   const ws=new WebSocket('ws://'+location.host+'/v1/voice/atelier');
   ws.onopen=()=>ws.send(JSON.stringify({type:'hello',sampleRate:16000,mode:'preview',ticket:issued}));
   ws.onmessage=()=>{ws.close();no(new Error('replay accepted'))};
   ws.onclose=e=>ok(e.code);
 });
 const revoked=await fetch('/api/voice/ticket',{method:'POST',
   headers:{'content-type':'application/json'},
   body:JSON.stringify({mode:'preview',botId:'atelier',consent:true})});
 return {voice,closed,replay,revoked:revoked.status,rendered:trace.filter(x=>x==='rendered').length,
   played:trace.filter(x=>x==='played').length, drained:trace.includes('drained'),
   mic:trace.includes('listening'),cookieHidden:!document.cookie};
}"""


async def main():
    key = secrets.token_urlsafe(32)
    opaque = secrets.token_urlsafe(32)
    enabled = True
    models = os.getenv("SDK_MODELS") == "1"
    with ExitStack() as stack:
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("VOICE_", "MODEL", "WHISPER_"))
        }
        env.update(VOICE_ORIGINS=url, VOICE_REQUIRE_SCOPE="1")
        if models:
            worker = "http://127.0.0.1:8795"
            with socket.socket() as test:
                test.bind(("127.0.0.1", 8795))
            env.update(
                MODELS_PORT="8795",
                MODELS_BIND="127.0.0.1",
                MODEL_THREADS="2",
                VOICE_KOKORO_URL=worker,
                VOICE_KOKORO_LANGS="fr",
                VOICE_KITTEN_FR="pico",
            )
            launch(stack, "engine.inference", env, worker + "/health")
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        app = app_for({"alpha": key}, ":memory:")

        async def authorize(request, bot, mode):
            if (
                not enabled
                or bot != "atelier"
                or mode != "preview"
                or request.cookies.get("test_session") != opaque
            ):
                return None
            return key

        revoke = install_ticket_broker(app, origin=url, engine=url, authorize=authorize)

        async def logout():
            nonlocal enabled
            enabled = False
            await revoke(key)

        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.SockSite(runner, sock).start()
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=["--autoplay-policy=no-user-gesture-required"],
                )
                try:
                    ctx = await browser.new_context()
                    await ctx.add_cookies(
                        [
                            dict(
                                name="test_session",
                                value=opaque,
                                url=url,
                                httpOnly=True,
                                sameSite="Strict",
                            )
                        ]
                    )
                    page = await ctx.new_page()
                    requests = []

                    def observe(req):
                        requests.append(
                            (req.url, req.headers.get("authorization"), req.post_data)
                        )

                    page.on("request", observe)
                    await page.expose_function("testLogout", logout)
                    await page.goto(url + "/?noMic=1")
                    async with asyncio.timeout(35):
                        observation = await page.evaluate(
                            PREVIEW, "fm_theo" if models else "flite-slt"
                        )
                    assert observation["closed"] == "4403"
                    assert not enabled and observation["cookieHidden"]
                    assert (
                        observation["replay"] == 4401 and observation["revoked"] == 403
                    )
                    assert observation["rendered"] == observation["played"] > 0
                    assert observation["drained"] and not observation["mic"]
                    assert (
                        len([r for r in requests if r[0] == url + "/api/voice/ticket"])
                        == 2
                    )
                    assert all(
                        not auth
                        and key not in target
                        and key not in (body or "")
                        and "/v1/tickets" not in target
                        for target, auth, body in requests
                    )
                    print(
                        json.dumps(
                            {
                                "chromium": browser.version,
                                "hardware": False,
                                **observation,
                            }
                        )
                    )
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
