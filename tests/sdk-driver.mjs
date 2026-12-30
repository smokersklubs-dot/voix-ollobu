import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createCompanionDriver, companionProfiles, phonemeHint } from '../sdk/companion-driver.mjs';
import { createOllobuPose } from '../sdk/ollobu-companion.mjs';
import { cuesFor, shapeAt } from '../sdk/companion.mjs';

function bench(opts={}) {
  const frames=[], timers=[], shapes=[], levels=[];
  const driver=createCompanionDriver({
    botId:'speaker', profile:'focused', reducedMotion:false,
    onFrame:f=>frames.push(f),schedule:(cb,ms)=>timers.push({cb,ms}),cancel(){},
    visemes:{begin:()=>shape=>shapes.push(shape)},motion:{begin:()=>v=>levels.push(v)},...opts
  });
  const send=(type,fields)=>driver.handle({type,...fields});
  const start=(id=1,turn=1)=>send('rendered',{id,turn,contextTime:10});
  const output=(contextTime=10,fields={})=>send('level',{source:'output',level:.16,id:1,turn:1,contextTime,...fields});
  return {driver,send,start,output,frames,timers,shapes,levels,last:driver.current};
}

test('écoute confirmée, parole entrante, réflexion et profil indépendant du texte',()=>{
  const {send,output,last}=bench({profile:'bright'});
  send('ready'); send('level',{source:'input',level:1}); send('vad',{speaking:true});
  assert.equal(last().state,'idle');
  send('listening');
  assert.equal(last().state,'listening');
  send('vad',{speaking:true,turn:1});
  assert.deepEqual([last().state,last().expression,last().mouthOpen],['hearing','curious',0]);
  send('vad',{speaking:false,turn:1});
  assert.equal(last().state,'thinking');
  assert.notEqual(last().gazeX,0);
  send('reply',{text:'secret'});
  send('audio',{ms:700});
  send('phoneme',{phoneme:'a',id:1,contextTime:10});
  output();
  assert.equal(last().state,'thinking');
  assert.equal(last().mouthOpen,0);
  assert.ok(!JSON.stringify(last()).includes('secret'));
  send('draft');
  assert.equal(last().state,'listening');
});

test('la bouche exige un rendu, un niveau courant et le bon bot, tour et fragment',()=>{
  const {send,start,output,last,frames}=bench();
  start();
  for (const fields of [{botId:'other'},{id:2},{turn:0},{level:Infinity},{level:1.2},{source:'input'}])
    output(10,fields);
  output(9.999);
  assert.equal(last().mouthOpen,0);
  output(10.01);
  const first=last();
  assert.equal(first.state,'speaking');
  assert.equal(first.evidence,'energy');
  assert.equal(first.viseme,null);
  assert.ok(first.mouthOpen>0 && first.mouthOpen<1);
  output(10,{level:0});
  assert.equal(last(),first);
  output(10.02,{level:0});
  assert.deepEqual([last().mouthOpen,last().evidence,last().state],[0,'none','idle']);
  output(10.11,{renderAgeMs:290});
  assert.equal(last().mouthOpen,0);
  output(10.13);
  assert.ok(last().mouthOpen>0);
  send('silence');
  const count=frames.length;
  output(10.2);
  assert.equal(frames.length,count);
  assert.equal(last().mouthOpen,0);
});

test('timings IPA fournis, indice expiré et priorité de la piste acoustique sur les canaux hôtes',()=>{
  const {start,output,send,last,shapes,levels}=bench();
  start();
  send('phoneme',{id:1,turn:1,phoneme:'ɑ̃ː',contextTime:10.009});
  output(10,{contextEndTime:10.01});
  assert.deepEqual([last().evidence,last().viseme,shapes.at(-1)],['phoneme','wide',null]);
  output(10.03,{viseme:'closed'});
  assert.deepEqual([last().evidence,last().mouthOpen,shapes.at(-1)],['acoustic',0,'closed']);
  assert.equal(levels.at(-1),.16);
  output(10.25,{viseme:'invalid'});
  assert.deepEqual([last().evidence,last().viseme,shapes.at(-1)],['energy',null,null]);
  send('phoneme',{id:1,turn:1,phoneme:'m',contextTime:10.27});
  output(10.28);
  assert.equal(last().mouthOpen,0);
  assert.equal(last().evidence,'phoneme');
  assert.equal(phonemeHint('aa'),null);
  assert.equal(phonemeHint('tɕ'),'teeth');
  assert.equal(phonemeHint('ː'),null);
  assert.equal(phonemeHint('你好'),null);
});

