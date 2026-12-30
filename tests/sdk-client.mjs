import { test } from 'node:test';
import assert from 'node:assert/strict';
import { VoiceClient } from '../sdk/voice.mjs';
import { agentResults } from '../sdk/agent-results.mjs';

const tick = () => new Promise(resolve => setImmediate(resolve));
const mockAudio = () => ({ duration:.2, length:9600, numberOfChannels:1,
  getChannelData:() => new Float32Array(9600).fill(.25) });

function setup(t, overrides = {}) {
  const events = [], sent = [], sockets = [], tracks = [], requests = [], work = [];
  function replace(key, value) {
    const descriptor = Object.getOwnPropertyDescriptor(globalThis,key);
    Object.defineProperty(globalThis, key, {configurable:true,value});
    t.after(() => descriptor ? Object.defineProperty(globalThis,key,descriptor) : delete globalThis[key]);
  }
  replace('isSecureContext',true);
  replace('location',{origin:'https://demo.test'});
  replace('navigator',{mediaDevices:{async getUserMedia() {
    const track = {readyState:'live',stop(){this.readyState='ended';}};
    tracks.push(track);
    return {getTracks:()=>[track], getAudioTracks:()=>[track]};
  }}});
  replace('fetch', async (url, opts) => {
    requests.push({url, opts});
    return {ok:true,status:200, json:async ()=>({ticket:'once-' + requests.length,account:'authorized-account'})};
  });
  replace('AudioContext', class {
    state = 'running';
    audioWorklet = {addModule:async () => {}};
    async resume() {}
    async close(){this.state='closed';}
    async decodeAudioData(){return mockAudio();}
    createMediaStreamSource(){return {connect(){},disconnect(){}};}
    async setSinkId(id) {this.sinkId=id;}
  });
  replace('AudioWorkletNode', class {
    port = {postMessage:m=>work.push(m), close(){}};
    connect(){}
    disconnect(){}
  });
  replace('WebSocket', class {
    constructor(url) {
      this.url=String(url);
      this.readyState=1;
      sockets.push(this);
      queueMicrotask(() => this.onopen());
    }
    send(data){sent.push(typeof data==='string'?JSON.parse(data):data);}
    message(data){this.onmessage({data:data instanceof ArrayBuffer ? data : JSON.stringify(data)});}
    close(code){this.readyState=3; this.onclose({code});}
  });
  const client = new VoiceClient({botId:'bot',key:'private',consent:true,lang:'fr',onEvent:e=>events.push(e),...overrides});
  t.after(() => client.close());
  function microphone() {
    const capture = work.filter(m=>m.op==='record').at(-1).capture;
    client.node.port.onmessage({data:{type:'pcm',capture,pcm:new ArrayBuffer(640),level:.2}});
  }
  async function connect(capabilities = {}) {
    const pending = client.start();
    await tick();
    sockets[0].message({type:'ready',manualAck:!overrides.native,...capabilities});
    await pending;
    return sockets[0];
  }
  function block(id) {
    const ws = sockets.at(-1);
    ws.message({type:'audio',id,mime:'audio/wav',text:'bonjour',turn:5,ms:200,
      phonemes:[{startMs:0,phoneme:'b'}],visemes:{version:1,durationMs:200,cues:[{startMs:0,endMs:50,shape:'closed'}]}});
    ws.message(new ArrayBuffer(320));
  }
  function render(playback,id) {
    client.node.port.onmessage({data:{type:'render',id,playback,start:true,end:true,level:.4,
      positionMs:0,contextTime:10,endTime:10.2}});
  }
  return {client, events, sent, sockets, tracks, requests, work, connect, microphone, block, render};
}

test('permission refusée et consentement manquant, aucune ouverture réseau', async t => {
  const {client,events,sockets,requests} = setup(t);
  navigator.mediaDevices.getUserMedia = async () => {throw new DOMException('Denied','NotAllowedError');};
  await assert.rejects(client.start(),{code:'permission'});
  assert.equal(events.at(-1).state,'closed');
  const denied = new VoiceClient({botId:'bot',key:'private'});
  await assert.rejects(denied.start(),{code:'consent'});
  assert.equal(requests.length,0);
  assert.equal(sockets.length,0);
});

