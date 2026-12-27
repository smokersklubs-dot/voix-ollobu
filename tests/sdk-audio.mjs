import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { cuesFor, shapeAt, phonesFor, companionOutput } from '../sdk/companion.mjs';

const script = readFileSync(new URL('../sdk/audio-worklet.mjs', import.meta.url), 'utf8');
function processor(sampleRate = 48000) {
  let Worklet;
  const events = [];
  const env = {
    sampleRate, currentFrame:0, registerProcessor:(_, W) => { Worklet = W; },
    AudioWorkletProcessor:class { port = {postMessage:m => events.push(m)}; }
  };
  runInNewContext(script, env);
  const p = new Worklet();
  return {
    events, post:data => p.port.onmessage({data}),
    run(input, count = 128) {
      const out = new Float32Array(count);
      p.process([[input]], [[out]]);
      env.currentFrame += count;
      return out;
    }
  };
}

for (const rate of [16000, 44100, 48000, 96000]) {
  test('mono 20 ms sans dérive à ' + rate + ' Hz, sans retour micro', () => {
    const p = processor(rate);
    p.post({op:'record',capture:7});
    for (let i=0; i<rate; i+=128) {
      const size = Math.min(128,rate-i);
      const signal = Float32Array.from({ length:size }, (_,k) => .5 * Math.sin(2*Math.PI*1000*(i+k)/rate));
      assert.ok(p.run(signal,size).every(x=>x===0));
    }
    assert.equal(p.events.length,50);
    for (const m of p.events) {
      assert.equal(m.capture,7);
      assert.equal(m.pcm.byteLength,640);
      assert.ok(Math.abs(m.level - Math.SQRT1_2 / 2) < .02);
      const x = new DataView(m.pcm);
      assert.ok(Array.from({ length:320 }, (_,i) => x.getInt16(i*2,true)).every(y => Math.abs(y) <= 16500));
    }
  });
}

test('rejet antirepliement et purge de la trame partielle entre micros', () => {
  const p = processor();
  p.post({op:'record', capture:1});
  p.run(new Float32Array(400).fill(1),400);
  p.post({op:'record', capture:2});
  const high = Float32Array.from({ length:960 }, (_,i) => Math.sin(2*Math.PI*12000*i/48000));
  p.run(high,960);
  p.run(high,960);
  assert.equal(p.events.length,2);
  assert.equal(p.events[0].capture,2);
  assert.ok(p.events[0].level < .03 && p.events[1].level < .003);
  p.post({op:'record', capture:0});
  p.run(high,960);
  assert.equal(p.events.length,2);
});

test('lecture contiguë à la frontière des WAV et arrêt sans faux acquittement', () => {
  const p = processor();
  p.post({op:'queue',playback:0,id:3,samples:new Float32Array(87).fill(.25)});
  p.post({op:'queue',playback:0,id:4,samples:new Float32Array(400).fill(.5)});
  const mix = p.run();
  assert.ok(mix.slice(0,87).every(x=>x===.25));
  assert.ok(mix.slice(87).every(x=>x===.5));
  assert.equal(p.events[0].end,true);
  assert.equal(p.events[1].contextTime,87/48000);
  assert.equal(p.events[1].end,false);
  p.post({op:'flush',playback:1});
  p.post({op:'queue',playback:0,id:5,samples:new Float32Array(10).fill(1)});
  assert.ok(p.run().every(x=>x===0));
  assert.equal(p.events.length,2);
});

test('atténuation locale au troisième bloc fort, sans perte de parole', () => {
  const p = processor();
  p.post({op:'record',capture:8});
  p.post({op:'queue',playback:0,id:1,samples:new Float32Array(8000).fill(.7)});
  const mic = new Float32Array(960).fill(.3);
  assert.ok(p.run(mic,960).at(-1)>.6);
  assert.ok(p.run(mic,960).at(-1)>.6);
  assert.ok(p.run(mic,960).at(-1)<.1);
  assert.equal(p.events.filter(e=>e.type==='pcm').length,3);
});

