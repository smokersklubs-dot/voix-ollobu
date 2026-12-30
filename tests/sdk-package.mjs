import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,rm,writeFile} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {fileURLToPath} from 'node:url';

test('le paquet privé s’installe hors ligne avec le worklet et les seuls modules attendus',async t=>{
  const cwd=await mkdtemp(join(tmpdir(),'ollobu-sdk-'));
  t.after(()=>rm(cwd,{recursive:true,force:true}));
  const project=fileURLToPath(new URL('../sdk',import.meta.url));
  const manifest=JSON.parse(await readFile(join(project,'package.json'),'utf8'));
  const opts={cwd,encoding:'utf8',timeout:30000,env:{
    ...process.env,npm_config_cache:join(cwd,'.cache'),npm_config_update_notifier:'false'
  }};
  const npm=(...args)=>execFileSync('npm',[...args,'--offline','--ignore-scripts','--no-fund','--no-audit'],opts);
  await writeFile(join(cwd,'package.json'),'{"name":"consumer","private":true,"type":"module"}');
  const [packed]=JSON.parse(npm('pack',project,'--json'));
  assert.equal(packed.name,'@ollobu/voice-web');
  assert.deepEqual(packed.files.map(f=>f.path).sort(),[
    'README.md','agent-results.mjs','audio-worklet.mjs','companion-driver.mjs','companion.mjs',
    'device-check.mjs','index.mjs','ollobu-companion.mjs','package.json','ticket.mjs','voice.mjs','workspace.mjs'
  ]);
  assert.equal(manifest.private,true);
  assert.equal(manifest.license,'UNLICENSED');
  npm('install','./'+packed.filename);
  execFileSync(process.execPath,['--input-type=module','-e',`
    import assert from 'node:assert/strict';
    import {readFile} from 'node:fs/promises';
    import {VoiceClient, createTicketProvider} from '@ollobu/voice-web';
    import {VoiceClient as Raw} from '@ollobu/voice-web/voice';
    import {createCompanionDriver} from '@ollobu/voice-web/companion-driver';
    import {createWorkspace} from '@ollobu/voice-web/workspace';
    assert.equal(VoiceClient,Raw);
    assert.equal(typeof createCompanionDriver,'function');
    assert.equal(typeof createWorkspace,'function');
    assert.equal(typeof createTicketProvider(),'function');
    const worklet = new URL('./audio-worklet.mjs',import.meta.resolve('@ollobu/voice-web/voice'));
    assert.equal(import.meta.resolve('@ollobu/voice-web/audio-worklet.mjs'),worklet.href);
    assert.ok((await readFile(worklet,'utf8')).includes("registerProcessor("));
    await assert.rejects(import('@ollobu/voice-web/private'),{code:'ERR_PACKAGE_PATH_NOT_EXPORTED'});
  `],opts);
});