test('fin pendant la demande d’autorisation, libération du micro tardif', async t => {
  const {client,tracks,sockets} = setup(t);
  const old = navigator.mediaDevices.getUserMedia;
  const wait = Promise.withResolvers();
  navigator.mediaDevices.getUserMedia = () => wait.promise;
  const pending = client.start();
  await tick();
  client.close();
  wait.resolve(await old());
  await assert.rejects(pending,{code:'cancelled'});
  assert.equal(tracks[0].readyState,'ended');
  assert.equal(sockets.length,0);
});

test('écoute seulement après trame et accusé, coupure, changement des deux périphériques', async t => {
  const {client,events,sent,tracks,requests,connect,microphone} = setup(t);
  const ws = await connect();
  assert.equal(ws.url,'wss://demo.test/v1/voice/bot');
  assert.equal(requests[0].opts.headers.Authorization,'Bearer private');
  assert.equal(sent[0].ticket,'once-1');
  ws.message({type:'listening'});
  microphone();
  assert.ok(!events.some(e=>e.type==='listening'));
  ws.message({type:'capture_ready'});
  ws.message({type:'listening'});
  assert.equal(events.filter(e=>e.type==='listening').length,1);
  await client.setInput('new-mic');
  assert.equal(tracks[0].readyState,'ended');
  assert.equal(tracks[1].enabled,true);
  assert.equal(sent.at(-1).on,false);
  ws.message({type:'barge_in',ack:sent.at(-2).ack});
  microphone();
  ws.message({type:'listening'});
  assert.equal(events.filter(e=>e.type==='listening').length,2);
  await client.setOutput('headset');
  assert.equal(client.ctx.sinkId,'headset');
  client.mute(true);
  assert.equal(tracks[1].enabled,false);
  client.close();
  assert.equal(tracks[1].readyState,'ended');
});

