// Optional local-contract proof against reviewed Git blobs. Read only from an
// authorized checkout. No Ollobu files, character assets or TS output bundled.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync, mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { stripTypeScriptTypes } from 'node:module';
import { pathToFileURL } from 'node:url';
import { createCompanionDriver } from '../sdk/companion-driver.mjs';
import { createOllobuPose } from '../sdk/ollobu-companion.mjs';
import { cuesFor, shapeAt } from '../sdk/companion.mjs';

const checkout=process.env.OLLOBU_CHECKOUT;
const revision='49309ac441f136f1df6e8ee113b522d4697bbbe7';
const manifest='server/src/clientshared/companionAnimation.ts';
const reviewed={
  historical:[manifest,'61976c7b2ac0285bf76ddbd015b4d434e258d722'],
  animation:[manifest,'e526494cfda2ce0c46ab984d3a9397f769590b38'],
  presence:['server/src/clientshared/companionPlayProfile.ts','3ff27b2605746baa8c6db62b44d381b51bc5dca9'],
  energy:['server/src/clientshared/companionSpeechMotion.ts','1c29bbe25b648b3dc58ddf5b8005c9b5e406d77c'],
  viseme:['server/src/clientshared/companionVisemes.ts','0bd5df142c533c8a2fcb313847e409f2cd42016d'],
  motion:['mobile/src/voice/playbackMotion.ts','160e40a2f2dfa6b43b55aa0ba245d7717a97d942']
};

async function copies(t,modules) {
  const local=mkdtempSync(join(tmpdir(),'voix-contrats-'));
  t.after(()=>rmSync(local,{recursive:true,force:true}));
  const loaded={};
  for (const name of modules) {
    const [path,hash]=reviewed[name];
    const git=(args,input)=>execFileSync('git',['--no-lazy-fetch','-C',checkout,...args],{input});
    const bytes=name==='historical' ? git(['show',revision+':'+path]) : readFileSync(join(checkout,path));
    assert.equal(git(['hash-object','--stdin'],bytes).toString().trim(),hash,'Version locale non examinée de '+name);
    const copy=join(local,name+'.mjs');
    writeFileSync(copy,stripTypeScriptTypes(bytes.toString(),{mode:'transform'}),{mode:0o600});
    loaded[name]=await import(pathToFileURL(copy));
  }
  return loaded;
}

function frames(name,options={}) {
  const driver=createCompanionDriver({botId:name,profile:'bright',onFrame(){},...options});
  driver.handle({type:'rendered',id:1,turn:1,contextTime:5});
  const sample=(ms,viseme)=>driver.handle({type:'level',id:1,turn:1,source:'output',level:.17,
    contextTime:5+ms/1000,viseme});
  return {driver,sample};
}

for (const name of ['historical','animation']) {
  test('boucles du manifeste Ollobu, sans visuel ni substitution, '+name,
    {skip:!checkout || (name!=='historical' && process.env.OLLOBU_REV!=='worktree')},async t=>{
    const animation=(await copies(t,[name]))[name];
    const ids=Object.keys(animation.ANIMATED_COMPANIONS);
    assert.ok(ids.length>0);
    const {driver,sample}=frames('local');
    sample(0,null);
    for (const characterId of ids) {
      const pose=createOllobuPose({botId:'local',characterId,animation});
      const result=pose(driver.current());
      assert.equal(result.characterId,characterId);
      assert.equal(result.kind,'loop');
      assert.ok(animation.ANIMATED_COMPANIONS[characterId].includes(result.mood));
      assert.equal(pose(driver.current(),{hostState:'working'}),null);
    }
    t.diagnostic('Identités vérifiées dans le manifeste, sans charger d’illustration '+ids.length);
    driver.dispose();
  });
}

test('canaux natifs, piste, énergie, priorités et remplacement de l’appel',
  {skip:!checkout || process.env.OLLOBU_REV!=='worktree'},async t=>{
  const {animation,viseme,energy,presence,motion}=await copies(t,['animation','viseme','energy','presence','motion']);
  let clock=0;
  const visemes=new viseme.VisemeChannel(()=>clock);
  const channel=new motion.PlaybackMotionChannel(()=>clock);
  const levels=[];
  const unsubscribe=channel.subscribe('bot',v=>levels.push(energy.companionSpeechEnergy(v)),energy.SPEECH_STALE_MS);
  t.after(unsubscribe);
  const {driver,sample}=frames('bot',{motion:channel,visemes});
  const characterId=Object.keys(animation.ANIMATED_COMPANIONS)[0];
  const base={botId:'bot',characterId,animation,presence,validateVisemeRig:viseme.validateVisemeRig};
  // This is a shape/path validation fixture. No file is requested or approved.
  const approvedRig=Object.fromEntries(viseme.VISEMES.map(s=>[s,'/companions/visemes/256/'+characterId+'-'+s+'.webp']));
  const pose=createOllobuPose({...base,approvedRig});
  const invalidPose=createOllobuPose({...base,approvedRig:{...approvedRig,mid:'/mismatch.webp'}});
  const raw={mouthCues:[...'XABCDEFGH'].map((value,i)=>({start:i/20,end:(i+1)/20,value}))};
  const track=viseme.rhubarbTrack(raw,450);
  assert.ok(track);
  const cues=cuesFor(track,450);
  for (let ms=0;ms<=450;ms++) {
    const expected=viseme.visemeAt(track,ms);
    assert.equal(shapeAt(cues,ms),expected);
    sample(ms,shapeAt(cues,ms));
    assert.equal(visemes.read('bot'),expected);
    assert.equal(visemes.read('other'),null);
    assert.equal(pose(driver.current()).shape,expected);
    assert.equal(invalidPose(driver.current()).kind,'loop');
    assert.ok(levels.at(-1)>0);
  }
  const clipped=viseme.parseVisemeTrack({...track,cues:[{startMs:0,endMs:463,shape:'bite'}]},450);
  assert.deepEqual(cuesFor({...track,cues:[{startMs:0,endMs:463,shape:'bite'}]},450),clipped.cues);
  clock=221;
  assert.equal(visemes.read('bot'),null);
  driver.handle({type:'phoneme',id:1,turn:1,phoneme:'a',contextTime:5.46});
  sample(465,null);
  assert.equal(driver.current().evidence,'phoneme');
  assert.equal(visemes.read('bot'),null);
  assert.equal(pose(driver.current()).kind,'loop');
  const next=frames('bot',{motion:channel,visemes});
  next.sample(15,'round');
  driver.dispose();
  assert.equal(visemes.read('bot'),'round');
  assert.ok(levels.at(-1)>0);
  next.driver.handle({type:'barge_in',turn:2});
  assert.equal(levels.at(-1),0);
  assert.equal(visemes.read('bot'),null);
  next.driver.dispose();
  t.diagnostic('451 positions, 9 formes simulées, priorités et isolation de deux appels successifs');
});
