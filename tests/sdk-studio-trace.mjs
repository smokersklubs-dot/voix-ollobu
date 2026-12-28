import test from 'node:test';
import assert from 'node:assert/strict';
import { callTrace } from '../demo/call-trace.mjs';

function run() {
  let view;
  const trace = callTrace(snapshot => { view = snapshot; });
  const send = (type, options = {}) => {
    trace.handle({type,turn:1,...options});
    return view;
  };
  return send;
}

test('A call begins only on capture evidence and ends only on playback evidence', () => {
  const send = run();
  assert.equal(send('ready').rows[0].value, '—');
  assert.equal(send('level').rows[0].value, '—');
  assert.equal(send('listening').rows[0].value, 'Micro confirmé');
  send('vad', {speaking:true});
  send('partial', {text:'DO NOT RETAIN'});
  assert.equal(send('vad', {speaking:false,pauseMs:400}).rows[0].value, 'Pause de 400 ms');
  send('final', {text:'DO NOT RETAIN'});
  send('reply', {text:'DO NOT RETAIN'});
  const model = send('metrics', {sttMs:0,firstTokenMs:41.6,firstReplyMs:90,firstAudioMs:120});
  assert.deepEqual(model.rows.slice(1,5).map(r=>r.value), ['0 ms','42 ms','90 ms','120 ms']);
  assert.ok(!JSON.stringify(model).includes('DO NOT RETAIN'));
  assert.equal(model.rows[5].value, '—');
  assert.equal(send('rendered', {latencyMs:150}).signal, '');
  const signal = send('signal', {latencyMs:153,inputToSignalMs:550});
  assert.equal(signal.signal, '153 ms');
  assert.equal(signal.total, '550 ms');
  send('played');
  assert.equal(send('silence').rows[6].value, '—');
  assert.equal(send('rendered', {latencyMs:null}).rows[5].value, '150 ms');
  assert.equal(send('drained', {renderConfirmed:true}).rows[6].value, 'Confirmé');
});

test('Stop suppresses late replies and an automatic barge-in permits the next VAD', () => {
  const send = run();
  send('vad',{speaking:true});
  send('interrupted');
  send('reply');
  send('barge_in',{turn:2});
  send('drained',{renderConfirmed:true});
  assert.equal(send('signal',{latencyMs:9}).signal, '');
  assert.equal(send('listening',{turn:2}).headline, 'Interruption confirmée');
  send('vad',{turn:2,speaking:true});
  assert.equal(send('metrics',{turn:1,firstAudioMs:10}).rows[4].value, '—');
  assert.equal(send('metrics',{turn:2,hostMs:15}).rows[2].name, 'Application');
  send('status',{state:'reconnecting'});
  assert.equal(send('ready').rows[0].value, '—');
  assert.equal(send('vad',{speaking:true}).status, 'active');
  assert.equal(send('close').status, 'stopped');
});

test('An absent signal, absent playback or absent acknowledgement cannot confirm a turn', () => {
  for (const skip of ['signal','rendered','played','ack']) {
    const send = run();
    send('listening');
    send('vad',{speaking:true});
    for (const type of ['rendered','signal','played']) if (type !== skip) send(type,{latencyMs:50});
    assert.equal(send('drained',{renderConfirmed:skip!=='ack'}).status, 'stopped');
  }
});

test('A local pause does not cancel the turn. No resumption after a confirmed cut.', () => {
  const send = run();
  send('listening');
  send('vad',{speaking:true});
  send('rendered',{latencyMs:102});
  send('signal',{latencyMs:110});
  assert.equal(send('playbackPaused').headline, 'Lecture en pause');
  assert.equal(send('playbackResumed').headline, 'Reprise de la lecture');
  send('playbackPaused');
  send('barge_in',{turn:2});
  const late = send('playbackResumed');
  assert.equal(late.headline, 'Interruption confirmée');
  assert.equal(late.rows[5].value, '102 ms');
});