for (const native of [true,false]) {
  const label = native ? 'Ollobu natif avec accusé' : 'v1 avec accusé par cycle';
  const capabilities = native ? {captureAck:true} : {captureAck:true,captureEpoch:0};

  test(label+' : un reçu retardé ne confirme jamais le micro repris ou remplacé',async t=>{
    const {client,connect,sent,events,microphone,tracks,work}=setup(t,{native});
    const ws=await connect(capabilities);
    const proofs=()=>events.filter(e=>e.type==='listening').map(e=>e.captureEpoch);
    const receipt=captureEpoch=>ws.message({type:'capture_ready',captureEpoch});
    const oldCapture=work.at(-1).capture;
    receipt(0);
    microphone();
    assert.deepEqual(proofs(),[]);
    // The first outbound frame is still unacknowledged when the user mutes.
    client.mute(true);
    const mute=sent.at(-1);
    assert.equal(mute.captureEpoch,1);
    client.mute(false);
    assert.deepEqual(sent.at(-1),{type:'mute',on:false,captureEpoch:2});
    if (!native) ws.message({type:'barge_in',ack:mute.ack});
    client.node.port.onmessage({data:{type:'pcm',capture:oldCapture,pcm:new ArrayBuffer(640)}});
    receipt(2);
    assert.equal(sent.filter(m=>m instanceof ArrayBuffer).length,1);
    microphone();
    for (const epoch of [0,1,3,'2',null,undefined]) receipt(epoch);
    ws.message({type:'listening'});
    ws.message({type:'vad',speaking:true});
    ws.message({type:'capture_ready',captureEpoch:0,turn:99});
    assert.deepEqual(proofs(),[]);
    ws.message({type:'capture_ready',captureEpoch:2,turn:2});
    receipt(2);
    ws.message({type:'listening',captureEpoch:2});
    assert.deepEqual(proofs(),[2]);

    await client.setInput('other');
    assert.equal(tracks[0].readyState,'ended');
    assert.equal(client.listening,false);
    assert.deepEqual(sent.slice(-2).map(m=>[m.type,m.on,m.captureEpoch]),
      [['mute',true,3],['mute',false,4]]);
    if (!native) ws.message({type:'barge_in',ack:sent.at(-2).ack});
    receipt(4);
    microphone();
    receipt(2);
    assert.deepEqual(proofs(),[2]);
    receipt(4);
    assert.deepEqual(proofs(),[2,4]);

    client.interrupt();
    const cut=sent.at(-1);
    assert.equal(cut.type,'interrupt');
    ws.message({type:'barge_in',ack:cut.ack});
    if (native) assert.deepEqual(sent.at(-1),{type:'mute',on:false,captureEpoch:5});
    else assert.equal(cut.captureEpoch,5);
    microphone();
    receipt(4);
    assert.equal(client.listening,false);
    receipt(5);
    assert.deepEqual(proofs(),[2,4,5]);
  });

  test(label+' : reconnexion en sourdine, ancien socket et reprise',async t=>{
    const {client,connect,sent,sockets,microphone,tracks}=setup(t,{native});
    const old=await connect(capabilities);
    microphone();
    old.message({type:'capture_ready',captureEpoch:0});
    assert.equal(client.listening,true);
    client.mute(true);
    old.close(1006);
    await new Promise(resolve=>setTimeout(resolve,560));
    const fresh=sockets[1];
    fresh.message({type:'ready',manualAck:!native,...capabilities});
    assert.deepEqual(sent.at(-1),{type:'mute',on:true,captureEpoch:1});
    await client.setInput('replacement');
    assert.equal(tracks[1].enabled,false);
    microphone();
    assert.equal(sent.filter(m=>m instanceof ArrayBuffer).length,1);
    client.mute(false);
    assert.deepEqual(sent.at(-1),{type:'mute',on:false,captureEpoch:2});
    microphone();
    old.message({type:'capture_ready',captureEpoch:2});
    fresh.message({type:'capture_ready',captureEpoch:0});
    assert.equal(client.listening,false);
    fresh.message({type:'capture_ready',captureEpoch:2});
    assert.equal(client.listening,true);
  });
}

test('ancien v1 sans cycle : garder la barrière manuelle et les reçus historiques',async t=>{
  const {client,connect,sent,microphone}=setup(t);
  const ws=await connect({captureAck:true});
  microphone();
  ws.message({type:'capture_ready'});
  assert.equal(client.listening,true);
  client.mute(true);
  const mute=sent.at(-1);
  client.mute(false);
  assert.equal(mute.captureEpoch,undefined);
  assert.deepEqual(sent.at(-1),{type:'mute',on:false});
  ws.message({type:'capture_ready'});
  assert.equal(client.listening,false);
  ws.message({type:'barge_in',ack:mute.ack});
  microphone();
  ws.message({type:'listening'});
  assert.equal(client.listening,true);
});

test('aperçu sans micro, acquittements après le rendu, phonème et visème au bon instant', async t => {
  const {client,events,sent,tracks,work,connect,block,render} = setup(t,{mode:'preview'});
  await connect();
  client.configure({lang:'en',voice:'flite-slt',speed:1});
  client.preview('Hello!');
  assert.equal(tracks.length,0);
  block(5);
  await tick();
  assert.equal(sent.at(-1).type,'preview');
  assert.ok(events.every(e=>!e.text));
  render(work.at(-1).playback,5);
  assert.deepEqual(sent.slice(-2),[{type:'rendered',id:5},{type:'played',id:5}]);
  assert.equal(events.find(e=>e.type==='level').viseme,'closed');
  assert.equal(events.find(e=>e.type==='phoneme').phoneme,'b');
  assert.ok(events.find(e=>e.type==='rendered').latencyMs >= 0);
  assert.equal(events.at(-1).type,'silence');
});

