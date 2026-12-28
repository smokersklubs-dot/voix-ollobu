import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {readGpuReport} from '../demo/atelier-gpu.mjs';

// Pin the browser reader to the real Python serializer, using synthetic timings.
const raw = execFileSync(process.env.PYTHON || 'python3',['-B','-c',`
import json
from scripts import pc_report as r
rows = [('exact', .01, .549999), ('exact', .02, .55), ('non reconnu', .03, .04),
        *[('équivalent', .04, .6)] * 6]
timings = [None] + [('exact', i / 1e6, i / 1e6) for i in range(1,9)]
doc = r._document([
    r._entry(model, "measured", (256,256), trial)
    for model, trial in zip(r.SUPPORTED, (rows, timings, [None]*9), strict=True)
])
assert r.verify(doc)
print(json.dumps(doc, indent=2))
`],{encoding:'utf8'});
const read = text => readGpuReport(new Blob([text]));
const fixture = () => JSON.parse(raw);

test('GPU · lecture du rapport Python, seuil strict et médianes à la demi-microseconde',async()=>{
  const data = await read(raw);
  assert.deepEqual(data, fixture());
  assert.equal(data.models[0].summary.recognizedBeforeDeadline,1);
  assert.equal(data.models[1].summary.medianCompleteUs,4.5);
  assert.equal(data.models[2].summary.p95CompleteUs,null);
  const doc = fixture();
  for (const trial of doc.models[1].trials.slice(1)) trial.completeUs = 8;
  Object.assign(doc.models[1].summary,{medianCompleteUs:8,p95CompleteUs:8});
  const even = JSON.stringify(doc).replace('"medianCompleteUs":8,','"medianCompleteUs":8.0,');
  assert.deepEqual(await read(even),doc);
});

test('GPU · les profils indisponibles ne reçoivent aucun résultat inventé',async()=>{
  for (const status of ['absent','unavailable','unconfirmed','incompatible']) {
    const doc = fixture();
    doc.models = doc.models.map(({model})=>({model,status}));
    assert.deepEqual(await read(JSON.stringify(doc)),doc);
    doc.models[0].summary = {};
    await assert.rejects(read(JSON.stringify(doc)));
  }
});

test('GPU · rejette champs privés, mémoire incohérente, modèles, délais et totaux altérés',async()=>{
  for (const change of [
    d=>d.name='private', d=>d.deadlineUs=800000, d=>d.audioMeasured=true,
    d=>d.models.pop(), d=>d.models.reverse(), d=>d.models[0]=d.models[1],
    d=>d.models[0].manifestSha256='0'.repeat(64), d=>d.models[0].ollamaPs.size_vram=255,
    d=>d.models[0].ollamaPs={size:0,size_vram:0}, d=>d.models[0].ollamaPs.account='private',
    d=>d.models[0].trials.pop(), d=>d.models[0].trials.reverse(),
    d=>d.models[1].trials[0].firstTextUs=0, d=>d.models[0].trials[0].text='private',
    d=>d.models[0].trials[1].firstTextUs=-1, d=>d.models[0].trials[2].completeUs=10,
    d=>d.models[0].trials[1].lang='zh', d=>d.models[0].trials[1].score='other',
    d=>d.models[0].summary.recognizedBeforeDeadline++, d=>d.models[0].summary.answer='private',
    d=>d.models[1].summary.medianCompleteUs=4, d=>d.models[2].summary.confirmed=1,
    d=>d.models[2].summary.p95CompleteUs=0,
  ]) {
    const value = fixture();
    change(value);
    await assert.rejects(read(JSON.stringify(value)),TypeError);
  }
});

test('GPU · doublons, précision numérique et taille refusés sans divulgation',async()=>{
  for (const text of [
    '', '{', '[]', raw.replace('"size": 256','"size": 0,"size": 256'),
    raw.replace('"lang": "fr"','"lang": "private", "lang": "fr"'),
    raw.replace('{','{"__proto__":{},'), raw.replace('550000','550000.00000000001'),
    raw.replace('550000','5.5e5'), raw+' '.repeat(32768)
  ]) await assert.rejects(read(text), error => error instanceof TypeError && !error.message.includes('private'));
  await assert.rejects(readGpuReport({size:1,text:async()=>raw}));
  let called=false;
  await assert.rejects(readGpuReport({size:32769,text:()=>{called=true;}}));
  assert.equal(called,false);
});
