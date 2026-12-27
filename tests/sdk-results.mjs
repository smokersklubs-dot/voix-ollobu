import {test} from 'node:test';
import assert from 'node:assert/strict';
import {agentResults} from '../sdk/agent-results.mjs';

const owner={botId:'marin',account:'owner',callId:'abc',id:'r-1'};
function example(t) {
  const out=[], problems=[];
  const ctl=agentResults({...owner, quietMs:0, onResult:e=>out.push(e.text), onUnavailable:e=>problems.push(e.id)});
  ctl.observe({type:'ready',mode:'call',callId:owner.callId});
  ctl.observe({type:'listening'});
  t.after(()=>ctl.close());
  return {ctl,out,problems};
}

test('retient le résultat jusqu’à la fin du son confirmé, même entre deux propositions',async t=>{
  const {ctl,out}=example(t);
  ctl.observe({type:'vad', speaking:true});
  assert.ok(ctl.attach(owner,Promise.resolve('résultat')));
  await Promise.resolve();
  for(const e of [{type:'vad',speaking:false},{type:'reply'},{type:'signal'},{type:'silence'},
    {type:'drained',renderConfirmed:false}]) ctl.observe(e);
  assert.deepEqual(out,[]);
  ctl.observe({type:'drained',renderConfirmed:true});
  assert.deepEqual(out,['résultat']);
  assert.equal(ctl.attach(owner,'doublon'),false);
});

test('refuse un résultat d’un autre compte, appel, compagnon ou mode',t=>{
  const {ctl}=example(t);
  for(const wrong of [{botId:'b'},{account:'x'},{callId:'wrong'},{id:'a b'}])
    assert.equal(ctl.attach({...owner,...wrong},'secret'),false);
  for(const mode of ['dictation','preview',null]) {
    ctl.observe({type:'ready',mode,callId:owner.callId});
    ctl.observe({type:'listening'});
    assert.equal(ctl.attach(owner,'secret'),false);
  }
});

test('annule une notification tardive après interruption, sourdine ou fermeture',async t=>{
  for(const type of ['interrupted','barge_in','muted','status','error','suspended']){
    const {ctl,out}=example(t);
    const task=Promise.withResolvers();
    assert.ok(ctl.attach(owner,task.promise));
    ctl.observe({type});
    task.resolve('trop tard');
    await Promise.resolve();
    ctl.observe({type:'drained',renderConfirmed:true});
    assert.deepEqual(out,[]);
  }
});

test('aucun texte privé en cas de panne ou de résultat trop long',async t=>{
  const {ctl,out,problems}=example(t);
  ctl.attach(owner,Promise.reject(Error('secret')));
  ctl.attach({...owner,id:'r2'},'X'.repeat(501));
  await Promise.resolve();
  assert.deepEqual(problems,['r-1','r2']);
  assert.deepEqual(out,[]);
});

test('limite les tâches en vol et oublie le résultat annulé',async t=>{
  const {ctl,out}=example(t);
  ctl.observe({type:'vad',speaking:true});
  for(let i=1;i<=4;i++)assert.ok(ctl.attach({...owner,id:'job'+i},'ok'));
  assert.equal(ctl.attach({...owner,id:'job5'},'non'),false);
  for(let i=1;i<=4;i++)assert.ok(ctl.cancel('job'+i));
  await Promise.resolve();
  ctl.observe({type:'drained',renderConfirmed:true});
  assert.deepEqual(out,[]);
});

function nativeExample(t, {optIn=true,quietMs=0}={}) {
  const visual=[], ordinary=[];
  const gate=agentResults({...owner, quietMs, onResult:e=>ordinary.push(e),
    onUnavailable:e=>ordinary.push(e), onNativeVisual:optIn ? e=>visual.push(e) : undefined});
  const send=(type,fields={})=>gate.observe({type,...fields});
  const start=(fields={})=>{
    send('ready',{native:true,mode:'call',botId:owner.botId,callId:owner.callId,...fields});
    send('listening');
    send('vad',{speaking:true});
  };
  function finish(id=1) {
    send('outputPending',{id});
    send('rendered',{id});
    send('played',{id,queueEmpty:true});
  }
  t.after(()=>gate.close());
  start();
  return {gate,visual,ordinary,send,start,finish};
}

test('la file vide native ne sollicite jamais les rappels généraux sans accord visuel',async t=>{
  const {gate,visual,ordinary,send,finish}=nativeExample(t,{optIn:false});
  assert.equal(gate.attach(owner,'privé'),false);
  send('final');
  finish();
  send('drained',{renderConfirmed:true});
  await Promise.resolve();
  assert.deepEqual([ordinary,visual],[[],[]]);
});

test('affichage natif explicite après final, en-tête, rendu réel et dernier played',async t=>{
  const {gate,visual,ordinary,send,finish}=nativeExample(t);
  assert.ok(gate.attach(owner,'en attente'));
  await Promise.resolve();
  finish(1); // audio autonome avant transcription
  send('final');
  send('drained',{renderConfirmed:true});
  send('silence');
  send('outputPending',{id:2});
  send('played',{id:2,queueEmpty:true}); // pas encore rendu
  send('rendered',{id:2});
  send('outputPending',{id:3}); // nouveau WAV en attente de son binaire
  send('played',{id:2,queueEmpty:true});
  send('rendered',{id:3});
  send('played',{id:3,queueEmpty:false});
  assert.deepEqual([ordinary,visual],[[],[]]);
  finish(4);
  assert.deepEqual(visual,[{...owner,text:'en attente',evidence:'localQueueEmpty'}]);
  assert.deepEqual(ordinary,[]);
});

test('les preuves natives sont invalidées par un nouvel en-tête pendant la pause',async t=>{
  const {gate,visual,ordinary,send,finish}=nativeExample(t,{quietMs:20});
  send('final');
  assert.ok(gate.attach(owner,'résumé'));
  await Promise.resolve();
  finish(1);
  send('outputPending',{id:2});
  await new Promise(resolve=>setTimeout(resolve,35));
  assert.deepEqual(visual,[]);
  send('rendered',{id:2});
  send('played',{id:2,queueEmpty:true});
  await new Promise(resolve=>setTimeout(resolve,35));
  assert.equal(visual.length,1);
  assert.deepEqual(ordinary,[]);
});

test('aucune restitution native tardive après annulation, changement de tour ou révocation',async t=>{
  for (const reason of ['barge_in','interrupted','muted','vad','status','notice','error','suspended','ready','close']) {
    const {gate,visual,ordinary,send,start,finish}=nativeExample(t);
    const task=Promise.withResolvers();
    assert.ok(gate.attach(owner,task.promise));
    send('final');
    finish(1);
    if(reason==='close') { gate.close();start();assert.equal(gate.attach(owner,'nouveau'),false); }
    else if(reason==='ready') start({callId:'other'});
    else send(reason,{speaking:true});
    task.resolve('périmé');
    await Promise.resolve();
    send('final');
    finish(2);
    assert.deepEqual([ordinary,visual],[[],[]],reason);
  }
});

test('les identifiants reçus sur ready doivent correspondre à la portée locale',t=>{
  const {gate,start}=nativeExample(t);
  for (const values of [{botId:'other'},{account:'other'},{mode:'preview'},{callId:''}]) {
    start(values);
    assert.equal(gate.attach(owner,'refusé'),false);
  }
});