test('interruption en plein décodage, barge-in spontané et vieux événements refusés', async t => {
  const {client,events,sent,work,connect,block,render} = setup(t);
  const ws = await connect();
  const wait = Promise.withResolvers();
  client.ctx.decodeAudioData=()=>wait.promise;
  block(9);
  await tick();
  client.interrupt();
  const ack = sent.at(-1).ack;
  ws.message({type:'barge_in'});
  ws.message({type:'final',turn:5,text:'tardif'});
  block(10);
  ws.message({type:'barge_in',ack});
  ws.message({type:'vad',turn:6,speaking:true});
  ws.message({type:'partial',turn:5,text:'périmé'});
  wait.resolve(mockAudio());
  await tick();
  render(0,9);
  assert.ok(!work.some(m=>m.op==='queue'));
  assert.ok(!sent.some(m=>m.type==='played'));
  assert.ok(!events.some(e=>e.text));
  block(11);
  await tick();
  assert.ok(!work.some(m=>m.op==='queue'));
});

test('dictée séparée, brouillon seulement',async t => {
  const {client,connect,events,sent} = setup(t,{mode:'dictation'});
  const ws = await connect();
  ws.message({type:'draft',text:'brouillon'});
  ws.message({type:'final',text:'refusé'});
  ws.message({type:'reply',text:'refusé'});
  assert.deepEqual(events.filter(e=>e.text).map(e=>e.text),['brouillon']);
  assert.throws(()=>client.preview('test'),{code:'mode'});
  assert.equal(sent.length,1);
});

test('reconnexion sans rejeu et rotation du ticket, fermeture définitive sur révocation',async t => {
  const {client,connect,events,sent,sockets,microphone,requests} = setup(t);
  const ws = await connect();
  microphone();
  ws.close(1006);
  assert.equal(client.phase,'reconnecting');
  ws.message({type:'draft',text:'tardif'});
  await new Promise(resolve=>setTimeout(resolve,560));
  assert.equal(requests.length,2);
  assert.equal(sent.at(-1).ticket,'once-2');
  sockets[1].message({type:'ready'});
  assert.equal(sent.filter(m=>m instanceof ArrayBuffer).length,1);
  assert.ok(!events.some(e=>e.text));
  sockets[1].close(4403);
  assert.equal(client.phase,'closed');
  assert.equal(events.at(-2).type,'silence');
});

test('Ollobu natif avec cookie, aucun ticket et seul played sur le fil', async t => {
  const {sent,connect,requests,block,work,render} = setup(t,{native:true});
  const ws = await connect();
  assert.equal(ws.url,'wss://demo.test/api/voice/bot');
  assert.equal(requests.length,0);
  assert.deepEqual(sent[0],{type:'hello',sampleRate:16000,lang:'fr'});
  block(1);
  await tick();
  render(work.at(-1).playback,1);
  assert.deepEqual(sent.slice(1),[{type:'played',id:1}]);
});

test('serveur natif ancien, VAD confirmée et distinction des événements produits localement', async t => {
  const {events,connect,microphone,client,sent} = setup(t,{native:true});
  const ws = await connect();
  ws.message({type:'vad',speaking:true});
  ws.message({type:'rendered',id:10});
  ws.message({type:'played',id:10});
  assert.ok(!events.some(e=>['listening','rendered','played'].includes(e.type)));
  microphone();
  ws.message({type:'capture_ready',captureEpoch:0});
  ws.message({type:'listening'});
  assert.equal(client.listening,false);
  ws.message({type:'vad',speaking:true,atMs:241});
  assert.equal(events.at(-2).type,'listening');
  assert.equal(events.at(-2).evidence,'vad');
  assert.equal(events.at(-1).serverAtMs,241);
  await client.setInput('new-mic');
  assert.deepEqual(sent.slice(-2),[{type:'mute',on:true},{type:'mute',on:false}]);
  ws.message({type:'vad',speaking:true});
  assert.equal(client.listening,false);
  microphone();
  ws.message({type:'vad',speaking:true});
  assert.equal(client.listening,true);
});

