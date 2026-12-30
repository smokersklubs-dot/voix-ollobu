import test from 'node:test';
import assert from 'node:assert/strict';
import {mountPC} from '../demo/pc.mjs';

test('le consentement couvre un appel, les délais exigent un rendu et une route de calcul',async t=>{
  const elements = {};
  const view = id => elements[id] ??= {};
  const id = '1'.repeat(32);
  const old = {fetch:globalThis.fetch,context:globalThis.isSecureContext};
  t.after(()=>{globalThis.fetch = old.fetch;globalThis.isSecureContext=old.context;});
  globalThis.isSecureContext=true;
  globalThis.fetch=async()=>({ok:true,json:async()=>({paired:true,ready:true,pcId:id,name:'Bureau'})});
  const pc=mountPC(view,()=>true);
  view('key').value='example';
  pc.enable(true,true);
  pc.controls(true,false);
  await view('pcRefresh').onclick();
  assert.deepEqual(pc.ticket(),{});
  view('pcUse').checked=true;
  assert.deepEqual(pc.ticket(),{pcId:id});
  view('pcUse').checked=true;
  view('pcUse').onchange();
  view('pcSound').checked=true;
  assert.deepEqual(pc.ticket(),{pcId:id,pcAudio:true});
  assert.equal(view('pcSound').checked,false);
  view('pcUse').checked=true;
  assert.deepEqual(pc.ticket(),{pcId:id});
  assert.deepEqual(pc.ticket(),{});
  function measure(turn,pcRoute,ms,renderConfirmed=true) {
    pc.observe({type:'vad',turn,speaking:true});
    pc.observe({type:'metrics',turn:turn-1,pcRoute:'offline'});
    pc.observe({type:'metrics',turn,pcRoute});
    pc.observe({type:'drained',turn,renderConfirmed},ms);
    pc.observe({type:'drained',turn,renderConfirmed},ms);
  }
  measure(1,'answer',650);
  measure(2,'cpu_first',900);
  measure(3,'answer',750,false);
  measure(4,'unavailable',undefined);
  measure(5,undefined,1210);
  measure(6,'answer',800);
  assert.match(view('pcFast').textContent,/1\/2 sous 800 ms.*725 ms.*800 ms/);
  assert.match(view('pcCPU').textContent,/0\/1 sous 800 ms.*900 ms/);
  pc.reset();
  assert.equal(view('pcFast').textContent+view('pcCPU').textContent,'');
  assert.deepEqual(pc.ticket(),{});
});