test('visèmes acoustiques, phonèmes fournis et neutralisation du compagnon', () => {
  const cues = [{startMs:10,endMs:35,shape:'bite'}];
  const track = {version:1,durationMs:90,cues};
  assert.equal(shapeAt(cuesFor(track,90),12),'bite');
  assert.equal(shapeAt(cues,35),'rest');
  assert.equal(shapeAt(cuesFor(track,150),12),null);
  assert.equal(cuesFor({...track,cues:cues.concat(cues)},90),null);
  assert.equal(cuesFor({...track,cues:[{...cues[0],shape:'fake'}]},90),null);
  const phones = [{startMs:0,phoneme:'f'}, {startMs:25,phoneme:'i'}];
  assert.deepEqual(phonesFor(phones,90),phones);
  assert.deepEqual(phonesFor([...phones].reverse(),90),[]);
  let shape;
  const consume = companionOutput({viseme:x=>{shape=x;}});
  consume({type:'level',source:'input',level:1,viseme:'wide'});
  assert.equal(shape,undefined);
  consume({type:'level',source:'output',level:.5,viseme:'bite'});
  assert.equal(shape,'bite');
  consume({type:'interrupted'});
  assert.equal(shape,null);
});

test('premier échantillon de signal après un bloc de silence', () => {
  const p = processor();
  const samples = new Float32Array(400);
  samples[213] = 0.15;
  p.post({op:'queue',playback:0,id:1,samples});
  p.run();
  assert.equal(p.events[0].signalFrame, undefined);
  p.run();
  assert.equal(p.events[1].signalFrame, 213);
  p.run();
  p.run();
  assert.equal(p.events.filter(e => Number.isInteger(e.signalFrame)).length, 1);
});

// A deterministic, non-periodic speech-like source. Inject the actual worklet
// output delayed and attenuated into its input, including the ducking envelope.
function signal(rate, n, seed) {
  let phase=0;
  return Float32Array.from({length:n}, (_,i)=>{
    const t=i/rate;
    seed=(Math.imul(seed,1664525)+1013904223)>>>0;
    phase+=2*Math.PI*(170+42*Math.sin(13*t))/rate;
    return .21*Math.sin(phase)+.13*Math.sin(4*phase)+.08*Math.sin(7*phase)
      +.15*(seed/2147483648-1);
  });
}
function duplex({rate=48000,ms=60,gain=.4,echoGuard=true,talk=false,noise=.0001}) {
  const count=Math.floor(rate*.72);
  const target=signal(rate,count,73), output=new Float32Array(count), mic=new Float32Array(count);
  const offset=Math.round(rate*ms/1000);
  const p=processor(rate);
  p.post({op:'record',capture:7,echoGuard});
  p.post({op:'queue',id:1,playback:0,samples:target});
  for(let i=0;i<count;i+=128) {
    const end=Math.min(i+128,count);
    for(let k=i;k<end;k++) {
      const t=k/rate;
      const caller=talk && t>=.36 && t<.58 ? .19*Math.sin(2*Math.PI*317*t) : 0;
      mic[k]=(k<offset?0:gain*output[k-offset])+caller+noise*Math.sin(2*Math.PI*2755*t);
    }
    output.set(p.run(mic.subarray(i,end),end-i),i);
  }
  return {frames:p.events.filter(e=>e.type==='pcm'),output,target,mic};
}