test('la déconnexion du micro coupe le canal et interdit les trames tardives', async t => {
  const {client,connect,tracks,events,microphone,sent} = setup(t);
  const ws=await connect();
  tracks[0].onended();
  assert.equal(client.phase,'closed');
  assert.ok(events.some(e=>e.code==='device'));
  ws.message({type:'final',text:'périmé'});
  microphone();
  assert.equal(sent.at(-1).type,'bye');
  assert.ok(!events.some(e=>e.text));
});

test('protection écho v1 locale et purge du microphone à la fermeture',async t=>{
  const {client,connect,work,sent,events}=setup(t);
  await connect();
  const record=work.at(-1);
  assert.equal(record.echoGuard,true);
  assert.ok(!('echoGuard' in sent[0]));
  client.node.port.onmessage({data:{type:'pcm',capture:record.capture,pcm:new ArrayBuffer(640),level:.001,echoDelayMs:51}});
  assert.equal(events.at(-1).echoDelayMs,51);
  client.close();
  assert.equal(work.at(-1).capture,0);
});

for (const opts of [{mode:'dictation'},{native:true},{echoGuard:false}]) {
  test('flux inchangé pour '+JSON.stringify(opts),async t=>{
    const {connect,work}=setup(t,opts);
    await connect();
    assert.equal(work.at(-1).echoGuard,false);
  });
}

test('profil v1 transmis, compte issu du ticket uniquement et absent de la configuration',async t=>{
  const {client,sent,events,sockets}=setup(t,{profile:'gentle'});
  const handshake=client.start();
  await tick();
  sockets[0].message({type:'ready',account:'untrusted'});
  assert.equal((await handshake).account,'authorized-account');
  assert.equal(events.at(-1).account,'authorized-account');
  assert.equal(sent[0].profile,'gentle');
  client.configure({profile:'bright',account:'untrusted'});
  assert.equal(sent.at(-1).profile,'bright');
  assert.ok(sent.every(m=>!('account' in m)));
});

test('un ticket fourni par l’hôte ne confère aucune identité issue du WebSocket',async t=>{
  const {client,events,sockets}=setup(t,{getTicket:async()=> 'host-ticket'});
  const handshake=client.start();
  await tick();
  sockets[0].message({type:'ready',account:'untrusted'});
  await handshake;
  assert.equal(events.at(-1).account,undefined);
});

test('la demande de ticket v1 et le hello décrivent le même mode',async t=>{
  for (const mode of ['call','preview','dictation']) {
    await t.test(mode,async t=>{
      const {connect,requests,sent}=setup(t,{mode});
      await connect();
      assert.deepEqual(JSON.parse(requests[0].opts.body),{botId:'bot',consent:true,mode});
      assert.equal(sent[0].mode,mode);
      assert.ok(!('direct' in sent[0]));
    });
  }
});

test('la demande de ticket déléguée inclut le mode direct',async t=>{
  let received;
  const {connect,requests,sent}=setup(t,{direct:true,lang:'en',
    getTicket:async body=>{received=body;return 'once';}});
  await connect();
  assert.deepEqual(received,{botId:'bot',mode:'call',direct:true,consent:true});
  assert.equal(requests.length,0);
  assert.equal(sent[0].direct,true);
});

test('un ready d’un autre mode ne déclenche pas la capture',async t=>{
  const {client,sockets,events,work}=setup(t,{mode:'dictation'});
  const handshake=client.start();
  await tick();
  sockets[0].message({type:'ready',mode:'call'});
  await assert.rejects(handshake);
  assert.ok(!events.some(e=>e.type==='ready'));
  assert.ok(!work.some(e=>e.op==='record' && e.capture));
});

