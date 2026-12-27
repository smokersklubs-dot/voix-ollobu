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