for (const [rate,ms,gain] of [[16000,8,.35],[44100,80,.23],[48000,57.5,.51],[48000,217,.16],[96000,120,-.3]]) {
  test('écho corrélé sur sortie réelle '+ rate+' Hz, retard '+ms+' ms, gain '+gain,t=>{
    const clean=duplex({rate,ms,gain});
    const bypass=duplex({rate,ms,gain,echoGuard:false});
    assert.equal(clean.frames.length,36);
    assert.deepEqual(clean.output,clean.target,'aucune atténuation par sa propre réponse');
    const start=Math.ceil(ms/20)+1;
    const window=clean.frames.slice(start,start+4);
    assert.ok(window.every(f=>f.echoDelayMs===ms && f.level<.001));
    assert.ok(bypass.frames.slice(start-1,start+1).some(f=>f.level>.02));
    const max=Math.max(...window.map(f=>f.level));
    t.diagnostic('RMS résiduel maximal sur 4 trames après amorçage '+max.toFixed(6));
  });
}

test('double parole bien audible, PCM intact et atténuation du haut-parleur',()=>{
  const {frames,output,mic}=duplex({rate:16000,talk:true,gain:.45});
  assert.ok(frames[15].echoDelayMs===60);
  for (let i=18;i<29;i++) {
    assert.equal(frames[i].echoDelayMs,null);
    assert.ok(frames[i].level>.09);
    const data=new DataView(frames[i].pcm);
    for (let j=0;j<320;j++) {
      const v=mic[i*320+j];
      assert.equal(data.getInt16(j*2,true),Math.round(v*(v<0?32768:32767)));
    }
  }
  assert.ok(Math.max(...output.slice(8000,8640))<.06,'atténuer quand le correspondant prend la parole');
});

test('la référence de rendu ne traverse ni interruption, ni changement de route, ni changement de micro',()=>{
  for (const reset of [{op:'flush',playback:1},{op:'route'},{op:'record',capture:0}]) {
    const p=processor(16000);
    p.post({op:'record',capture:1,echoGuard:true});
    const samples=signal(16000,320*6,154);
    p.post({op:'queue',id:1,playback:0,samples});
    p.run(new Float32Array(samples.length),samples.length);
    p.post(reset);
    if(reset.op==='record') p.post({op:'record',capture:2,echoGuard:true});
    const mic=samples.slice(0,320).map(x=>x*.5);
    p.run(mic,mic.length);
    const frame=p.events.filter(e=>e.type==='pcm').at(-1);
    assert.ok(frame.level>.06);
    assert.equal(frame.echoDelayMs,null);
    assert.equal(frame.capture,reset.op==='record'?2:1);
  }
});

test('aucune référence inventée hors fenêtre ou avec une entrée indépendante',()=>{
  for (const params of [{ms:300},{gain:0,noise:.15}]) {
    const {frames}=duplex(params);
    assert.ok(frames.every(e=>e.echoDelayMs===null));
  }
});

test('une attaque courte survit à la soustraction du signal corrélé',()=>{
  const p=processor(16000);
  p.post({op:'record',capture:11,echoGuard:true});
  p.post({op:'queue',id:1,playback:0,samples:signal(16000,1280,56)});
  const out=p.run(new Float32Array(640),640);
  const mic=out.slice(0,320).map(x=>x*.5);
  mic[93]+=.06;
  p.run(mic,320);
  const frame=p.events.filter(e=>e.type==='pcm').at(-1);
  assert.equal(frame.echoDelayMs,40);
  const retained=new DataView(frame.pcm).getInt16(93*2,true)/32768;
  assert.ok(retained>.055 && retained<.065);
});