test('le rendu natif atteste seulement la file reçue et tient compte du prochain en-tête',async t=>{
  const {client,sockets,events,work,block,render}=setup(t,{native:true});
  const handshake=client.start();
  await tick();
  const ws=sockets[0];
  ws.message({type:'ready',callId:'abc',account:'foreign',botId:'foreign',native:false});
  assert.deepEqual(await handshake,{type:'ready',callId:'abc',account:undefined,botId:'bot',native:true,mode:'call'});
  ws.message({type:'outputPending',id:55});
  ws.message({type:'played',id:55,queueEmpty:true});
  block(1);
  await tick();
  ws.message({type:'audio',id:2,mime:'audio/wav'});
  render(work.at(-1).playback,1);
  assert.equal(events.find(e=>e.type==='played').queueEmpty,false);
  assert.deepEqual(events.filter(e=>e.type==='outputPending').map(e=>e.id),[1,2]);
  const decode=Promise.withResolvers();
  client.ctx.decodeAudioData=()=>decode.promise;
  ws.message(new ArrayBuffer(320));
  await tick();
  assert.equal(events.filter(e=>e.type==='played').length,1);
  decode.resolve(mockAudio());
  await tick();
  render(work.at(-1).playback,2);
  assert.equal(events.filter(e=>e.type==='played').at(-1).queueEmpty,true);
  assert.ok(!events.some(e=>e.type==='drained'));
});

test('liaison native complète, interruption pendant le décodage et reprise sans notification tardive',async t=>{
  const account='host', botId='bot', callId='live';
  const display=[], ordinary=[];
  const sink=agentResults({account,botId,quietMs:0,onResult:e=>ordinary.push(e),
    onNativeVisual:e=>display.push(e)});
  t.after(()=>sink.close());
  const {client,sockets,microphone,work,block,render}=setup(t,{native:true,onEvent:sink.observe});
  const handshake=client.start();
  await tick();
  const ws=sockets[0];
  ws.message({type:'ready',callId});
  await handshake;
  const scope={account,botId,callId};
  assert.equal(sink.attach({...scope,id:'early'},'privé'),false);
  microphone();
  ws.message({type:'vad',speaking:true});
  assert.ok(sink.attach({...scope,id:'first'},'annulé'));
  ws.message({type:'vad',speaking:false});
  ws.message({type:'final',text:'bonjour'});
  const delayed=Promise.withResolvers();
  client.ctx.decodeAudioData=()=>delayed.promise;
  block(1);
  await tick();
  ws.message({type:'barge_in'});
  delayed.resolve(mockAudio());
  await tick();
  render(0,1);
  assert.equal(display.length,0);
  ws.message({type:'vad',speaking:true});
  assert.ok(sink.attach({...scope,id:'second'},'à afficher'));
  ws.message({type:'vad',speaking:false});
  ws.message({type:'final',text:'nouvelle demande'});
  block(2);
  await tick();
  assert.equal(display.length,0);
  render(work.at(-1).playback,2);
  assert.deepEqual(display,[{...scope,id:'second',text:'à afficher',evidence:'localQueueEmpty'}]);
  assert.deepEqual(ordinary,[]);
});

test('refus confirmé par le navigateur malgré une erreur de capture générique', async t => {
  const {client,requests} = setup(t);
  navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('Unavailable','NotSupportedError'); };
  navigator.permissions = { query: async ({name}) => {
    assert.equal(name,'microphone');
    return {state:'denied'};
  }};
  await assert.rejects(client.start(), {code:'permission'});
  assert.equal(requests.length,0);
});

test('la suspension locale masque le texte en avance sans couper le micro ni annuler au serveur',async t=>{
  const {client,events,sent,work,connect,block,microphone,render}=setup(t);
  const ws=await connect();
  const record=work.filter(m=>m.op==='record').at(-1);
  assert.equal(record.localBargeIn,true);
  block(1);
  await tick();
  const hold={type:'hold',id:1,playback:0,capture:record.capture,paused:true,contextTime:10,positionMs:30};
  client.node.port.onmessage({data:hold});
  client.node.port.onmessage({data:hold});
  assert.equal(events.filter(e=>e.type==='playbackPaused').length,1);
  assert.equal(events.at(-1).turn,5);
  assert.equal(events.at(-1).positionMs,30);
  ws.message({type:'reply',turn:5,text:'seconde phrase'});
  ws.message({type:'playbackResumed'});
  render(0,1);
  microphone();
  assert.ok(sent.at(-1) instanceof ArrayBuffer);
  assert.ok(!sent.some(m=>['played','interrupt','rendered'].includes(m.type)));
  assert.ok(!events.some(e=>e.text || e.type==='playbackResumed'));
  client.node.port.onmessage({data:{...hold,paused:false,contextTime:10.1}});
  assert.equal(events.at(-2).type,'playbackResumed');
  assert.equal(events.at(-1).text,'seconde phrase');
  render(0,1);
  assert.equal(events.at(-2).type,'played');
});

