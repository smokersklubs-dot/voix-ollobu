"""Exercise the actual SDK in two isolated browser contexts. No real microphone."""

import asyncio
import base64
import os

from playwright.async_api import async_playwright

RUN = """
async ({ticket,sample}) => {
  const {VoiceClient} = await import('/sdk/voice.mjs');
  const input = new AudioContext();
  const stream = input.createMediaStreamDestination();
  navigator.mediaDevices.getUserMedia = async () => stream.stream;
  const source = input.createBufferSource();
  source.buffer = await input.decodeAudioData(Uint8Array.from(atob(sample), x=>x.charCodeAt(0)).buffer);
  source.connect(stream);
  const {promise,resolve,reject} = Promise.withResolvers();
  let started=false,lastInput,end,final,reply,render,signal,played=0,stt,answer;
  const fail = code => reject(new Error(code));
  const timeout=setTimeout(()=>fail("timeout"),45000);
  const client = new VoiceClient({
    botId:'support', consent:true, mode:'call', lang:'fr', voice:'ff_siwis',
    autoReconnect:false,
    getTicket: async body => {
      if(body.mode!=='call' || body.botId!=='support') throw new Error('Bad scope');
      return ticket;
    },
    onEvent(e){
      const t=e.atMs;
      if(e.type==='notice'||e.type==='error') fail(e.key || e.code);
      if(e.type==='listening'&&!started){started=true;source.start();}
      if(e.type==='level'&&e.source==='input'&&e.level>.015&&!end) lastInput=t;
      if(e.type==='vad'&&!e.speaking) end=t;
      if(e.type==='final'){final=t;stt=e.text;}
      if(e.type==='reply'){reply=t;answer=e.text;}
      if(e.type==='rendered') render??=t;
      if(e.type==='signal') signal??=t;
      if(e.type==='played') played++;
      if(e.type==='drained'){
        if(!e.renderConfirmed||!played||!(lastInput<end&&end<=final&&final<=reply&&
           reply<=render&&render<=signal&&signal<=t))return fail("Missing evidence");
        resolve({recognized:stt,answer,played,fromVadMs:{
          final:Math.round(final-end),reply:Math.round(reply-end),render:Math.round(render-end),
          signal:Math.round(signal-end),drained:Math.round(t-end)
        },lastActiveInputToSignalMs:Math.round(signal-lastInput)});
      }
    }
  });
  try{await client.start();return await promise}
  finally{clearTimeout(timeout);client.close();await input.close()}
}
"""


async def browsers(http, keys, signal, rounds):
    url = str(http.make_url("/"))
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=["--autoplay-policy=no-user-gesture-required"],
        )
        try:
            pairs, single = [], []

            async def visit(account, expected):
                page = await browser.new_page()
                await page.goto(url)
                async with http.post(
                    "/v1/tickets",
                    headers={"Authorization": "Bearer " + keys[account]},
                    json={"mode": "call", "botId": "support", "consent": True},
                ) as response:
                    response.raise_for_status()
                    ticket = (await response.json())["ticket"]
                if barrier is not None:
                    await barrier.wait()
                result = await page.evaluate(
                    RUN,
                    {
                        "ticket": ticket,
                        "sample": base64.b64encode(signal).decode("ascii"),
                    },
                )
                await page.close()
                assert result["answer"] == expected, result
                return result

            for run in range(rounds):
                # Alternating the order reduces warm-up bias. No client reuses a ticket.
                for parallel in (False, True) if run % 2 == 0 else (True, False):
                    barrier = asyncio.Barrier(2) if parallel else None
                    if not parallel:
                        single.append(await visit("alpha", "Votre commande est prête."))
                        continue
                    async with asyncio.TaskGroup() as group:
                        a = group.create_task(
                            visit("alpha", "Votre commande est prête.")
                        )
                        b = group.create_task(
                            visit("beta", "Votre commande est en route.")
                        )
                    pairs.append([a.result(), b.result()])
            return {
                "chromium": browser.version,
                "single": single,
                "pairs": pairs,
                "playback": "AudioWorklet signal observed, no physical speaker",
            }
        finally:
            await browser.close()
