import test from 'node:test';
import assert from 'node:assert/strict';
import {setImmediate as tick} from 'node:timers/promises';
import {VoiceClient,createTicketProvider} from '../sdk/index.mjs';

const request = {botId:'atelier', mode:'call', consent:true};
const token = 'A'.repeat(43);

function replace(t,key,value) {
  const descriptor = Object.getOwnPropertyDescriptor(globalThis,key);
  Object.defineProperty(globalThis,key,{configurable:true,value});
  t.after(() => descriptor ? Object.defineProperty(globalThis,key,descriptor) : delete globalThis[key]);
}

test('cookie de même origine, sans compte, texte ou clé dans le corps du ticket', async t=>{
  const calls=[];
  replace(t,'fetch',async (url,options)=>{
    calls.push({url,options});
    return Response.json({ticket:token});
  });
  const provider=createTicketProvider();
  const controller=new AbortController();
  assert.equal(await provider({...request,account:'other',text:'private',key:'ignored'},controller.signal),token);
  const [{url,options}]=calls;
  assert.equal(url,'/api/voice/ticket');
  assert.equal(options.credentials,'same-origin');
  assert.equal(options.mode,'same-origin');
  assert.equal(options.cache,'no-store');
  assert.equal(options.redirect,'error');
  assert.equal(options.signal,controller.signal);
  assert.deepEqual(options.headers,{'Content-Type':'application/json'});
  assert.deepEqual(JSON.parse(options.body),request);
  for(const extra of [{consent:1},{botId:'a/b'},{mode:'other'},{direct:true}])
    await assert.rejects(provider({...request,...extra},controller.signal),{code:'auth'});
  controller.abort();
  await assert.rejects(provider(request,controller.signal),{code:'network'});
  assert.equal(calls.length,1);
});

test('réponses invalides, refus et quotas ne divulguent pas le contenu du serveur', async t=>{
  const replies=[
    Response.json({ticket:token,account:'private'}),
    Response.json({ticket:' '}),
    Response.json({ticket:token},{status:403}),
    Response.json({ticket:token},{status:429}),
    Response.json({ticket:token},{status:503})
  ];
  replace(t,'fetch',async()=>replies.shift());
  for(const code of ['auth','auth','auth','quota','network']){
    const client=new VoiceClient({...request,getTicket:createTicketProvider()});
    await assert.rejects(client._ticket(),e=>e.code===code&&!/private|AAAAAA/.test(e.message));
    client.close();
  }
  for(const [cause,code] of [['auth','auth'], ['quota','quota'],['unexpected','network']]){
    const client=new VoiceClient({...request,getTicket:async()=>{
      throw Object.assign(new Error('private: '+token),{code:cause});
    }});
    await assert.rejects(client._ticket(),e=>e.code===code&&!/private|AAAAAA/.test(e.message));
    client.close();
  }
});

function browser(t,getTicket) {
  const sockets=[], tracks=[], events=[];
  replace(t,'isSecureContext',true);
  replace(t,'location',{origin:'https://app.example.test'});
  replace(t,'navigator',{mediaDevices:{async getUserMedia(){
    const track={readyState:'live',stop(){this.readyState='ended'}};
    tracks.push(track);
    return {getTracks:()=>[track],getAudioTracks:()=>[track]};
  }}});
  replace(t,'AudioContext',class {
    state='running';
    audioWorklet={addModule:async()=>{}};
    async resume(){}
    async close(){this.state='closed';}
    createMediaStreamSource(){return {connect(){},disconnect(){}};}
  });
  replace(t,'AudioWorkletNode',class{
    port={postMessage(){},close(){}};
    connect(){}
    disconnect(){}
  });
  replace(t,'WebSocket',class{
    readyState=1;
    constructor(url){
      this.url=String(url);
      sockets.push(this);
      queueMicrotask(()=>this.onopen());
    }
    send(data){
      const hello=JSON.parse(data);
      if(hello.type==='hello'){
        this.hello=hello;
        this.onmessage({data:JSON.stringify({type:'ready',mode:hello.mode})});
      }
    }
    close(code){this.readyState=3;this.onclose({code});}
  });
  const client=new VoiceClient({...request,getTicket,onEvent:e=>events.push(e)});
  t.after(()=>client.close());
  return {client,sockets,tracks,events};
}