test('annulation du tour suspendu, aucun retour tardif même à numéro de tour inchangé',async t=>{
  const {client,events,work,connect,block,render}=setup(t);
  const ws=await connect();
  const record=work.filter(m=>m.op==='record').at(-1);
  block(1);
  await tick();
  const hold={type:'hold',id:1,playback:0,capture:record.capture,paused:true,contextTime:10,positionMs:30};
  client.node.port.onmessage({data:hold});
  ws.message({type:'reply',turn:5,text:'à supprimer'});
  ws.message({type:'barge_in',turn:5});
  client.node.port.onmessage({data:{...hold,paused:false}});
  ws.message({type:'partial',turn:5,text:'à supprimer'});
  ws.message({type:'final',turn:5,text:'à supprimer'});
  ws.message({type:'reply',turn:5,text:'à supprimer'});
  ws.message({type:'drained',turn:5,renderConfirmed:true});
  block(2);
  await tick();
  render(0,1);
  assert.ok(!events.some(e=>e.text || ['playbackResumed','drained','played'].includes(e.type)));
  assert.deepEqual(work.filter(m=>m.op==='queue').map(m=>m.id),[1]);
  ws.message({type:'vad',turn:6,speaking:true});
  ws.message({type:'final',turn:6,text:'correction'});
  assert.equal(events.at(-1).text,'correction');
});

test('une nouvelle prise de parole invalide la génération précédente même sans barge_in',async t=>{
  const {events,work,connect,block,render}=setup(t);
  const ws=await connect();
  block(1);
  await tick();
  ws.message({type:'vad',turn:6,speaking:true});
  assert.equal(work.at(-1).op,'flush');
  render(0,1);
  assert.ok(!events.some(e=>e.type==='played'));
  ws.message({type:'final',turn:6,text:'nouveau tour'});
  assert.equal(events.at(-1).text,'nouveau tour');
});

test('la suspension locale concerne exclusivement les appels v1 et reste désactivable',async t=>{
  for(const options of [{native:true},{mode:'dictation'},{mode:'preview'},{localBargeIn:false}]) {
    const {work,connect}=setup(t,options);
    await connect();
    assert.ok(!work.some(m=>m.op==='record' && m.localBargeIn));
  }
});

test('le PC choisi est limité au ticket, sans identifiant dans les trames audio', async t => {
  const pcId='8c'.repeat(16);
  const {connect,requests,sent} = setup(t,{pcId,mode:'call'});
  await connect();
  assert.equal(JSON.parse(requests[0].opts.body).pcId,pcId);
  assert.equal(JSON.stringify(sent).includes(pcId),false);
  for (const options of [{mode:'preview'},{mode:'dictation'},{native:true},{direct:true},{pcId:'abc'}]) {
    assert.throws(()=> new VoiceClient({botId:'bot',mode:'call',pcId,...options}),/Association/);
  }
});

test('le transfert de son exige un choix explicite et ne sort pas du ticket',async t=>{
  const pcId='b'.repeat(32);
  for (const opts of [{pcAudio:true},{pcId,pcAudio:1},{pcId,pcAudio:'false'}])
    assert.throws(()=> new VoiceClient({botId:'bot',mode:'call',...opts}),/audio/);
  const {connect,requests,sent} = setup(t,{pcId,pcAudio:true,mode:'call'});
  await connect();
  assert.equal(JSON.parse(requests[0].opts.body).pcAudio,true);
  assert.equal(JSON.stringify(sent).includes('pcAudio'),false);
});
