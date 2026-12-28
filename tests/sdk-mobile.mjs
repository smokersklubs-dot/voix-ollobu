import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate as tick } from 'node:timers/promises';
import { VoiceClient } from '../sdk/voice.mjs';
import { createDeviceCheck } from '../sdk/device-check.mjs';
import { validate, deviceMatrix } from './device-matrix.mjs';

async function phone(t, options={}) {
  const events=[], sockets=[], work=[], review=createDeviceCheck();
  const window=new EventTarget(), document=new EventTarget(), devices=new EventTarget();
  let tickets=0;
  document.visibilityState='visible';
  devices.getUserMedia=async ()=>{
    const track={readyState:'live',muted:false,stop(){ this.readyState='ended'; }};
    return {getTracks:()=>[track],getAudioTracks:()=>[track]};
  };
  class Context extends EventTarget {
    state='running';
    audioWorklet={addModule:async()=>{}};
    createMediaStreamSource(){return {connect(){},disconnect(){}};}
    async resume(){this.state='running';}
    async setSinkId(id){this.sinkId=id;}
    async close(){this.state='closed';}
  }
  class Worklet {
    port={postMessage:m=>work.push(m),close(){}};
    connect(){}
    disconnect(){}
  }
  class Socket {
    readyState=1;
    sent=[];
    constructor(){sockets.push(this);queueMicrotask(()=>this.onopen());}
    send(data){this.sent.push(typeof data==='string'?JSON.parse(data):data);}
    message(data){this.onmessage({data:JSON.stringify(data)});}
    close(code){this.readyState=3;this.onclose({code});}
    ready(){this.message({type:'ready',captureEpoch:0,manualAck:true});}
  }
  for(const [key,value] of Object.entries({
    navigator:{userAgent:'Mozilla/5.0 (iPhone)',mediaDevices:devices},isSecureContext:true,
    document,addEventListener:window.addEventListener.bind(window),location:{origin:'https://test.invalid'},
    WebSocket:Socket,AudioWorkletNode:Worklet,AudioContext:Context
  })){
    const old=Object.getOwnPropertyDescriptor(globalThis,key);
    Object.defineProperty(globalThis,key,{value,configurable:true});
    t.after(()=>old?Object.defineProperty(globalThis,key,old):delete globalThis[key]);
  }
  const client=new VoiceClient({botId:'mobile',consent:true,getTicket:async()=>'single-'+(++tickets),
    onEvent:e=>{events.push(e);review.handle(e);},...options});
  t.after(()=>client.close());
  function pcm(capture=client.capture){
    client.node.port.onmessage({data:{type:'pcm',capture,pcm:new ArrayBuffer(640),level:.2}});
  }
  function hide(hidden){
    document.visibilityState=hidden?'hidden':'visible';
    document.dispatchEvent(new Event('visibilitychange'));
  }
  async function reconnect(){
    await new Promise(resolve=>setTimeout(resolve,10));
    sockets.at(-1).ready();
    return sockets.at(-1);
  }
  const pending=client.start();
  await tick();
  const ws=sockets[0];
  ws.ready();
  await pending;
  pcm();
  ws.message({type:'capture_ready',captureEpoch:0});
  assert.equal(client.listening,true);
  return {client,ws,sockets,events,work,review,devices,window,hide,pcm,reconnect,
    track:client.stream.getAudioTracks()[0],ctx:client.ctx};
}

test('piste muette, appel système et arrière-plan imbriqués, preuve fraîche obligatoire',async t=>{
  const {client,ctx,track,ws,events,sockets,review,hide,reconnect,pcm}=await phone(t);
  const old=client.capture;
  track.muted=true;
  track.onmute();
  assert.equal(client.listening,false);
  assert.equal(client.phase,'reconnecting');
  assert.equal(ws.readyState,3);
  assert.equal(track.enabled,false);
  ctx.state='interrupted';
  ctx.onstatechange();
  hide(true);
  ws.message({type:'reply',turn:4,text:'secret'});
  ws.message({type:'capture_ready',captureEpoch:0});
  track.muted=false;
  track.onunmute();
  ctx.state='running';
  ctx.onstatechange();
  await tick();
  assert.equal(sockets.length,1);
  hide(false);
  const fresh=await reconnect();
  assert.equal(sockets.length,2);
  assert.notEqual(ws.sent[0].ticket,fresh.sent[0].ticket);
  pcm(old);
  fresh.message({type:'capture_ready',captureEpoch:0});
  assert.equal(fresh.sent.length,1);
  assert.equal(client.listening,false);
  pcm();
  ws.message({type:'capture_ready',captureEpoch:0});
  assert.equal(client.listening,false);
  fresh.message({type:'capture_ready',captureEpoch:0});
  assert.equal(client.listening,true);
  assert.equal(events.some(e=>e.text),false);
  const {recovery}=review.report();
  assert.equal(recovery.resumedAfterBackground,1);
  assert.equal(recovery.context,1);
  assert.equal(recovery.track,1);
  validate(review.report());
});

