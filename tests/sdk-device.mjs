import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createDeviceCheck, deviceChecks } from '../sdk/device-check.mjs';
import { deviceMatrix, validate } from './device-matrix.mjs';

test('recette locale, aucune chaîne libre ni donnée vocale, dédoublement des temps du serveur',()=>{
  const check=createDeviceCheck();
  for (const e of [
    {type:'ready',mode:'call',account:'private',callId:'private',botId:'private'},
    {type:'level',source:'input',echoDelayMs:50,pcm:new Uint8Array([99,75])},
    {type:'listening'},{type:'partial',text:'private'},{type:'final',text:'private'},
    {type:'metrics',turn:5,sttMs:50.4,private:8},
    {type:'metrics',turn:5,sttMs:50.4,firstReplyMs:155,renderAckMs:250},
    {type:'rendered',id:340,latencyMs:222,text:'private'},
    {type:'signal',id:340,latencyMs:229},{type:'played',id:340},
    {type:'drained',renderConfirmed:true},{type:'error',code:'permission',message:'private'},
    {type:'status',state:'closed'},
    {type:'ready',mode:'preview',account:'private'},
    {type:'rendered',text:'private',latencyMs:190}
  ]) check.handle(e);
  check.frame({botId:'private',evidence:'energy',mouthOpen:.6});
  check.frame({evidence:'constructor',mouthOpen:1});
  const data=check.report();
  assert.equal(JSON.stringify(data).includes('private'),false);
  assert.deepEqual(data.timings.call.sttMs,{count:1,minMs:50,maxMs:50,sumMs:50});
  assert.equal(data.timings.preview.webRenderMs.minMs,190);
  assert.equal(data.capture.receipts,1);
  assert.equal(data.capture.echoCorrections,1);
  assert.equal(data.animation.open,1);
  assert.equal(data.state.denied,1);
  assert.equal(data.hardwareVerified,false);
  assert.equal(data.playback.drainedWithAck,1);
  assert.equal(data.review.physicalDevice,'unverified');
  assert.throws(()=>check.review('private','pass'));
  assert.throws(()=>check.review('naturalness','private'));
  validate(data);
  data.capture.frames=999;
  assert.equal(check.report().capture.frames,1);
  check.reset();
  assert.deepEqual(check.report(),createDeviceCheck().report());
});

test('la matrice ignore tout banc logiciel sans observation physique explicite',()=>{
  const check=createDeviceCheck();
  for (const key of deviceChecks) check.review(key,'pass');
  const simulated={...check.report(),platform:'ios'};
  const noBench=deviceMatrix([{...simulated,review:{...simulated.review,physicalDevice:'unverified'}}]);
  assert.equal(noBench.excluded,1);
  const run=deviceMatrix([simulated]);
  assert.equal(run.hardwareVerified,false);
  const ios=run.rows.find(r=>r.platform==='ios');
  assert.equal(ios.received,1);
  assert.equal(ios.status,'incomplete');
  assert.ok(ios.unresolved.includes('mouthSync'));
  assert.ok(ios.unresolved.includes('dictation'));
  assert.ok(run.rows.every(row=>row.status==='incomplete'));
});

test('échecs humains conservés même après un second avis et refus de champs inconnus',()=>{
  const check=createDeviceCheck();
  check.review('physicalDevice','pass');
  check.review('speaker','pass');
  for (const type of ['ready','rendered','signal','played','drained']) {
    check.handle({type,mode:'preview',latencyMs:70,renderConfirmed:true});
  }
  const ok={...check.report(),platform:'windows'};
  assert.ok(!deviceMatrix([ok]).rows.find(r=>r.platform==='windows').unresolved.includes('speaker'));
  check.review('speaker','fail');
  const run=deviceMatrix([ok,{...check.report(),platform:'windows'}]);
  assert.deepEqual(run.rows.find(r=>r.platform==='windows').failed,['speaker']);
  for (const invalid of [{...ok,extra:'private'},{...ok,hardwareVerified:true},
    {...ok,state:{...ok.state,extra:'private'}},{...ok,playback:{...ok.playback,played:22}},
    {...ok,timings:{...ok.timings,preview:{secret:1}}}]) {
    assert.throws(()=>validate(invalid),TypeError);
  }
});

test('les interruptions mesurées distinguent sourdine, commande manuelle acquittée et double parole',()=>{
  const check=createDeviceCheck();
  for (const e of [
    {type:'ready',mode:'call'},
    {type:'rendered'},{type:'silence'},
    {type:'interrupted',reason:'mute',ack:1},{type:'barge_in',ack:1,turn:2},
    {type:'rendered'},{type:'silence'},
    {type:'interrupted',reason:'interrupt',ack:2,atMs:118},
    {type:'barge_in',turn:3,atMs:121},{type:'barge_in',ack:2,turn:4,atMs:147},
    {type:'rendered'},{type:'silence'},{type:'barge_in',turn:6},{type:'vad',turn:6,speaking:true},
    {type:'rendered'},{type:'played'},{type:'barge_in',turn:7},{type:'vad',turn:7,speaking:true}
  ]) check.handle(e);
  const data=check.report();
  assert.equal(data.state.manualCuts,1);
  assert.equal(data.state.confirmedCuts,1);
  assert.equal(data.state.speechCuts,1);
  assert.equal(data.timings.call.manualAckMs.minMs,29);
  validate(data);
});
