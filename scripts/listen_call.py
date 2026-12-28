"""Record only the hard-coded synthetic test tracks and the SDK output, on loopback."""

import argparse
import base64
import hashlib
import json
import os
import secrets
from contextlib import ExitStack
from pathlib import Path

from playwright.sync_api import sync_playwright

from scripts.acceptance import launch, request

MODELS = "http://127.0.0.1:8766"
STUDIO = "http://127.0.0.1:8765"
CASES = {
    "contact": ["Est-ce que tu m’entends ?"],
    "bonjour": ["Bonjour, sur quoi voulez-vous travailler aujourd’hui ?"],
    "interruption": [
        "Quelles sont les plus grandes villes de France ?",
        "Attends, quelle est la capitale de la France ?",
    ],
}

SCRIPT = """
async ({key, samples, voice}) => {
  const {VoiceClient} = await import('/sdk/voice.mjs');
  const input = new AudioContext();
  const source = input.createMediaStreamDestination();
  // No fallback to a microphone. The only possible input is generated here.
  const buffers = await Promise.all(samples.map(s =>
    input.decodeAudioData(Uint8Array.from(atob(s),x=>x.charCodeAt(0)).buffer)));
  function say(i) {
    const node = input.createBufferSource();
    node.buffer = buffers[i];
    node.connect(source);
    node.start();
  }
  navigator.mediaDevices.getUserMedia = async () => source.stream;
  const {resolve,reject,promise} = Promise.withResolvers();
  let recorder, origin, interrupted, lastInput, firstId, bargeStarted=false;
  const trace=[], chunks=[], metrics=[], voiced=new Set();
  const max=setTimeout(()=>reject(Error("Incomplete test call")),65000);
  const {agentResults} = await import('/sdk/agent-results.mjs');
  const scope={account:'bench',botId:'listen-test'};
  const jobs=agentResults({...scope,quietMs:90,onResult(note){
    trace.push({event:'deferredNotice',ms:Math.round(performance.now()-origin),text:note.text});
  }});
  const api = new VoiceClient({botId:'listen-test',key,lang:"fr",style:"neutral",
    voice,mode:'call',consent:true,autoReconnect:false,
    onEvent(e){
      jobs.observe(e);
      if(e.type==='ready') scope.callId=e.callId;
      if (e.type==='notice' || e.type==='error') {reject(Error(e.key || e.code));return;}
      if(e.type==='listening' && !recorder) {
        const mix=api.ctx.createMediaStreamDestination();
        if (api.stream!==source.stream) {reject(Error('Unexpected input'));return;}
        api.source.connect(mix);
        api.node.connect(mix);
        recorder=new MediaRecorder(mix.stream,{mimeType:"audio/webm;codecs=opus",audioBitsPerSecond:128000});
        recorder.ondataavailable=ev=>chunks.push(ev.data);
        origin=performance.now();
        recorder.start();
        say(0);
      }
      if(!recorder) return;
      const ms=Math.round(e.atMs-origin);
      if(e.type==='vad' && e.speaking) {
        const lookup=fetch('/v1/voices').then(r=>r.json()).then(data=>{
          trace.push({event:'lookupReady',turn:e.turn,ms:Math.round(performance.now()-origin)});
          return data.voices.filter(v=>v.available && v.lang==='fr').length+' timbres français configurés';
        });
        if(!jobs.attach({...scope,id:'catalog-'+e.turn},lookup)) reject(Error('Invalid scope'));
      }
      if(e.type==='metrics') {
        metrics.push(Object.fromEntries(Object.entries(e).filter(([k,v])=>
          typeof v==='number' && k!=='atMs' && k!=='serverAtMs')));
      }
      if(e.type==='level' && e.source==='input' && e.level>=.015) lastInput=ms;
      if(e.type==='vad' && !e.speaking) trace.push({event:'lastInput',ms:lastInput});
      if(e.type==='level' && e.source==='output' && e.level>=.015 && !voiced.has(e.turn)){
        voiced.add(e.turn);
        trace.push({event:'firstOutputRms015',ms,turn:e.turn});
      }
      if(e.type==='barge_in') interrupted=true;
      if(interrupted && firstId===e.turn && ['final','reply','rendered','level','partial'].includes(e.type))
        reject(Error("Stale output"));
      if(e.type==='signal' && firstId==null){
        firstId=e.turn;
        if(buffers.length===2) setTimeout(()=>{bargeStarted=true;say(1);},720);
      }
      if(['control','final','signal','barge_in','drained','playbackPaused','playbackResumed'].includes(e.type) ||
         (e.type==='vad' && !e.speaking) || (e.type==='rendered' && e.text)){
        trace.push({event:e.type,ms,turn:e.turn,text:e.text});
      }
      if(e.type==='drained'){
        if(!e.renderConfirmed || (buffers.length===2 && !(bargeStarted&&interrupted&&e.turn>firstId)))
          reject(Error('Expected a real interruption and a confirmed final turn'));
        else resolve();
      }
    }
  });
  try {
    await input.resume();await api.start();await promise;
    await new Promise(r=>setTimeout(r,240));
    const stopped = new Promise(r=>recorder.onstop=r);
    recorder.stop();await stopped;
    const notices=trace.filter(x=>x.event==='deferredNotice');
    if(notices.length!==1 || notices[0].ms <= trace.find(x=>x.event==='drained').ms ||
       !trace.some(x=>x.event==='lookupReady' && x.ms<trace.find(v=>v.event==='signal').ms))
      throw Error('Background result timing');
    const bytes=new Uint8Array(await new Blob(chunks).arrayBuffer());
    let binary='';
    for(let i=0;i<bytes.length;i+=16000) binary+=String.fromCharCode(...bytes.slice(i,i+16000));
    return {trace,metrics,opus:btoa(binary)};
  } finally {clearTimeout(max);jobs.close();api.close();await input.close();}
}
"""