for (const action of ['close', 'throw']) {
  test(`start rejette si le gestionnaire ready effectue ${action}`, async t=>{
    const {client,tracks,sockets}=browser(t,async()=>token);
    const errors=[];
    replace(t,'reportError',error=>errors.push(error));
    const exception=new Error('vue démontée');
    client.onEvent=event=>{
      if(event.type!=='ready') return;
      if(action==='throw') throw exception;
      client.close();
    };
    await assert.rejects(client.start(),{code:'cancelled'});
    assert.equal(client.phase,'closed');
    assert.equal(tracks[0].readyState,'ended');
    assert.equal(sockets[0].readyState,3);
    assert.deepEqual(errors,action==='throw' ? [exception] : []);
  });
}

test('fermer annule immédiatement un fournisseur bloqué, même s’il ignore le signal',async t=>{
  let finish, signal;
  const {client,sockets,tracks}=browser(t,(_,s)=>{
    signal=s;
    return new Promise(resolve=>{finish=resolve;});
  });
  const start=client.start();
  await tick();
  assert.equal(signal.aborted,false);
  client.close();
  await assert.rejects(start,{code:'cancelled'});
  assert.equal(signal.aborted,true);
  assert.equal(tracks[0].readyState,'ended');
  finish(token);
  await tick();
  assert.equal(sockets.length,0);
});

test('un ticket hors délai ne démarre pas le transport et libère le micro',async t=>{
  let finish,expire,signal;
  const original=globalThis.setTimeout;
  replace(t,'setTimeout',(fn,ms,...rest)=>{
    if(ms===8000) {expire=fn; return;}
    return original(fn,ms,...rest);
  });
  const {client,sockets,tracks,events}=browser(t,(_,s)=>{
    signal=s;
    return new Promise(resolve=>{finish=resolve;});
  });
  const start=client.start();
  await tick();
  expire();
  await assert.rejects(start,{code:'network'});
  assert.equal(signal.aborted,true);
  assert.equal(tracks[0].readyState,'ended');
  finish(token);
  await tick();
  assert.equal(sockets.length,0);
  assert.equal(events.at(-1).state,'closed');
});

test('chaque reconnexion obtient un nouveau ticket et la révocation met fin à l’appel',async t=>{
  const replies=[Response.json({ticket:token}), Response.json({ticket:'B'.repeat(43)}),
    Response.json({account:'private'},{status:403})];
  replace(t,'fetch',async()=>replies.shift());
  const original=globalThis.setTimeout;
  replace(t,'setTimeout',(fn,ms,...rest)=>original(fn,ms===500?0:ms,...rest));
  const {client,sockets,tracks,events}=browser(t,createTicketProvider());
  await client.start();
  assert.equal(sockets[0].hello.ticket,token);
  for (let i=0;i<2;++i){
    sockets[i].close(1006);
    assert.equal(tracks[0].enabled,false);
    for(let n=0;n<100 && client.phase==='reconnecting';++n) await new Promise(resolve=>original(resolve,5));
    if(i===0){
      assert.equal(sockets[1].hello.ticket,'B'.repeat(43));
      assert.equal(sockets[1].url,'wss://app.example.test/v1/voice/atelier');
    }
  }
  assert.equal(client.phase,'closed');
  assert.equal(tracks[0].readyState,'ended');
  assert.equal(replies.length,0);
  assert.equal(sockets.length,2);
  assert.ok(events.some(e=>e.type==='error'&&e.code==='auth'));
  assert.ok(!JSON.stringify(events).includes(token));
});
