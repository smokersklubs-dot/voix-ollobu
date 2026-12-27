import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { mkdtempSync, writeFileSync, readFileSync, mkdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';

const checkout = process.env.OLLOBU_CHECKOUT;
const ref='49309ac441f136f1df6e8ee113b522d4697bbbe7';
const paths=['server/src/voice/session.ts','mobile/src/voice/serverCall.ts','web/src/lib/voice.ts',
  'web/src/components/CallBar.tsx','mobile/src/components/CallPanel.tsx'];

for (const worktree of [false,true]) test(
  'correctif capture sur copie temporaire de cinq fichiers Ollobu, '+(worktree?'chantier local':'révision historique'), {
  skip:!checkout ? 'OLLOBU_CHECKOUT absent, correctif externe non testé' :
    worktree && process.env.OLLOBU_REV!=='worktree' ? 'chantier local non demandé' : false
},t=>{
  const ts=createRequire(resolve(checkout,'mobile/package.json'))('typescript');
  const root=mkdtempSync(join(tmpdir(),'ollobu-check-'));
  t.after(()=>rmSync(root,{recursive:true,force:true}));
  for (const file of paths) {
    mkdirSync(dirname(join(root,file)),{recursive:true});
    writeFileSync(join(root,file),worktree ? readFileSync(join(checkout,file)) : execFileSync('git',['--no-lazy-fetch','-C',checkout,'show',ref+':'+file]));
  }
  const python=process.env.PYTHON || 'python3';
  const script=fileURLToPath(new URL('../scripts/prepare_capture_patch.py',import.meta.url));
  const input=execFileSync(python,[script,'--checkout',checkout,...(worktree?['--worktree']:[])]);
  if (worktree) {
    // Change the last blob in the disposable copy and require zero partial output.
    const path=join(root,paths.at(-1)), original=readFileSync(path);
    writeFileSync(path,Buffer.concat([original,Buffer.from('\n')]));
    const mismatch=spawnSync(python,[script,'--checkout',root,'--worktree']);
    assert.notEqual(mismatch.status,0);
    assert.match(mismatch.stderr.toString(),/Contenu local inattendu/);
    assert.equal(mismatch.stdout.length,0);
    writeFileSync(path,original);
  }
  for (const args of [['--check'],[]]) {
    execFileSync('git',['apply','--no-index',...args,'-'],{cwd:root,input});
  }
  function compile(source,fileName='fragment.ts') {
    const result=ts.transpileModule(source,{fileName,reportDiagnostics:true,
      compilerOptions:{target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS}});
    assert.deepEqual(result.diagnostics.map(d=>d.messageText),[]);
    return result.outputText;
  }
  const sources=paths.map(path=>{
    const src=readFileSync(join(root,path),'utf8');
    compile(src,path);
    return ts.createSourceFile(path,src,ts.ScriptTarget.Latest,true);
  });
  function find(index,predicate) {
    const visit=n=>predicate(n) ? n : ts.forEachChild(n,visit);
    const node=visit(sources[index]);
    assert.ok(node,'AST missing for '+paths[index]);
    return node.getText(sources[index]);
  }
  const declaration=(index,name)=>find(index,n=>
    (ts.isFunctionDeclaration(n)||ts.isClassDeclaration(n))&&n.name?.text===name).replace(/^export /,'');
  const evaluate=(src,env)=>runInNewContext(compile(src),env,{timeout:1000});

  // Exercise the altered server callback with inert dependencies and no agent.
  for (const realtime of [false,true]) {
    const handlers={},replies=[];
    const ws={on:(name,fn)=>{handlers[name]=fn;},readyState:1,OPEN:1,bufferedAmount:0,
      send:s=>replies.push(JSON.parse(s)),close:assert.fail};
    const bot={id:'bot',userId:'owner',kind:'agent'};
    const env={ws,bot, Buffer, SAMPLE_RATE:16000, MAX_CALL_MS:1000, voiceSettings:()=>({stt:{},tts:{}}),
      trackOwnerSpeech(){},bots:{byId:()=>bot},subscribe(){},setTimeout(){},setInterval(){},
      CallWatch:class { botActive(){} audio(){} },botAccess:()=>({bot,owner:true,canTalk:true}),
      privateViewOf:()=>null,realtimeStatus:()=>({available:realtime}),usesPrivateVoice:()=>false,
      startRealtimeCall:()=>({bridge:{onAudio(){},setMuted(){}},cancelDelegations(){}}),
      sttFor:()=>1,ttsFor:()=>1,VoiceSession:class { onAudio(){} setMuted(on){this.muted=on;} },
      callPhrases(){},callStarted:()=>1,noteCall(){},voiceStatus:()=>({}),previewSpokenTarget(){}};
    evaluate(declaration(0,'runCall')+'\nrunCall(ws,bot,{id:"owner"},()=>true,null)',env);
    const control=m=>handlers.message(JSON.stringify(m),false);
    const pcm=n=>handlers.message(Buffer.alloc(n),true);
    pcm(640);
    control({type:'hello',sampleRate:16000});
    assert.equal(replies[0].captureAck,true);
    pcm(0); pcm(3); pcm(40000);
    assert.equal(replies.length,1);
    pcm(640); pcm(640);
    assert.equal(replies.length,2);
    assert.equal(replies[1].type,'capture_ready');
    control({type:'mute',on:true,captureEpoch:1});
    pcm(640);
    assert.equal(replies.length,2);
    control({type:'mute',on:false,captureEpoch:2});
    pcm(640);
    assert.equal(replies.at(-1).captureEpoch,2);
  }

  for (const mobile of [false,true]) for (const captureAck of [false,true]) {
    const state={botId:'bot',pipeline:'server',muted:false};
    const wire=[];
    const ws={readyState:1,send:m=>{if(typeof m==='string') wire.push(JSON.parse(m));}};
    const patch=p=>Object.assign(state,p);
    const controls={};
    if (mobile) {
      const deps={connect:()=>ws,lang:'fr',muted:()=>state.muted,patch,lines(){},
        audio:{startCapture:()=>true,onPcm:fn=>{controls.pcm=()=>fn('AA==',0);},onPlayed(){}}};
      evaluate(declaration(1,'ServerCall')+
        '\nconst call=new ServerCall(deps); call.start(); ws.onopen(); controls.mute=(v)=>call.mute(v)',
        {deps,ws,controls,OPEN:1,fromBase64:()=>new Uint8Array(640)});
    } else {
      const assign=key=>find(2,n=>ts.isBinaryExpression(n)&&n.left.getText(sources[2])===key);
      const c={botId:'bot',ws,sources:new Map(),captureEpoch:0};
      evaluate(['let ready=false', assign('node.port.onmessage'),assign('ws.onmessage'),
        declaration(2,'serverMute'),'controls.mute=serverMute',
        'controls.pcm=()=>node.port.onmessage({data:{pcm:new ArrayBuffer(640),level:0}})'].join(';\n'),
        {ws,c,conn:c,node:{port:{}},WebSocket:{OPEN:1},controls,patch,micLevel(){},voiceMark(){},getCall:()=>state});
    }
    const receive=m=>ws.onmessage({data:JSON.stringify(m)});
    receive({type:'ready',captureAck});
    if (worktree && mobile && captureAck) assert.equal(state.status,'connecting');
    assert.equal(state.listening,false);
    receive({type:'capture_ready',captureEpoch:0});
    assert.equal(state.listening,false);
    if (!captureAck) {
      receive({type:'vad',speaking:true});
      assert.equal(state.listening,false);
      controls.pcm();
      receive({type:'capture_ready',captureEpoch:0});
      assert.equal(state.listening,false);
      receive({type:'vad',speaking:true});
      assert.equal(state.listening,true);
      continue;
    }
    controls.pcm();
    receive({type:'capture_ready',captureEpoch:0});
    assert.equal(state.listening,true);
    state.muted=true; controls.mute(true);
    receive({type:'capture_ready',captureEpoch:0});
    assert.equal(state.listening,false);
    state.muted=false; controls.mute(false);
    assert.equal(state.listening,false);
    controls.pcm();
    receive({type:'capture_ready',captureEpoch:0});
    assert.equal(state.listening,false);
    receive({type:'capture_ready',captureEpoch:wire.at(-1).captureEpoch});
    assert.equal(state.listening,true);
  }
  // Existing components used "live" alone to choose the listening caption.
  for (const listening of [false,true]) {
    const call={status:'live',pipeline:'server',listening};
    const env={call,t:key=>key,cardWaiting:()=>null};
    const view=evaluate(declaration(3,'callView')+'\ncallView(call,{},[],0,t,"bot")',env);
    assert.equal(view.status,listening?'call.listening':'common.connecting');
    assert.equal(view.halo,listening?'is-listening':'');
    const label=find(4,n=>ts.isVariableDeclaration(n)&&n.name.getText(sources[4])==='state');
    assert.equal(evaluate('const '+label+'; state;',env),listening?'call.listening':'call.connecting');
  }
  t.diagnostic('git apply, TS/TSX '+ts.version+', two server modes, two clients, two status labels');
});