def main(folder, pico=False):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    key = secrets.token_urlsafe(32)
    opts = dict(
        os.environ,
        VOICE_KITTEN_FR="pico" if pico else "0",
        MODEL_THREADS="3",
        MODEL_WARMUP="1",
        WHISPER_FR_SMALL=os.getenv("WHISPER_FR_SMALL", "1"),
        WHISPER_ADAPT=os.getenv("WHISPER_ADAPT", "1"),
        VOICE_WARM_CONTROLS="1",
        WHISPER_AUDIO_CTX="512",
        WHISPER_FILE="ggml-base.bin",
        MODELS_BIND="127.0.0.1",
        MODELS_PORT="8766",
        VOICE_QWEN="1",
    )
    bench = dict(
        opts,
        VOICE_STT_URL=MODELS,
        VOICE_KOKORO_URL=MODELS,
        VOICE_LLM_URL=MODELS,
        VOICE_KOKORO_LANGS="fr,en,zh",
        VOICE_FR_NACRE="1",
        VOICE_BIND="127.0.0.1",
        VOICE_ORIGINS=STUDIO,
        VOICE_DB=":memory:",
        VOICE_PARTIALS="1",
        VOICE_EARLY_STT="1",
        VOICE_KEYS_JSON=json.dumps({"bench": key}),
    )
    with ExitStack() as stack:
        launch(stack, "engine.inference", opts, MODELS + "/health")
        launch(stack, "engine.server", bench, STUDIO + "/healthz")
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH"),
            args=[
                "--autoplay-policy=no-user-gesture-required",
                "--use-fake-device-for-media-stream",
            ],
        )
        stack.callback(browser.close)
        for label, lines in CASES.items():
            samples = []
            who = "ff_siwis" if label != "interruption" else "fr-nacre"
            for text in lines:
                raw = request(
                    MODELS + "/v1/audio/speech",
                    dict(input=text, voice=who, response_format="wav"),
                )
                samples.append(base64.b64encode(raw).decode("ascii"))
            voice = "ff_siwis"
            if pico:
                voice = "fm_theo" if label == "interruption" else "ff_amelie"
            page = browser.new_page()
            page.goto(STUDIO)
            result = page.evaluate(
                SCRIPT, dict(key=key, samples=samples, voice=voice)
            )
            page.close()
            recording = base64.b64decode(result.pop("opus"))
            assert len(recording) > 8000
            result.update(
                input=lines,
                caller=who,
                agent=voice,
                chromium=browser.version,
                sha256=hashlib.sha256(recording).hexdigest(),
            )
            print(json.dumps(result, ensure_ascii=False), flush=True)
            (folder / (label + ".webm")).write_bytes(recording)
            (folder / (label + ".json")).write_text(
                json.dumps(result, indent=2, ensure_ascii=False) + "\n"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pico", action="store_true")
    args = parser.parse_args()
    main(args.out, args.pico)
