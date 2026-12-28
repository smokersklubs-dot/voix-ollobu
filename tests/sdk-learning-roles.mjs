import assert from 'node:assert/strict';
import { test } from 'node:test';
import { mountLearning } from '../demo/learning.mjs';

// Minimal DOM for exercising the actual studio render and refresh paths.
class Element {
  constructor(tag) {
    this.tag = tag;
    this.dataset = {};
    this.classList = {add() {}};
    this.children = [];
    this.value = '';
  }
  setAttribute() {}
  append(...children) { this.children.push(...children); }
  replaceChildren() { this.children = []; }
  all() { return [this,...this.children.flatMap(n=>n.all())]; }
  querySelector() { return {focus() {}}; }
  get childElementCount() { return this.children.length; }
}

function notebook(t) {
  const elements = new Map();
  function $(id) {
    if (!elements.has(id)) elements.set(id,new Element(id));
    return elements.get(id);
  }
  const oldDocument = globalThis.document;
  globalThis.document = {createElement: tag=>new Element(tag)};
  t.after(()=>{
    if (oldDocument) globalThis.document = oldDocument;
    else delete globalThis.document;
  });
  const proposal = {kind:'correction',mode:'dictation',lang:'fr',proofs:5,label:'Exemple'};
  const data = {
    enabled:true, canDecide:true, recent:[],
    proposals:[
      {...proposal,id:'A',status:'pending'},
      {...proposal,id:'B',status:'accepted',canApply:true},
      {...proposal,id:'C',status:'trial',canKeep:true,canRollback:true}
    ]
  };
  const writes = [];
  t.mock.method(globalThis,'fetch',async (_url,opts)=>{
    if (opts.method==='POST') {
      writes.push(JSON.parse(opts.body));
      return {ok:false,status:403};
    }
    return {ok:true,json:async()=>structuredClone(data)};
  });
  $('botId').value='example';
  $('key').value='test-only';
  mountLearning($,()=>true);
  const buttons = ()=>$('learningBody').all().filter(n=>n.tag==='button');
  const find = label=>buttons().find(n=>n.textContent===label);
  const refresh = ()=>$('learningRefresh').onclick();
  return {data,find,refresh,writes,$};
}

test('la perte de droits retire les décisions positives et préserve le refus et le retrait',async t=>{
  const {data,find,refresh,writes,$} = notebook(t);
  await refresh();
  find('Propositions').onclick();
  const positive = ['Valider','Lancer l’essai','Garder'];
  for (const label of positive) assert.ok(find(label));
  data.canDecide=false; // Even stale per-proposal flags must not expose controls.
  await refresh();
  for (const label of positive) assert.equal(find(label),undefined);
  assert.ok(find('Refuser'));
  assert.ok(find('Revenir en arrière'));
  assert.equal($('learningErase').hidden,false);
  assert.match($('learningState').textContent,/à consulter/);
  data.canDecide=true;
  await refresh();
  for (const label of positive) assert.ok(find(label));
  assert.deepEqual(writes,[]);
});

test('refus en cours de décision, aucune validation locale, retour au carnet après actualisation',async t=>{
  const {data,find,refresh,writes,$} = notebook(t);
  delete data.canDecide; // Prior standalone API.
  await refresh();
  find('Propositions').onclick();
  await find('Valider').onclick();
  assert.deepEqual(writes,[{action:'accept',id:'A'}]);
  assert.match($('learningMessage').textContent,/Accès refusé/);
  assert.equal(find('Valider'),undefined);
  data.canDecide=false;
  await refresh();
  assert.equal(find('Valider'),undefined);
  assert.ok(find('Refuser'));
});
