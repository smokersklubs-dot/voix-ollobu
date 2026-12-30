"""Interleaved full-path latency, synthetic question, same hot CPU and fixed vocabulary."""

import asyncio
import base64
import hashlib
import json
import os
import secrets
import socket
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from aiohttp import web
from playwright.async_api import async_playwright

from engine.server import app_for
from engine.workspace import Workspace
from scripts.acceptance import launch, request

SCENARIO = """
async ({key,voice,clip,clips})=>{
 const {VoiceClient}=await import('/sdk/voice.mjs');
 const mic=new AudioContext(), stream=mic.createMediaStreamDestination();
 navigator.mediaDevices.getUserMedia=async()=>stream.stream;
 await mic.resume();
 const inputs=await Promise.all((clips||[clip]).map(c=>
   mic.decodeAudioData(Uint8Array.from(atob(c),x=>x.charCodeAt(0)).buffer)));
 const {promise,resolve,reject}=Promise.withResolvers();
 const rows=[];
 let started=false, end, result={}, events=[], timer;
 function play(){
   end=undefined; result={}; events=[];
   timer=setTimeout(()=>reject(new Error('time limit '+JSON.stringify(events))),22000);
   const source=mic.createBufferSource();
   source.buffer=inputs[rows.length];
   source.connect(stream);
   source.start(mic.currentTime+.25);
 }
 timer=setTimeout(()=>reject(new Error('no listening')),10000);
 const client=new VoiceClient({key,botId:'support',mode:'call',lang:'fr',consent:true,
  autoReconnect:false,voice,onEvent(e){
   const {type,atMs:t}=e;
   if(type!=='level')events.push(type);
   if(type==='notice'||type==='error') reject(new Error(e.key||e.code));
   if(type==='listening'&&!started){started=true;clearTimeout(timer);play()}
   if(type==='level'&&e.source==='input'&&e.level>=.008)end=t;
   if(!end)return;
   const elapsed=Math.round(t-end);
   if(type==='vad'&&!e.speaking)result.vadMs=elapsed;
   if(type==='final'){result.sttMs=elapsed;result.recognized=e.text}
   if(type==='reply'){result.firstClause??=e.text;if(e.source) result.source??=e.source;result.replyMs??=elapsed;result.answer=[result.answer,e.text].filter(Boolean).join(' ')}
   if(type==='signal')result.signalMs??=elapsed;
   if(type==='level'&&e.source==='output'&&e.level>=.015){
     result.onsetMs??=elapsed;
     result.lastActiveMs=elapsed;
   }
   if(type==='metrics'&&e.llmProfile) {
     result.llmProfile=e.llmProfile;
     result.llmBackend=e.llmBackend;
     result.llmFallback=e.llmFallback??null;
   }
   if(type==='metrics') for (const k of ['pauseMs','sttWorkMs','sttComputeMs','sttQueueMs','overlapMs','firstTokenMs','replyToAudioMs','audioAheadUsed']) {
     if(Number.isFinite(e[k]))result[k]=e[k];
   }
   if(type==='drained'){
    if(!e.renderConfirmed||!result.onsetMs||!result.sttMs) reject(new Error('playback unconfirmed'));
    else {
      clearTimeout(timer);
      rows.push({...result,drainedMs:elapsed,renderConfirmed:true,complete:e.complete===true});
      if(rows.length<inputs.length)play();
      else resolve(clips?rows:rows[0]);
    }
   }
  }});
 try{await client.start();return await promise}
 catch(error){
   if(!clips)throw error;
   if(rows.length<inputs.length)rows.push({...result,failed:true});
   while(rows.length<inputs.length)rows.push({failed:true,notAttempted:true});
   return rows;
 }
 finally{clearTimeout(timer);client.close();await mic.close()}
}
"""


async def main():
    key = secrets.token_urlsafe(32)
    worker = "http://127.0.0.1:8782"
    config = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("MODEL", "VOICE_", "WHISPER_"))
    }
    config.update(
        MODEL_WARMUP="1",
        WHISPER_THREADS="4",
        MODEL_THREADS="3",
        MODELS_PORT="8782",
        MODELS_BIND="127.0.0.1",
        VOICE_KITTEN_FR="pico",
        WHISPER_FR_SMALL="1",
        WHISPER_ADAPT="1",
        WHISPER_AUDIO_CTX="512",
        VOICE_STT_URL=worker,
        VOICE_KOKORO_URL=worker,
        VOICE_KOKORO_LANGS="fr",
        VOICE_WARM_STATUS="1",
        MODEL_DIR="models",
    )
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, config, clear=True))
        with socket.socket() as test:
            test.bind(("127.0.0.1", 8782))
        launch(stack, "engine.inference", config, worker + "/health")
        question = os.getenv("STATUS_QUESTION", "Où est ma commande ?")
        sample = request(
            worker + "/v1/audio/speech",
            {"input": question, "voice": "ff_siwis", "response_format": "wav"},
        )
        bench = {}
        for fast in (False, True):
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            os.environ["VOICE_ORIGINS"] = url
            members = {
                a: {
                    "tenant": a,
                    "bot": "support",
                    "order": "O1",
                    "role": "operator",
                    "status": status,
                }
                for a, status in (("alpha", "packed"), ("beta", "shipped"))
            }
            from examples.orders import OrderDesk

            orders = OrderDesk()
            stack.callback(orders.close)

            async def lookup(tenant, account, ref, db=orders.db):
                assert tenant == account and ref == "O1"
                return db.execute(
                    "SELECT status FROM orders WHERE owner=?", (account,)
                ).fetchone()[0]

            host = Workspace(members, short_reads=fast, lookup=lookup)
            app = app_for({"alpha": key, "beta": key + "B"}, ":memory:", host=host)
            runner = web.AppRunner(app, access_log=None)
            await runner.setup()
            await web.SockSite(runner, sock).start()
            bench[fast] = (url, runner)
        rows = []
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM_PATH"),
                    args=["--autoplay-policy=no-user-gesture-required"],
                )
                try:
                    if os.getenv("MISSION_TEST") == "1":
                        from tests.browser_mission import verify

                        await verify(browser, bench[True][0], key, worker)
                    for n in range(int(os.getenv("STATUS_PAIRS", "6"))):
                        beta = n % 2
                        voice = "fm_theo" if beta else "ff_amelie"
                        for fast in (True, False) if n % 4 in (1, 2) else (False, True):
                            page = await browser.new_page()
                            await page.goto(bench[fast][0] + "/?noMic=1")
                            params = {
                                "key": key + "B" if beta else key,
                                "voice": voice,
                                "clip": base64.b64encode(sample).decode(),
                            }
                            row = await page.evaluate(SCENARIO, params)
                            await page.close()
                            row.update(
                                pair=n + 1,
                                voice=voice,
                                short=fast,
                                correct=row["answer"]
                                == ("Expédiée." if beta else "Prête."),
                            )
                            print(json.dumps(row, ensure_ascii=False), flush=True)
                            rows.append(row)
                finally:
                    await browser.close()
        finally:
            for _, runner in bench.values():
                await runner.cleanup()
        data = {
            "browser": browser.version,
            "question": question,
            "inputVoice": "ff_siwis",
            "sha256": hashlib.sha256(sample).hexdigest(),
            "worker": "whisper.cpp small Q5_1 / base, KittenTTS 2 Pico",
            "input": "synthetic",
            "runs": rows,
        }
        if os.getenv("STATUS_REPORT"):
            Path(os.environ["STATUS_REPORT"]).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n"
            )
        assert all(r["correct"] for r in rows)


if __name__ == "__main__":
    asyncio.run(main())
