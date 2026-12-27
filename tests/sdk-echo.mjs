import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';

const worklet = readFileSync(new URL('../sdk/audio-worklet.mjs', import.meta.url), 'utf8');
const rate = 48000;
function speech(voice,text) {
  const b = execFileSync('ffmpeg',['-hide_banner','-v','error','-f','lavfi','-i',
    'flite=text='+text+':voice='+voice,'-ar',String(rate),'-ac','1','-f','f32le','pipe:1'],
    {maxBuffer:4*1024*1024});
  return new Float32Array(b.buffer,b.byteOffset,b.byteLength/4);
}

// Synthetic speaker pickup of the actual rendered stream, mixed with a second
// synthetic speaker. Both voices and all samples stay local to the test process.
function exercise(far, near, echoGuard) {
  let Audio;
  const packets=[];
  const env = {
    sampleRate:rate, currentFrame:0, registerProcessor:(_, W)=>{Audio=W;},
    AudioWorkletProcessor:class { port={postMessage:m=>{if(m.type==='pcm') packets.push(m);}}; }
  };
  runInNewContext(worklet,env);
  const a=new Audio();
  const post=data=>a.port.onmessage({data});
  post({op:'record',capture:1,echoGuard});
  post({op:'queue',id:1,playback:0,samples:far});
  const delay=rate*.08, offset=rate*.9;
  const duration=Math.max(far.length+delay,offset+(near?.length ?? 0))+rate;
  const rendered=new Float32Array(duration+128);
  for (let i=0; i<duration; i+=128) {
    env.currentFrame=i;
    const input=Float32Array.from({length:128}, (_,k)=>
      .56*(rendered[i+k-delay]??0)+(near?.[i+k-offset]??0));
    a.process([[input]],[[rendered.subarray(i,i+128)]]);
  }
  const bytes=Buffer.concat(packets.map(m=>Buffer.from(m.pcm)));
  const vad=JSON.parse(execFileSync(process.env.PYTHON || 'python3',['-B','-c',`
import sys,json
from engine.audio import Endpoint
endpoint=Endpoint()
print(json.dumps([endpoint.count*20 for event,_ in endpoint.feed(sys.stdin.buffer.read()) if event=="start"]))
`],{input:bytes,cwd:fileURLToPath(new URL('../',import.meta.url))}));
  return {vad,subtracted:packets.filter(m=>m.echoDelayMs!==null).length,packets:packets.length};
}

test('deux voix Flite et VAD Python, suppression d’une fausse interruption par écho', t=>{
  const far=speech('slt','I will be here to talk about the newest project and answer your question.');
  const near=speech('rms','Please stop talking now.');
  const baseline=exercise(far,null,false);
  const echo=exercise(far,null,true);
  const caller=exercise(new Float32Array(far.length),near,false);
  const overlap=exercise(far,near,true);
  t.diagnostic(JSON.stringify({baseline,echo,caller,overlap}));
  assert.ok(baseline.vad.length>0);
  assert.deepEqual(echo.vad,[]);
  assert.equal(echo.packets,baseline.packets);
  assert.ok(overlap.vad[0]>=900 && overlap.vad[0]<=1400);
  assert.ok(Math.abs(overlap.vad[0]-caller.vad[0])<=40);
});