test('interruption, reconnexion, expiration et destruction invalident les mises à jour tardives',()=>{
  const {driver,send,start,output,last,timers,frames,shapes,levels}=bench();
  send('listening'); start(); output(10,{viseme:'round'});
  send('interrupted');
  assert.equal(last().state,'interrupted');
  assert.equal(last().mouthOpen,0);
  assert.equal(shapes.at(-1),null);
  assert.equal(levels.at(-1),0);
  start(2); output(10.01,{id:2});
  assert.equal(last().mouthOpen,0);
  timers.at(-1).cb();
  assert.equal(last().state,'idle');
  send('barge_in',{turn:2});
  send('listening',{turn:2});
  start(2,2); output(10.02,{id:2,turn:2});
  assert.equal(last().state,'speaking');
  timers[0].cb();
  assert.equal(last().state,'speaking');
  assert.equal(timers.at(-1).ms,220);
  timers.at(-1).cb();
  assert.equal(last().state,'listening');
  send('status',{state:'reconnecting'}); start(); output();
  assert.equal(last().state,'idle');
  send('ready'); start(); output();
  assert.equal(last().state,'speaking');
  driver.dispose();
  const count=frames.length;
  send('listening'); timers.at(-1).cb(); driver.dispose();
  assert.equal(last().mouthOpen,0);
  assert.equal(frames.length,count);
});

test('les profils modulent amplitude et regard selon la même horloge de rendu',()=>{
  const poses=companionProfiles.map(({id})=>{
    const {start,output,last,driver}=bench({profile:id});
    start(); output(10); output(10.1);
    const pose=last();
    driver.dispose();
    return pose;
  });
  assert.equal(new Set(poses.map(p=>p.mouthOpen)).size,4);
  assert.equal(new Set(poses.map(p=>p.gazeX)).size,4);
  const {start,output,last,driver}=bench({reducedMotion:true});
  start(); output(10.1);
  assert.equal(Math.abs(last().gazeX)+Math.abs(last().gazeY)+last().blink,0);
  assert.ok(last().mouthOpen>0);
  driver.setProfile('calm');
  assert.equal(last().profile,'calm');
  assert.throws(()=>driver.setProfile('constructor'),RangeError);
  driver.setProfile('auto');
  assert.equal(last().profile,bench({profile:'auto'}).last().profile);
});

test('le manifeste reste propriétaire du personnage et des priorités, aucun dessin de remplacement',()=>{
  const options={botId:'speaker',characterId:'own-character',
    animation:{ANIMATED_COMPANIONS:{'own-character':['talk']},
      companionMood:()=> 'talk',companionLoop:(_,m)=>m==='talk'?m:null}};
  const pose=createOllobuPose(options);
  const {start,output,last}=bench({profile:'bright'});
  start(); output(10,{viseme:'round'});
  assert.deepEqual(pose(last()),{characterId:'own-character',kind:'loop',mood:'talk'});
  for (const hostState of ['sleeping','working','approval','happy']) assert.equal(pose(last(),{hostState}),null);
  assert.equal(pose(last(),{locked:true}),null);
  assert.equal(createOllobuPose({...options,characterId:'toString'})(last()),null);
  assert.equal(createOllobuPose({...options,reducedMotion:true})(last()),null);
});

test('la piste est copiée, bornée à la durée décodée et jamais réanimée après le WAV',()=>{
  const raw={version:1,durationMs:90,cues:[{startMs:0,endMs:110,shape:'mid'}]};
  const cues=cuesFor(raw,90);
  raw.cues[0].shape='invalid';
  assert.equal(shapeAt(cues,85),'mid');
  assert.equal(shapeAt(cues,90),'rest');
  assert.equal(cuesFor({...raw,cues:[{startMs:90,endMs:92,shape:'mid'}]},90.1),null);
});

test('un indice phonétique disparaît au premier bloc silencieux et à la fin du fragment',()=>{
  const {start,output,send,last}=bench();
  start();
  send('phoneme',{id:1,turn:1,phoneme:'u',contextTime:10});
  output(10);
  assert.equal(last().viseme,'pucker');
  output(10.02,{level:0});
  assert.deepEqual([last().mouthOpen,last().lipWidth,last().viseme],[0,1,null]);
  output(10.04);
  assert.deepEqual([last().evidence,last().viseme],['energy',null]);

  send('played',{id:1,turn:1,contextTime:10.06});
  const final=last();
  output(10.08,{viseme:'bite'});
  assert.equal(last(),final);
  send('rendered',{id:2,turn:1,contextTime:10.09});
  output(10.09,{id:2,viseme:'wide'});
  assert.equal(last().viseme,'wide');
  send('played',{id:2,turn:1,contextTime:10.11,queueEmpty:true});
  assert.equal(last().mouthOpen,0);
});

test('la largeur des lèvres est indépendante du tour précédent',()=>{
  const current=bench(), fresh=bench();
  current.start();
  current.output(10,{predictedPhone:'u'});
  for (const {start,output} of [current,fresh]) {
    start(2,2);
    output(10.03,{turn:2,id:2,predictedPhone:'a'});
  }
  assert.equal(current.last().lipWidth,fresh.last().lipWidth);
});

test('la fin arrondie du WAV ne prolonge jamais une pose au-delà du dernier échantillon',()=>{
  const cues=cuesFor({version:1,durationMs:90,cues:[{startMs:0,endMs:90,shape:'wide'}]},89.7);
  assert.equal(shapeAt(cues,88),'wide');
  assert.equal(shapeAt(cues,89.7),'rest');
});
