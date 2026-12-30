import {test} from 'node:test';
import assert from 'node:assert/strict';
import {analyzer} from '../demo/mic-worker.mjs';
import {micDiagnostic} from '../demo/mic-diagnostic.mjs';

test('mesure énergétique bornée, sans conservation de sons ou de texte',()=>{
  const meter=analyzer();
  for(const sample of [NaN,Infinity,-1,1.1,'dictée',.001]) meter.add(sample);
  assert.match(meter.summary(),/Trop peu/);
  for(let n=0;n<10;n++) meter.add(.1);
  assert.match(meter.summary(),/-20 dBFS en moyenne.*-20 dBFS sur 10 trames/);
  meter.add(.8);meter.add(.9);
  assert.match(meter.summary(),/Niveau élevé/);
});

function trial(t,mode='call') {
  const stages=[], transfer=[];
  const worker={postMessage:v=>transfer.push(v),terminate(){this.stopped=true;}};
  const d=micDiagnostic({account:'test',botId:'marin',quietMs:0,
    notify:(state,text)=>stages.push({state,text}),spawn:()=>worker});
  t.after(()=>d.close());
  d.enable(true);
  d.observe({type:'ready',mode,callId:'session'});
  d.observe({type:'listening'});
  d.observe({type:'vad',speaking:true});
  d.observe({type:'partial',text:'contenu privé'});
  d.observe({type:'level',level:.5,source:'output'});
  d.observe({type:'level',level:.08,source:'input',text:'confidentiel'});
  d.observe({type:'vad',speaking:false});
  return {d,worker,stages,transfer};
}

test('la tâche reçoit uniquement les niveaux et attend la confirmation de fin',async t=>{
  const {d,worker,stages,transfer}=trial(t);
  assert.deepEqual(transfer,[.08,'finish']);
  worker.onmessage({data:'20 trames'});
  await Promise.resolve();
  d.observe({type:'silence'});
  d.observe({type:'drained',renderConfirmed:false});
  assert.deepEqual(stages.map(s=>s.state),['running','waiting']);
  d.observe({type:'drained',renderConfirmed:true});
  assert.equal(stages.at(-1).state,'result');
  assert.equal(stages.at(-1).text,'20 trames');
});

test('après annulation, reconnexion ou fermeture, aucun résultat ancien',async t=>{
  for (const status of ['interrupted','barge_in','muted','status','error','suspended','ready']) {
    const {d,worker,stages}=trial(t);
    d.observe({type:status,mode:'call',callId:'replacement'});
    worker.onmessage({data:'ancien résultat'});
    d.observe({type:'listening'});
    d.observe({type:'drained',renderConfirmed:true});
    await Promise.resolve();
    assert.equal(worker.stopped,true);
    assert.ok(!stages.find(s=>s.state==='result'));
  }
});

test('aucune analyse pendant la dictée ou une écoute comparative',t=>{
  for (const mode of ['dictation','preview']) {
    const {transfer,stages}=trial(t,mode);
    assert.deepEqual(transfer,[]);
    assert.deepEqual(stages,[]);
  }
});
