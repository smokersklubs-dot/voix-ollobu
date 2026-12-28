// External compatibility test. This repo packages none of the Ollobu source files.
// Node 24, Python environment of the bench and FFmpeg with libflite are required.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { registerHooks, stripTypeScriptTypes } from 'node:module';
import { readFileSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const checkout = process.env.OLLOBU_CHECKOUT;
const revision = process.env.OLLOBU_REV || 'HEAD';
const git = (...args) => execFileSync('git', ['--no-lazy-fetch', '-C', checkout, ...args],
  {encoding:'utf8'}).trim();

async function loadOllobu() {
  const working = revision === 'worktree';
  if (!working && revision !== 'HEAD') assert.match(revision,/^[0-9a-f]{40}$/);
  const commit = git('rev-parse',working ? 'HEAD' : revision);
  const allowed = new Set(['mobile/src/voice/serverCall','mobile/src/voice/playbackIds','mobile/src/voice/text','mobile/src/lib/screen',
    'server/src/clientshared/locales','server/src/clientshared/companionVisemes',
    'server/src/clientshared/companionSpeechMotion', 'server/src/voice/kokoro',
    'server/src/voice/fish','server/src/voice/pcmstream','server/src/voice/vad',
    'server/src/voice/whisper-context','server/src/textdecode']);
  const path = 'mobile/src/voice/serverCall.ts';
  const blob = working ? git('hash-object',path) : git('rev-parse',commit+':'+path);
  const hooks = registerHooks({
    resolve(name,ctx,next) {
      if (name.startsWith('ollobu:/') || ctx.parentURL?.startsWith('ollobu:/')) {
        return {url:new URL(name,ctx.parentURL).href,shortCircuit:true};
      }
      return next(name,ctx);
    },
    load(url,ctx,next) {
      if (!url.startsWith('ollobu:/')) return next(url,ctx);
      const file = new URL(url).pathname.slice(1).replace(/\.[jt]s$/,'');
      const out = source => ({format:'module',source,shortCircuit:true});
      // Translation is a platform dependency unrelated to calls. Fail if unexpectedly invoked.
      if (file === 'mobile/src/i18n') return out('export const t = () => { throw Error("Unexpected i18n") }');
      if (file === 'server/src/net') return out('export const guardedFetch = () => { throw Error("No external HTTP") }');
      assert.ok(allowed.has(file), 'Unreviewed Ollobu dependency: ' + file);
      const ts = working ? readFileSync(join(checkout,file+'.ts'),'utf8') : git('show',commit+':'+file+'.ts');
      return out(stripTypeScriptTypes(ts,{mode:'transform'}));
    }
  });
  try {
    const { ServerCall } = await import('ollobu:/mobile/src/voice/serverCall');
    const kokoro = await import('ollobu:/server/src/voice/kokoro');
    const whisper = await import('ollobu:/server/src/voice/whisper-context');
    const vad = await import('ollobu:/server/src/voice/vad');
    return {ServerCall,commit,working,blob,kokoro,whisper,vad};
  } finally { hooks.deregister(); }
}

// A message pipe replaces the authenticated transport. This is the actual session,
// VAD and TTS, with a deterministic transcript unless a local STT is requested.
const sessionDriver = String.raw`
import asyncio, json, sys, base64, secrets
from engine.server import State
from engine.session import Session, settings
from engine.providers import Providers

class Pipe:
    async def send_json(self, msg):
        print(json.dumps(msg), flush=True)
        await asyncio.sleep(0)
    async def send_bytes(self, data):
        await self.send_json(dict(wav=base64.b64encode(data).decode()))

async def main():
    providers = Providers()
    if not providers.stt_url:
        async def fixture(pcm,lang,preview=False):
            assert len(pcm)>8000 and lang=='en'
            return ('Hello.',lang)
        providers.transcribe = fixture
        providers.stt = 'fixture'
    state = State({'test':secrets.token_urlsafe(24)},':memory:',providers)
    state.partials = False
    opts = settings(dict(lang='en',voice='flite-slt'),{})
    session = Session(Pipe(),state,'test','bot','call',opts)
    try:
        while line := await asyncio.to_thread(sys.stdin.readline):
            msg = json.loads(line)
            if 'pcm' in msg:
                await session.audio(base64.b64decode(msg['pcm']))
            elif msg['type']=='hello':
                assert msg['sampleRate']==16000 and msg['lang']=='en-US'
                await session.ready()
            elif msg['type']=='bye':
                break
            else:
                await session.receive(msg)
    finally:
        await session.close()
        state.db.close()
asyncio.run(main())
`;

test('Ollobu mobile ServerCall → Voix-Ollobu Session → WAV, barge-in, deuxième tour', {
  timeout:60000, skip:checkout ? false : 'OLLOBU_CHECKOUT absent, test externe non exécuté'
}, async t => {
  const {ServerCall,commit,working,blob} = await loadOllobu();
  const synthetic = execFileSync('ffmpeg',['-hide_banner','-v','error','-f','lavfi','-i',
    'flite=text=Hello there:voice=rms','-ar','16000','-ac','1','-f','s16le','pipe:1']);
  const mic = Buffer.concat([synthetic,Buffer.alloc(640*45)]);
  const stt = process.env.OLLOBU_TEST_STT_URL || '';
  if (stt) assert.match(stt,/^http:\/\/127\.0\.0\.1:\d+$/);
  const child = spawn(process.env.PYTHON || 'python3',['-B','-u','-c',sessionDriver], {
    cwd:fileURLToPath(new URL('../',import.meta.url)),
    env:{ PATH:process.env.PATH, LANG:'C.UTF-8', VOICE_STT_URL:stt },
    stdio:['pipe','pipe','inherit']
  });
  let pipeError;
  child.stdin.on('error',e=>{pipeError=e;});
  t.after(() => child.kill());
  let pcm, played, captureStopped=false, early, count=0, interrupted=false, resumed=false;
  let transcript=[];
  const state={}, sent=[];
  const ws = {
    readyState:1,
    send(data) {
      const msg = typeof data==='string' ? JSON.parse(data) : {pcm:Buffer.from(data).toString('base64')};
      if (msg.type) sent.push(msg);
      child.stdin.write(JSON.stringify(msg)+'\n');
    },
    close(){this.readyState=3; child.stdin.end();}
  };
  const call = new ServerCall({
    connect:()=>ws,lang:'en-US',patch:p=>Object.assign(state,p),
    lines:fn=>{transcript=fn(transcript);}, muted:()=>false, failed:assert.fail, toast:assert.fail,
    audio:{
      startCapture:()=>true,stopCapture:()=>{captureStopped=true;},setVolume(){},stopPlayback(){},
      onPcm:fn=>{pcm=fn; return ()=>{};},onPlayed:fn=>{played=fn;return ()=>{};},
      play(id,base64) {
        const wav=Buffer.from(base64,'base64');
        assert.equal(wav.toString('ascii',0,4),'RIFF');
        assert.equal(wav.toString('ascii',8,12),'WAVE');
        assert.equal(wav.length,wav.readUInt32LE(4)+8);
        ++count;
        if (!interrupted) {
          interrupted=true;
          call.bargeIn();
          played(id); // Late native callback must never release playback credit.
          assert.equal(sent.at(-1).type,'interrupt');
        } else {
          assert.ok(resumed,'stale WAV after interruption');
          played(id);
        }
      }
    }
  });
  const speak=()=>{
    for(let i=0;i+640<=mic.length;i+=640) pcm(mic.subarray(i,i+640).toString('base64'),.12);
  };
  assert.ok(call.start());
  ws.onopen();
  const stream=createInterface({input:child.stdout});
  let complete=false;
  for await (const line of stream) {
    const msg=JSON.parse(line);
    if (process.env.OLLOBU_TEST_TRACE) console.error(msg.type || 'audio-binary',msg.turn,msg.id);
    if(msg.type==='notice') assert.fail(msg.key);
    const data=msg.wav ? new Uint8Array(Buffer.from(msg.wav,'base64')).buffer : line;
    ws.onmessage({data});
    if (msg.type==='ready') {early=state.listening===true; speak();}
    if (msg.type==='capture_ready') assert.equal(state.listening,true);
    if (msg.type==='barge_in') {assert.ok(interrupted && !resumed, 'unexpected extra interruption'); resumed=true; speak();}
    if (msg.type==='drained') {
      assert.equal(msg.renderConfirmed,false,'AudioPort is a fixture, not a physical output');
      complete=true;
      call.stop();
    }
  }
  assert.ifError(pipeError);
  assert.ok(interrupted && resumed && complete && captureStopped);
  assert.equal(sent.at(-1).type,'bye');
  assert.equal(sent.filter(m=>m.type==='played').length,count-1);
  assert.equal(transcript.filter(l=>l.role==='user'&&l.final).length,2);
  assert.equal(transcript.filter(l=>l.role==='assistant'&&l.cut).length,1);
  if (working) assert.equal(early,false,'capture_ready obligatoire sur le candidat');
  t.diagnostic(JSON.stringify({commit,working,blob,stt:stt?'local':'fixture',earlyListening:early,
    wavBlocks:count,played:count-1,hardware:false}));
});

const modelUrl = process.env.OLLOBU_TEST_MODELS_URL;
test('Ollobu whisperFields, kokoroVoices, kokoroTts, kokoroTtsStream → inférence locale', {
  timeout:90000,skip:checkout && modelUrl ? false : 'OLLOBU_CHECKOUT ou OLLOBU_TEST_MODELS_URL absent'
},async t => {
  assert.match(modelUrl,/^http:\/\/127\.0\.0\.1:\d+$/);
  const {commit,working,kokoro,whisper,vad} = await loadOllobu();
  const endpoint={trusted:true,url:modelUrl};
  const voices=await kokoro.kokoroVoices(endpoint);
  assert.ok(voices.some(v=>v.id==='ff_siwis'));
  assert.ok(voices.some(v=>v.id==='am_michael'));
  const nacre=voices.find(v=>v.id==='ff_nacre');
  assert.equal(nacre?.language,'fr');
  assert.equal(nacre.gender,'female');
  const nativeVariant=await kokoro.kokoroTts(endpoint,{text:'Le rendez-vous est à 14h05.',voice:nacre.id,speed:1});
  assert.equal(nativeVariant.readUInt32LE(24),24000);
  assert.ok(vad.wavDurationMs(nativeVariant)>600);
  t.diagnostic(JSON.stringify({variant:nacre.id, lang:nacre.language, wavMs:vad.wavDurationMs(nativeVariant)}));
  const opts={text:'Bonjour, comment allez-vous ?', voice:'ff_siwis',speed:1};
  const wav=await kokoro.kokoroTts(endpoint,opts);
  assert.equal(wav.readUInt32LE(24),24000);
  assert.ok(vad.wavDurationMs(wav)>200);
  const blocks=[];
  for await (const block of kokoro.kokoroTtsStream(endpoint,opts)) {
    assert.equal(block.readUInt32LE(24),24000);
    blocks.push(vad.wavDurationMs(block));
  }
  assert.ok(blocks.length>1);
  assert.equal(blocks[0],50);
  const sample=execFileSync('ffmpeg',['-hide_banner','-v','error','-i','pipe:0','-ar','16000','-ac','1','-f','s16le','pipe:1'],{input:wav});
  const audio=vad.wavOf(new Int16Array(sample.buffer,sample.byteOffset,sample.length/2),16000);
  const form=new FormData();
  const fields=whisper.whisperFields(audio,'fr',true,true,true);
  assert.equal(fields.no_context,'true');
  Object.entries(fields).forEach(([key,value])=>form.append(key,value));
  form.append('file',new Blob([audio],{type:'audio/wav'}),'audio.wav');
  const res=await fetch(endpoint.url+'/inference',{method:'POST',body:form,redirect:'error',signal:AbortSignal.timeout(25000)});
  assert.equal(res.status,200);
  const text=whisper.whisperText((await res.json()).text);
  t.diagnostic(JSON.stringify({commit,working,blocks:blocks.length,wavMs:vad.wavDurationMs(wav),text}));
  assert.match(text,/bonjour[, ]+comment allez[ -]vous/i);
});

// Current host's AudioPort consumes OS playback positions. Inject controlled
// positions, without pretending the handset, speaker or avatar was observed.
test('ServerCall mobile V12 · sorties tardives, bouche, reprise et échec natif', {
  timeout:10000, skip:checkout ? false : 'OLLOBU_CHECKOUT absent, test externe non exécuté'
}, async t=>{
  const {ServerCall,blob}=await loadOllobu();
  let callbacks={}, ids=[], sent=[], errors=[], shapes=[], levels=[], state={}, capture=false;
  const ws={
    readyState:1,
    send(msg){sent.push(JSON.parse(msg))},
    close(code){this.readyState=3;this.code=code}
  };
  const call=new ServerCall({
    connect:()=>ws,lang:'fr-FR',muted:()=>false,lines(){},toast:assert.fail,
    patch:props=>Object.assign(state,props), failed:reason=>errors.push(reason),
    outputViseme:v=>shapes.push(v),outputLevel:v=>levels.push(v),
    audio:{
      startCapture(){capture=true;return true},stopCapture(){capture=false},
      setVolume(){},stopPlayback(){},
      play(id){ids.push(id)},
      onPcm:()=>()=>{},
      onPlayed:fn=>{callbacks.played=fn;return ()=>{}},
      onPlaybackLevel:fn=>{callbacks.level=fn;return ()=>{}},
      onPlaybackFailed:fn=>{callbacks.failed=fn;return ()=>{}}
    }
  });
  const reply=msg=>ws.onmessage({data:JSON.stringify(msg)});
  const pushAudio=id=>{
    reply({type:'audio',id,ms:100,visemes:{version:1,durationMs:100,cues:[
      {startMs:0,endMs:50,shape:'wide'},{startMs:50,endMs:100,shape:'round'}
    ]}});
    ws.onmessage({data:new ArrayBuffer(16)});
    return ids.at(-1);
  };
  assert.ok(call.start());
  t.after(()=>call.stop());
  ws.onopen();
  reply({type:'ready',captureAck:true});
  assert.equal(state.listening,false);
  reply({type:'capture_ready'});
  assert.equal(state.listening,true);
  const a=pushAudio(301);
  assert.equal(state.outputAudible,false);
  callbacks.level(a,.15,20);
  assert.equal(state.outputAudible,true);
  assert.equal(shapes.at(-1),'wide');
  callbacks.level(a,.25,70);
  callbacks.level(a,.05,30);
  assert.equal(shapes.at(-1),'round');
  assert.equal(levels.at(-1),.25);
  call.bargeIn();
  assert.equal(state.outputAudible,false);
  assert.equal(shapes.at(-1),null);
  reply({type:'barge_in'});
  const b=pushAudio(302);
  assert.ok(b>a);
  callbacks.failed(a);
  callbacks.level(a,.34,90);
  callbacks.played(a);
  assert.equal(state.outputAudible,false);
  assert.equal(shapes.at(-1),null);
  callbacks.level(b,.32,20);
  callbacks.played(b);
  assert.equal(shapes.at(-1),null);
  assert.equal(state.outputAudible,false);
  assert.equal(capture,true);
  const c=pushAudio(303);
  callbacks.failed(c);
  callbacks.played(c);
  callbacks.level(c,.38,28);
  assert.equal(ws.code,4009);
  assert.equal(capture,false);
  assert.deepEqual(errors,['playback']);
  assert.deepEqual(sent.filter(m=>m.type==='played').map(m=>m.id),[302]);
  assert.equal(state.outputAudible,false);
  assert.equal(shapes.at(-1),null);
  t.diagnostic(JSON.stringify({blob,simulatedAudioPort:true,hardware:false,acknowledged:[302]}));
});