test('sourdine volontaire conservée et aucun rejeu après changement de réseau',async t=>{
  const {client,track,window,pcm,reconnect}=await phone(t);
  client.mute(true);
  window.dispatchEvent(new Event('offline'));
  window.dispatchEvent(new Event('online'));
  const ws=await reconnect();
  assert.equal(track.enabled,false);
  pcm();
  ws.message({type:'capture_ready',captureEpoch:1});
  assert.equal(client.listening,false);
  assert.deepEqual(ws.sent.at(-1),{type:'mute',on:true,captureEpoch:1});
  client.mute(false);
  pcm();
  ws.message({type:'capture_ready',captureEpoch:2});
  assert.equal(client.listening,true);
});

test('débranchement de la sortie choisie, arrêt et aucune fuite d’identifiant',async t=>{
  const {client,ctx,track,work,events,review}=await phone(t);
  await client.setOutput('private-headset');
  ctx.sinkId='';
  ctx.dispatchEvent(new Event('sinkchange'));
  assert.equal(client.phase,'closed');
  assert.equal(track.readyState,'ended');
  assert.equal(work.filter(m=>m.op==='route').length,2);
  assert.ok(events.some(e=>e.code==='output'));
  assert.ok(!JSON.stringify([review.report(),events]).includes('private-headset'));
});

test('inventaire périmé ignoré, perte effective du micro choisi et fermeture',async t=>{
  const {client,devices,events}=await phone(t,{inputId:'private-mic'});
  const delayed=Promise.withResolvers();
  devices.enumerateDevices=()=>delayed.promise;
  devices.dispatchEvent(new Event('devicechange'));
  devices.enumerateDevices=async()=>[{kind:'audioinput',deviceId:'private-mic'}];
  devices.dispatchEvent(new Event('devicechange'));
  delayed.resolve([]);
  await tick();
  assert.equal(client.phase,'ready');
  devices.enumerateDevices=async()=>[];
  devices.dispatchEvent(new Event('devicechange'));
  await tick();
  assert.equal(client.phase,'closed');
  assert.ok(events.some(e=>e.code==='device'));
  assert.ok(!JSON.stringify(events).includes('private-mic'));
});

test('page quittée, retrait des abonnements et abandon de la reprise',async t=>{
  const {client,devices,window,events,hide,sockets,track}=await phone(t);
  hide(true);
  window.dispatchEvent(new Event('pagehide'));
  const count=events.length;
  hide(false);
  devices.dispatchEvent(new Event('devicechange'));
  window.dispatchEvent(new Event('online'));
  await tick();
  assert.equal(client.phase,'closed');
  assert.equal(events.length,count);
  assert.equal(sockets.length,1);
  assert.equal(track.readyState,'ended');
});

test('après gel long du système, seule une nouvelle action autorise un appel',async t=>{
  const {client,hide,events}=await phone(t);
  const now=Date.now();
  hide(true);
  t.mock.method(Date,'now',()=>now+31000);
  hide(false);
  assert.equal(client.phase,'closed');
  assert.ok(events.some(e=>e.code==='suspended'));
});

test('reprise désactivée, piste perdue et fermeture sans nouvelle tentative',async t=>{
  const {client,track,sockets}=await phone(t,{autoReconnect:false});
  track.muted=true;
  track.onmute();
  assert.equal(client.phase,'closed');
  assert.equal(sockets.length,1);
});

test('collecteur mobile, reprise prouvée après retour et compatibilité des exports v1',()=>{
  const check=createDeviceCheck();
  const send=(type,props={})=>check.handle({type,...props});
  const sample=()=>({...check.report(),platform:'android'});
  const missing=data=>deviceMatrix([data]).rows.find(r=>r.platform==='android').unresolved;
  check.review('physicalDevice','pass');
  check.review('background','pass');
  send('ready',{mode:'call'});
  send('level',{source:'input'});
  send('listening');
  send('suspended',{source:'background'});
  send('status',{state:'reconnecting'});
  send('restored',{source:'background'});
  send('ready',{mode:'call'});
  assert.ok(missing(sample()).includes('background'));
  send('level',{source:'input'});
  send('listening');
  assert.ok(!missing(sample()).includes('background'));
  const v2={...sample(),schema:'voix-ollobu-device/2'};
  delete v2.animation.distinctVisemes;
  delete v2.animation.restAfterPlayback;
  validate(v2);
  const v1={...v2,schema:'voix-ollobu-device/1'};
  delete v1.recovery;
  assert.ok(missing(v1).includes('background'));
  const tampered=sample();
  tampered.recovery.resumedAfterBackground=2;
  assert.throws(()=>validate(tampered),TypeError);
  const injected=sample();
  injected.recovery.serial=1337;
  assert.throws(()=>validate(injected),TypeError);
});
