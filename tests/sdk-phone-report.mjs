import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createDeviceCheck } from '../sdk/device-check.mjs';
import { mountPhoneReport, phoneSummaryText } from '../demo/phone-report.mjs';
import { validate } from './device-matrix.mjs';

const phone=()=>createDeviceCheck({summarizeCalls:true});
function ready(check,mode='call') {
  check.handle({type:'ready',mode,account:'secret',token:'secret'});
  check.handle({type:'listening'});
}
function play(check,turn,ms) {
  const send=(type,props)=>check.handle({type,id:12345678,turn,text:'secret',...props});
  send('vad',{speaking:true});
  send('level',{source:'input',atMs:100,level:.01});
  send('level',{source:'input',atMs:200,level:.008});
  send('level',{source:'input',atMs:220,level:.007});
  send('vad',{speaking:false});
  send('rendered');
  send('level',{source:'output',atMs:205,level:.014});
  send('level',{source:'output',atMs:220,level:.1,id:123});
  send('level',{source:'output',atMs:200+ms,level:.015});
  check.frame({state:'speaking',evidence:'phoneme',mouthOpen:.3,viseme:'wide'});
  check.frame({state:'speaking',evidence:'acoustic',mouthOpen:.2,viseme:'secret'});
  return (renderConfirmed=true)=>{
    send('played');
    check.frame({evidence:'none',mouthOpen:0});
    return send('drained',{renderConfirmed});
  };
}

test('médiane, rang du P90, doublons et seuil strict suivent le JSON /3',()=>{
  const a=phone(),b=createDeviceCheck();
  for (const check of [a,b]) {
    ready(check);
    const finish=play(check,1,799.1);
    if (check===a) {
      assert.equal(a.callSummary().pending,true);
      assert.equal(a.callSummary().count,0);
    }
    assert.ok(Math.abs(finish()-799.1)<1e-6);
    if (check===a) {
      assert.equal(a.callSummary().medianMs,null);
      assert.equal(a.callSummary().p90Ms,null);
    }
    play(check,2,799.8)();
    if (check===a) {
      const row=a.callSummary();
      assert.equal(row.count,2);
      assert.equal(row.medianMs,799.5);
      assert.equal(row.p90Ms,800);
      assert.equal(row.below800,1);
    }
    [900,1200,820,650,630,590,899,650].forEach((ms,i)=>play(check,i+3,ms)());
  }
  assert.equal(b.callSummary(),null);
  const row=a.callSummary();
  assert.equal(row.lastMs,650);
  assert.equal(row.count,10);
  assert.equal(row.below800,5);
  assert.equal(row.p90Ms,900);
  assert.equal(row.medianMs,799.5);
  assert.equal(row.unmeasured,0);
  assert.equal(row.visemes,1);
  assert.equal(row.mouthRest,10);
  assert.deepEqual(a.report(),b.report());
  assert.equal(a.report().schema,'voix-ollobu-device/3');
  validate(a.report());
  play(a,11,620)();
  assert.equal(a.callSummary().medianMs,799);
});

test('exclusion des coupures, fins sans preuve, délais invalides et événements tardifs',()=>{
  const a=phone();
  ready(a);
  play(a,1,1020)(false);
  play(a,2,300001)();
  play(a,3,-4)();
  const late=play(a,4,50);
  a.handle({type:'barge_in',turn:5});
  const finish=play(a,5,630);
  late();
  a.handle({type:'vad',turn:5,speaking:true});
  finish();
  finish();
  const cut=play(a,6,950);
  a.handle({type:'interrupted',reason:'interrupt',ack:1,atMs:1400});
  a.handle({type:'barge_in',ack:1,turn:7,atMs:1490});
  cut();
  play(a,8,601);
  a.handle({type:'control',name:'stop',turn:8});
  play(a,9,630);
  a.handle({type:'notice',key:'turn.failure',turn:9});
  play(a,10,101);
  a.handle({type:'status',state:'reconnecting',reason:'network'});
  ready(a);
  const next=play(a,1,920);
  a.handle({type:'notice',key:'call.fallback',turn:1});
  next();
  for (const mode of ['preview','dictation']) {
    ready(a,mode);
    play(a,1,123)();
  }
  a.handle({type:'draft',text:'secret'});
  a.handle({type:'status',state:'closed'});
  const row=a.callSummary();
  assert.equal(row.unmeasured,8);
  assert.equal(row.count,2);
  assert.equal(row.pending,false);
  assert.equal(row.confirmedCuts,1);
  assert.equal(row.speechCuts,1);
  assert.equal(row.resumes,1);
  assert.equal(row.drafts,1);
  assert.equal(row.lastMs,920);
  assert.equal(row.medianMs,775);
  assert.equal(a.report().timings.call.onsetMs.count,2);
});

test('deux téléphones, copie anonyme explicite, sélection manuelle et oubli complet',async t=>{
  const a=phone(),b=phone();
  const navigatorDescriptor=Object.getOwnPropertyDescriptor(globalThis,'navigator');
  const copied=[];
  const clipboard={writeText(text){copied.push(text);}};
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{clipboard}});
  t.after(()=>{
    if (navigatorDescriptor) Object.defineProperty(globalThis,'navigator',navigatorDescriptor);
    else delete globalThis.navigator;
  });
  const fields={};
  const $=key=>fields[key]??={hidden:true,focus(){},select(){this.selected=true;}};
  const display=mountPhoneReport($,a);
  assert.equal($('copyPhoneReport').disabled,true);
  ready(a);
  play(a,1,440)();
  display.update('drained');
  assert.equal($('phoneLast').textContent,'440 ms');
  assert.equal($('copyPhoneReport').disabled,false);
  assert.equal($('phoneCount').textContent,'1 tour mesuré');
  assert.equal(b.callSummary().count,0);
  assert.deepEqual(copied,[]);
  a.review('physicalDevice','pass');
  assert.equal(a.report().hardwareVerified,false);
  await $('copyPhoneReport').onclick();
  const text=phoneSummaryText(a.callSummary());
  assert.deepEqual(copied,[text]);
  assert.match(text,/rendu logiciel/);
  assert.match(text,/à vérifier/);
  assert.doesNotMatch(text+JSON.stringify(a.report())+JSON.stringify(a.callSummary()),/secret|12345678/);
  clipboard.writeText=()=>{throw Error('refus');};
  await $('copyPhoneReport').onclick();
  assert.equal($('phoneCopyText').value,text);
  assert.equal($('phoneCopyText').selected,true);
  display.update('vad');
  assert.equal($('phoneCopyText').hidden,true);
  assert.equal($('phoneCopyText').value,'');
  let reject;
  clipboard.writeText=()=>new Promise((resolve,r)=>{reject=r;});
  const writing=$('copyPhoneReport').onclick();
  a.reset();
  display.reset();
  reject(Error('refus'));
  await writing;
  assert.equal($('phoneCopyText').hidden,true);
  assert.equal($('phoneCopyStatus').textContent,'');
  assert.equal($('copyPhoneReport').disabled,true);
  assert.equal($('phoneLast').textContent,'—');
  assert.deepEqual(a.callSummary(),b.callSummary());
});
