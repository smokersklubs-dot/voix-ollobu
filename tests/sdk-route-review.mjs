import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createRouteReview} from '../demo/phone-routes.mjs';
import {reviewPair} from '../scripts/mobile_review.mjs';

const settings={lang:'fr',voice:'ff_amelie',style:'warm',speed:1,profile:'auto',text:'private'};
function begin(r,key,cfg=settings) {
  assert.ok(r.select(key));
  r.begin('call',cfg);
  r.handle({type:'ready',mode:'call',stt:'whisper.cpp',llm:'local',tts:'kitten',voice:cfg.voice,
    direct:false,account:'private',token:'private'});
  r.handle({type:'listening'});
}
function play(r,turn,ms,confirm=true,started=false) {
  const send=(type,props={})=>r.handle({type,id:1,turn,...props,text:'private'});
  if (!started) send('vad',{speaking:true});
  send('level',{source:'input',atMs:10,level:.01});
  send('vad',{speaking:false});
  send('rendered');
  send('signal');
  send('level',{source:'output',atMs:ms+10,level:.06});
  r.frame({state:'speaking',evidence:'phoneme',mouthOpen:.6,viseme:'wide'});
  send('played');
  r.frame({mouthOpen:0,evidence:'none',viseme:null});
  send('drained',{renderConfirmed:confirm});
}

function fixture(device) {
  const r=createRouteReview();
  assert.ok(r.declare(device));
  for (const route of ['speaker','bluetooth']) {
    begin(r,route);
    for (let i=0;i<10;i++) {
      play(r,i+1,720+i);
      assert.ok(r.vote(true));
      assert.ok(!r.vote(true));
    }
    r.listen('pass');
    r.end();
  }
  const file=r.report();
  // Synthetic unit fixture. The verifier must *never* authenticate a device.
  for (const key of ['speaker','bluetooth']) {
    const d=file[key].observations;
    d.platform=device==='iphone'?'ios':'android';
    Object.assign(d.capabilities,{secure:true,worklet:true,microphone:true});
  }
  return file;
}

test('quatre séries séparées, médiane, rang P90 et aucune attestation matérielle',()=>{
  const files=[fixture('iphone'),fixture('samsung')];
  const result=reviewPair(files);
  assert.equal(result.hardwareVerified,false);
  assert.equal(result.acousticDelayMeasured,false);
  assert.equal(result.status,'ready-for-manual-review');
  assert.equal(result.rows.length,4);
  for (const row of result.rows) {
    assert.equal(row.count,10);
    assert.equal(row.usefulUnder800,10);
    assert.equal(row.medianMs,724.5);
    assert.equal(row.p90Ms,728);
  }
  assert.ok(!JSON.stringify(files).includes('private'));
  assert.ok(reviewPair([files[0],files[0]]).blockers.includes('missing-samsung'));
  files[0].automated=true;
  assert.ok(reviewPair(files).blockers.includes('simulation'));
  files[0].automated=false;
  files[1].device='simulator';
  assert.ok(reviewPair(files).blockers.includes('simulation'));
  assert.ok(reviewPair([]).blockers.includes('missing-iphone'));
});

test('la note vise un rendu confirmé sur une seule sortie et reste facultative',()=>{
  const r=createRouteReview();
  r.begin('preview',settings);
  play(r,1,77);
  assert.equal(r.vote(true),false);
  begin(r,'speaker');
  assert.equal(r.declare('samsung'),false);
  assert.equal(r.select('bluetooth'),false);
  play(r,1,799.49);
  assert.ok(r.vote(true));
  play(r,2,799.5);
  assert.ok(r.vote(true));
  play(r,3,200,false);
  assert.ok(!r.vote(false));
  play(r,4,799.4);
  r.handle({type:'vad',turn:5,speaking:true});
  assert.ok(!r.vote(true));
  play(r,5,799.2,true,true);
  assert.ok(r.vote(false));
  r.end();
  assert.equal(r.declare('iphone'),false);
  assert.ok(r.select('bluetooth'));
  assert.ok(!r.vote(true));
  const file=r.report();
  assert.deepEqual(file.speaker.bins,[[799,3,1,1],[800,1,1,0]]);
  assert.deepEqual(file.bluetooth.bins,[]);
  assert.equal(file.speaker.observations.animation.restAfterPlayback,4);
  assert.equal(file.speaker.observations.animation.distinctVisemes,1);
  const row=reviewPair([file]).rows[0];
  assert.equal(row.count,4);
  assert.equal(row.usefulUnder800,1);
  assert.equal(row.pending,1);
  assert.equal(row.excluded,1);
  assert.ok(row.reasons.includes('threshold-missed'));
  assert.ok(row.reasons.includes('unhelpful-answer'));
  assert.ok(row.reasons.includes('missing-reviews'));
  assert.ok(row.reasons.includes('unmeasured-turns'));
  file.speaker.bins[0][0]=212;
  assert.equal(r.report().speaker.bins[0][0],799);
});

test('pas de validation par déclaration, réglage changé ou fournisseur de secours',()=>{
  const r=createRouteReview();
  r.declare('iphone');
  begin(r,'speaker');
  r.listen('pass');
  assert.equal(r.report().speaker.heard,'unverified');
  r.handle({type:'configured',voice:'private'});
  r.handle({type:'route',source:'output',name:'private'});
  r.handle({type:'notice',key:'call.fallback'});
  assert.ok(reviewPair([r.report()]).blockers.includes('call-still-open'));
  r.end();
  begin(r,'bluetooth',{lang:'private',voice:'private',profile:'private'});
  r.end();
  const file=r.report();
  assert.ok(!JSON.stringify(file).includes('private'));
  assert.ok(file.speaker.changed && file.speaker.routeChanged && file.speaker.fallback);
  const result=reviewPair([file]);
  assert.ok(result.rows[0].reasons.includes('mixed-configuration'));
  assert.ok(result.rows[0].reasons.includes('incomplete-media'));
  assert.ok(result.rows[0].reasons.includes('output-not-reviewed'));
  assert.ok(result.blockers.includes('inconsistent-profiles'));
});

test('les signalements incohérents et les champs étrangers sont refusés',()=>{
  for (const edit of [
    f=>{f.hardwareVerified=true},f=>{f.device='secret'},
    f=>{f.bluetooth.config.voice='private'},
    f=>{f.speaker.config.extra='private'},
    f=>{f.bluetooth.bins.reverse()},
    f=>{f.speaker.bins[0][1]++},
    f=>{f.speaker.bins[0][0]--},
    f=>{f.speaker.bins[0][3]=1},
    f=>{f.speaker.observations.sessions.preview=1},
    f=>{f.bluetooth.observations.private='private'},
    f=>{f.speaker.observations.playback.played=0}
  ]) {
    const file=fixture('iphone');
    edit(file);
    assert.throws(()=>reviewPair([file]),TypeError);
  }
});
