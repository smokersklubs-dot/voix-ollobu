import test from 'node:test';
import assert from 'node:assert/strict';
import {VoiceClient} from '../sdk/voice.mjs';
import {phonesFor} from '../sdk/companion.mjs';
import {createCompanionDriver} from '../sdk/companion-driver.mjs';
import {createOllobuPose} from '../sdk/ollobu-companion.mjs';

const prediction=(startMs,endMs,phoneme)=>({startMs,endMs,phoneme,predicted:true});

test('invalid, mixed or overlapping predictions cannot leak into a later block',()=>{
  const first=prediction(0,30,'p');
  const valid=phonesFor([first,prediction(70,80.01,'y')],80);
  first.startMs=55;
  assert.equal(valid[0].startMs,0);
  assert.equal(valid[1].endMs,80);
  for (const bad of [prediction(4,4,'a'),prediction(20,90,'a'),prediction(0,10,'u'),
      {startMs:40,phoneme:'i'},prediction(35,NaN,'a')]) {
    assert.deepEqual(phonesFor([valid[0],bad],80),[]);
  }
});

test('the rendered cursor, not the worklet wall clock, spans a hold and expires a prediction',()=>{
  const previous=globalThis.WebSocket;
  if (!previous) globalThis.WebSocket={OPEN:1};
  const events=[];
  const driver=createCompanionDriver({botId:'demo',onFrame(){},reducedMotion:false});
  const client=new VoiceClient({botId:'demo',mode:'call',consent:true,onEvent:e=>{
    events.push(e);
    driver.handle(e);
  }});
  try {
    client.phase='ready';
    client.ws={readyState:1,send(){}};
    client.ctx={sampleRate:24000,currentTime:0};
    client.pending.set(1,{turn:2,phones:[prediction(5,45,'u')],phoneIndex:0});
    const render=(positionMs,contextTime)=>client._worklet({type:'render',playback:0,id:1,
      start:positionMs===0,level:.14,positionMs,contextTime,endTime:contextTime+.01});
    const hold=(paused,contextTime)=>client._worklet({type:'hold',playback:0,
      id:1,capture:client.capture,paused,contextTime,positionMs:10});
    render(0,1);
    assert.equal(driver.current().predicted,true);
    assert.equal(driver.current().viseme,'pucker');
    assert.equal(events.find(e=>e.type==='phoneme').endMs,45);
    hold(true,1.01);
    assert.equal(driver.current().mouthOpen,0);
    hold(false,2);
    render(10,2.01);
    assert.equal(driver.current().viseme,'pucker');
    render(45,2.045);
    assert.equal(driver.current().evidence,'energy');
    assert.equal(driver.current().viseme,null);
    assert.equal(events.filter(e=>e.type==='phoneme').length,1);
    driver.handle({type:'interrupted'});
    render(10,2.1);
    assert.equal(driver.current().mouthOpen,0);
  } finally {
    driver.dispose();
    if (!previous) delete globalThis.WebSocket;
  }
});

test('predicted poses ease width, respect silence, preserve acoustic priority and require opt-in',()=>{
  const sent=[];
  const driver=createCompanionDriver({botId:'demo',onFrame(){},reducedMotion:false,
    visemes:{begin:()=>shape=>sent.push(shape)}});
  driver.handle({type:'rendered',id:1,turn:5,contextTime:0});
  const level=(contextTime,predictedPhone,extra={})=>{
    driver.handle({type:'level',id:1,turn:5,source:'output',level:.11,contextTime,predictedPhone,...extra});
    return driver.current();
  };
  const narrow=level(.02,'u');
  const wide=level(.04,'a');
  assert.ok(narrow.lipWidth<wide.lipWidth && wide.lipWidth<1.28);
  assert.equal(wide.evidence,'phoneme');
  assert.equal(wide.predicted,true);
  assert.equal(sent.at(-1),null);
  const base={botId:'demo',characterId:'own',animation:{ANIMATED_COMPANIONS:{own:[]},
    companionMood:()=>null,companionLoop:()=>null},approvedRig:{wide:'wide.webp'},
    validateVisemeRig:(_,rig)=>rig};
  assert.equal(createOllobuPose(base)(wide),null);
  const enabled=createOllobuPose({...base,allowPredictedVisemes:true});
  assert.equal(enabled(wide).predicted,true);
  assert.equal(enabled(wide,{locked:true}),null);
  const confirmed=level(.05,'a',{viseme:'closed'});
  assert.equal(confirmed.predicted,false);
  assert.equal(confirmed.mouthOpen,0);
  assert.equal(sent.at(-1),'closed');
  assert.equal(level(.06,'a',{level:0}).viseme,null);
  assert.equal(level(.07,'a',{level:0}).mouthOpen,0);
  assert.equal(level(.08,'m').mouthOpen,0);
  assert.equal(level(.09,'p',{renderAgeMs:300}).predicted,false);
  driver.dispose();
});
