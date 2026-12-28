import test from 'node:test';
import assert from 'node:assert/strict';
import {createWorkspace} from '../sdk/workspace.mjs';

test('workspace keeps scope in the bearer, never retries a task approval',async()=>{
  const requests=[];
  const authorize=()=> 'first';
  const transport=async(url,options)=>{
    requests.push({url,options});
    return new Response(JSON.stringify({missions:[]}),{status:options.body?.includes('approve')?409:200});
  };
  const desk=createWorkspace({botId:'demo',authorize,transport});
  await desk.status();
  await desk.remember();
  await desk.forget();
  const id='x'.repeat(24);
  await assert.rejects(desk.decide('approve',id),{status:409});
  assert.equal(requests.length,4);
  for (const {url,options} of requests) {
    assert.equal(url,'/v1/workspace/demo');
    assert.equal(options.headers.Authorization,'Bearer first');
    assert.equal(options.redirect,'error');
    assert.equal(options.cache,'no-store');
    assert.equal(options.credentials,'omit');
  }
  assert.deepEqual(JSON.parse(requests[3].options.body),{action:'approve',id});
  assert.throws(()=>desk.decide('send',id));
  assert.throws(()=>desk.decide('approve','bad'));
  assert.throws(()=>createWorkspace({botId:'../another',authorize,transport}));
});
