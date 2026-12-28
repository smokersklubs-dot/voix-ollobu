import test from 'node:test';
import assert from 'node:assert/strict';
import {createCompanionDriver} from '../sdk/companion-driver.mjs';
import {companionOutput} from '../sdk/companion.mjs';

function run(reducedMotion=false) {
  const timers=[];
  const driver=createCompanionDriver({botId:'test',profile:'gentle',onFrame(){},reducedMotion,
    schedule: fn=>timers.push(fn), cancel(){}});
  const send=(type,time,fields={})=>driver.handle({type,id:1,turn:5,contextTime:time,...fields});
  const sound=(time,level,fields={})=>send('level',time,{source:'output',level,...fields});
  return {send,sound,get:driver.current,timers};
}

test('émotion et accents uniquement sur le signal rendu, sans texte mémorisé',()=>{
  const {send,sound,get}=run();
  send('reply',0,{text:'Bravo !'});
  send('rendered',1,{text:'Bravo, exemple confidentiel !'});
  sound(1,0);
  assert.equal(get().gesture,null);
  assert.equal(get().smile,0);
  sound(1.02,.04);
  const low=get();
  sound(1.04,.22);
  const peak=get();
  assert.equal(peak.gesture,'celebrate');
  assert.ok(peak.accent>low.accent && peak.browLift>low.browLift && peak.smile>low.smile);
  assert.ok(peak.gazeY<low.gazeY);
  assert.equal(peak.evidence,'energy');
  assert.equal(peak.viseme,null);
  assert.ok(!JSON.stringify(peak).includes('confidentiel'));
  send('rendered',1.05,{text:'',id:2});
  sound(1.15,.22,{id:2});
  assert.equal(get().gesture,'celebrate');
  assert.ok(get().accent<peak.accent);
  sound(1.17,.25,{id:2,viseme:'closed'});
  assert.equal(get().mouthOpen,0);
  send('interrupted',1.2);
  assert.equal(get().accent+get().smile+get().browLift+get().mouthOpen,0);
  sound(1.33,.25,{id:2});
  assert.equal(get().mouthOpen,0);
});

test('chevauchement local, silence immédiat puis reprise à la première preuve du même curseur',()=>{
  const {send,sound,get,timers}=run();
  send('rendered',1,{text:'On continue ?'});
  sound(1.03,.18);
  assert.equal(get().gesture,'question');
  send('playbackPaused',1.04);
  assert.equal(get().mouthOpen,0);
  timers.at(-1)();
  send('playbackResumed',1.11,{id:2});
  sound(1.13,.14);
  assert.equal(get().mouthOpen,0);
  send('playbackResumed',1.17);
  sound(1.14,.15);
  assert.equal(get().mouthOpen,0);
  sound(1.21,.2);
  assert.ok(get().mouthOpen>0);
  send('playbackPaused',1.24);
  send('barge_in',1.3,{turn:6});
  send('playbackResumed',1.4);
  sound(1.5,.14);
  assert.equal(get().mouthOpen,0);
});

test('mouvements réduits, silence et invalidation en cas de retard',()=>{
  for (const text of ['Prends ton temps.','Take your time.','慢慢来。','Je suis désolée.']) {
    const {send,sound,get}=run(true);
    send('rendered',1,{text});
    sound(1,.06);
    sound(1.02,.21);
    assert.equal(get().gesture,'reassure');
    assert.equal(get().browLift+get().accent+Math.abs(get().gazeY),0);
    sound(1.04,.18,{renderAgeMs:NaN});
    assert.equal(get().mouthOpen+get().smile,0);
  }
  let shape, level;
  const output=companionOutput({viseme:x=>shape=x,level:x=>level=x});
  output({type:'level',source:'output',level:.11,viseme:'round'});
  output({type:'playbackPaused'});
  assert.deepEqual([level,shape],[0,null]);
});

test('les canaux simples bloquent les niveaux tardifs et attendent une preuve de reprise',()=>{
  let level;
  const consume=companionOutput({level:x=>level=x});
  const send=(type,turn=4,id=5)=>consume({type,turn,id,source:'output',level:.13});
  send('rendered'); send('level');
  assert.equal(level,.13);
  send('playbackPaused'); send('level'); send('playbackResumed',4,6); send('level');
  assert.equal(level,0);
  send('playbackResumed'); send('level');
  assert.equal(level,.13);
  send('interrupted'); send('rendered'); send('level');
  assert.equal(level,0);
  send('rendered',5,7); send('level',5,7);
  assert.equal(level,.13);
  send('silence');
});

test('après un silence ou la fin du tour, les anciens niveaux ne réactivent aucun canal',()=>{
  let level,shape,speaking;
  const consume=companionOutput({level:x=>level=x,viseme:x=>shape=x,speaking:x=>speaking=x});
  const send=(type,id,turn=3)=>consume({type,id,turn,source:'output',level:.12,viseme:'wide'});
  const checkRest=()=>assert.deepEqual([level,shape,speaking],[0,null,false]);
  send('rendered',10); send('level',10);
  assert.equal(shape,'wide');
  send('silence'); send('level',10); checkRest();
  send('rendered',10); send('level',10); checkRest();
  // A local silence between clauses is not the end of the turn.
  send('rendered',11); send('level',11);
  assert.equal(shape,'wide');
  send('drained',11,2);
  assert.equal(shape,'wide');
  send('drained',11); send('level',11); checkRest();
  send('rendered',12,4); send('level',12,4);
  assert.equal(shape,'wide');
  send('played',12,4);
  consume({type:'level',id:12,turn:4,source:'output',level:.11,viseme:'bite'});
  assert.equal(shape,'wide');
  send('rendered',13,4);
  consume({type:'level',id:12,turn:4,source:'output',level:.11,viseme:'bite'});
  assert.equal(shape,'wide');
  consume({type:'played',id:13,turn:4,queueEmpty:true});
  checkRest();
});

test('les hôtes sans identifiant de fragment conservent le repli sur le niveau',()=>{
  let speaking;
  const consume=companionOutput({speaking:x=>speaking=x});
  for (let i=0;i<2;++i) {
    consume({type:'level',source:'output',level:.14});
    assert.equal(speaking,true);
    consume({type:'silence'});
    assert.equal(speaking,false);
  }
});