test('pause locale réversible, sans sauter de samples ni acquitter la file', () => {
  const p = processor(16000);
  p.post({op:'record',capture:7,localBargeIn:true});
  p.post({op:'queue',id:1,playback:0,samples:new Float32Array(4000).fill(.25)});
  const active = Float32Array.from({length:320},(_,i)=>.035*Math.sin(i*Math.PI/12));
  const quiet = new Float32Array(320);
  const two = () => {p.run(active,320);p.run(active,320);};
  two();
  assert.ok(p.run(quiet,320).every(v=>v===.25));
  assert.ok(!p.events.some(e=>e.type==='hold'),'un bruit de 40 ms ne suspend pas la lecture');
  two();
  const held = p.run(active,320);
  assert.ok(held.slice(16).every(v=>v===0));
  p.post({op:'queue',id:2,playback:0,samples:new Float32Array(400).fill(.25)});
  for(let i=0;i<3;i++) assert.ok(p.run(quiet,320).every(v=>v===0));
  assert.ok(!p.events.some(e=>e.end || e.id===2));
  assert.ok(p.run(quiet,320).at(-1)>.2);
  const [pause,resume] = p.events.filter(e=>e.type==='hold');
  assert.equal(pause.paused,true);
  assert.equal(resume.paused,false);
  assert.equal(resume.positionMs,100);
  assert.equal(pause.positionMs,resume.positionMs);
  assert.equal(p.events.filter(e=>e.type==='pcm').length,10);
  for(let i=0;i<10;i++) p.run(quiet,320);
  assert.deepEqual(p.events.filter(e=>e.start).map(e=>e.id),[1,2]);
  assert.deepEqual(p.events.filter(e=>e.end).map(e=>e.id),[1,2]);
});

test('la pause locale ignore le décalage continu du micro et le bruit stable', () => {
  const p = processor(16000);
  p.post({op:'record',capture:2,localBargeIn:true});
  const noise=Float32Array.from({length:320},(_,i)=>.24+.022*Math.sin(i*Math.PI/12));
  for(let i=0;i<50;i++) p.run(noise,320);
  p.post({op:'queue',id:1,playback:0,samples:new Float32Array(3200).fill(.25)});
  for(let i=0;i<10;i++) assert.ok(p.run(noise,320).every(v=>v===.25));
  assert.ok(!p.events.some(e=>e.type==='hold'));
  assert.equal(p.events.at(-1).end,true);
});

test('la confirmation distante purge le curseur gelé et toute trame audio retardée', () => {
  const p = processor(16000);
  p.post({op:'record',capture:8,localBargeIn:true});
  p.post({op:'queue',id:1,playback:0,samples:new Float32Array(4000).fill(.25)});
  const active = Float32Array.from({length:320},(_,i)=>.08*Math.sin(i*Math.PI/12));
  const quiet = new Float32Array(320);
  for(let i=0;i<6;i++) p.run(active,320);
  for(let i=0;i<15;i++) assert.ok(p.run(quiet,320).every(v=>v===0));
  p.post({op:'flush',playback:1});
  p.post({op:'queue',id:2,playback:0,samples:new Float32Array(500).fill(.25)});
  for(let i=0;i<30;i++) assert.ok(p.run(quiet,320).every(v=>v===0));
  assert.deepEqual(p.events.filter(e=>e.type==='hold').map(e=>e.paused),[true]);
  assert.ok(!p.events.some(e=>e.end || e.id===2));
  assert.equal(p.events.filter(e=>e.type==='pcm').length,51);
  p.post({op:'queue',id:3,playback:1,samples:new Float32Array(320).fill(.25)});
  assert.ok(p.run(quiet,320).every(v=>v===.25));
  assert.equal(p.events.at(-1).id,3);
  assert.equal(p.events.at(-1).end,true);
});

test('un WAV tardif ne démarre pas au milieu de la correction vocale',()=>{
  const p=processor(16000);
  p.post({op:'record',capture:5,localBargeIn:true});
  const active=Float32Array.from({length:320},(_,i)=>.09*Math.sin(i*Math.PI/14));
  for(let i=0;i<4;i++) p.run(active,320);
  p.post({op:'queue',id:10,playback:0,samples:new Float32Array(320).fill(.25)});
  assert.ok(p.run(active.subarray(0,128)).every(v=>v===0));
  assert.equal(p.events.at(-1).type,'hold');
  assert.equal(p.events.at(-1).positionMs,0);
  assert.ok(p.run(undefined).every(v=>v===0));
  assert.ok(!p.events.some(e=>e.type==='render'));
  p.post({op:'flush',playback:1});
  assert.ok(p.run(new Float32Array(128)).every(v=>v===0));
});
