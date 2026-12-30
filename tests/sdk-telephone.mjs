import test from 'node:test';
import assert from 'node:assert/strict';
import {setImmediate as flush} from 'node:timers/promises';
import {phoneSession} from '../demo/telephone.mjs';

const grant=(seconds=900,bot='test1')=>Response.json({bot,seconds});

async function lab(t) {
  const elements=new Map();
  function $(id) {
    if (!elements.has(id)) elements.set(id,{value:'',append(){},checkValidity:()=>true});
    return elements.get(id);
  }
  const document=new EventTarget(), window=new EventTarget(), navigator={onLine:true};
  document.body={dataset:{}};
  document.visibilityState='visible';
  const requested=[], replies=[grant()];
  const fetch=async (url,options)=>{
    requested.push(url);
    assert.equal(options.credentials,'same-origin');
    assert.equal(options.cache,'no-store');
    return replies.shift();
  };
  let session;
  t.after(()=>session?.hide());
  for (const [key,value] of Object.entries({document,window,navigator,fetch})) {
    const old=Object.getOwnPropertyDescriptor(globalThis,key);
    Object.defineProperty(globalThis,key,{value,configurable:true});
    t.after(()=>old ? Object.defineProperty(globalThis,key,old) : delete globalThis[key]);
  }
  session=phoneSession($,()=>{$('draft').value='';$('consent').checked=false},()=>{});
  await session.init();
  assert.ok(session.active());
  $('draft').value='Brouillon privé';
  $('phrase').value='Préécoute privée';
  $('query').value='Recherche privée';
  $('consent').checked=true;
  const show=visible=>{
    document.visibilityState=visible?'visible':'hidden';
    document.dispatchEvent(new Event('visibilitychange'));
  };
  return {$,show,session,requested,replies,view:document.body.dataset,window,navigator};
}

function reportOnly({$,session,view}) {
  assert.equal(session.active(),false);
  assert.equal(view.phone,'report');
  assert.equal($('pairReport').hidden,false);
  assert.equal($('pairGranted').hidden,true);
  for (const id of ['draft','phrase','query','pairCode']) assert.equal($(id).value,'');
  assert.equal($('consent').checked,false);
}

test('reprise masquée et ticket bloqué jusqu’à confirmation du même appareil', async t=>{
  const {show,session,requested,replies,view,$}=await lab(t);
  const gate=Promise.withResolvers();
  replies.push(gate.promise,Response.json({ticket:'ok'}));
  show(false);
  assert.equal(view.phone,'pair');
  assert.equal(session.active(),false);
  show(true);
  const ticket=session.ticket({botId:'test1'});
  await flush();
  assert.equal(view.phone,'pair');
  assert.equal($('pairGranted').hidden,true);
  assert.deepEqual(requested,['/telephone/etat','/telephone/etat']);
  gate.resolve(grant(36));
  assert.equal(await ticket,'ok');
  assert.equal(view.phone,'ready');
  assert.equal($('draft').value,'Brouillon privé');
  assert.equal($('consent').checked,true);
  assert.match($('pairStatus').textContent,/0 min 36 s/);
});

for (const [reason,reply] of [
  ['expiration',()=>new Response(null,{status:401})],
  ['changement d’appareil',()=>grant(650,'test2')],
  ['durée épuisée',()=>grant(0)],
  ['réseau indisponible',()=>new Response(null,{status:503})]
]) {
  test('reprise refusée après '+reason+' et export maintenu', async t=>{
    const state=await lab(t);
    state.replies.push(reply());
    state.show(false);
    state.show(true);
    await assert.rejects(state.session.ticket({botId:'test1'}),{code:'auth'});
    reportOnly(state);
    assert.equal(state.requested.includes('/v1/tickets'),false);
  });
}

test('révocation pendant la vérification, réponse tardive ignorée', async t=>{
  const state=await lab(t);
  const gate=Promise.withResolvers();
  state.replies.push(gate.promise,Response.json({revoked:true}));
  state.show(false);
  state.show(true);
  await state.$('revoke').onclick();
  reportOnly(state);
  gate.resolve(grant());
  await flush();
  reportOnly(state);
  assert.match(state.$('pairStatus').textContent,/révoqué/);
});

test('retour hors ligne, vérification à la reconnexion', async t=>{
  const state=await lab(t);
  state.navigator.onLine=false;
  state.show(false);
  state.show(true);
  assert.equal(state.view.phone,'pair');
  assert.equal(state.requested.length,1);
  state.replies.push(grant(90));
  state.navigator.onLine=true;
  state.window.dispatchEvent(new Event('online'));
  await flush();
  assert.equal(state.session.active(),true);
  assert.equal(state.requested.length,2);
});
