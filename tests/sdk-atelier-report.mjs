import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createDeviceCheck} from '../sdk/device-check.mjs';
import {createRouteReview} from '../demo/phone-routes.mjs';
import {readReport, MAX_REPORT_BYTES} from '../demo/atelier-report.mjs';

const bench = () => JSON.parse(readFileSync(new URL('../docs/v16/rendu.json', import.meta.url), 'utf8'));
const read = file => readReport(JSON.stringify(file));
const ready = {type:'ready', mode:'call', voice:'ff_amelie'};
function play(target, turn, ms, confirmed=true) {
  function send(type, extra) {
    target.handle({type, turn, id:turn, ...extra});
  }
  send('vad', {speaking:true});
  send('level', {source:'input', atMs:1, level:.01});
  send('vad', {speaking:false});
  send('rendered');
  send('level', {source:'output', atMs:1+ms, level:.02});
  send('played');
  send('drained', {renderConfirmed:confirmed});
}

test('atelier · le relevé V16 est lu sans le texte des tests ni ses identifiants', () => {
  const file = bench();
  const report = read(file);
  assert.equal(report.kind, 'bench');
  assert.equal(report.count, 4);
  assert.equal(report.fast, 0);
  assert.equal(report.medianMs, 2210);
  assert.equal(report.meanMs, 2195.75);
  assert.equal(report.p90Ms, 2680);
  assert.deepEqual(report.samples[2], {
    mode:'offline', onsetMs:1683, sttMs:416, firstReplyMs:1091, drainedMs:2417
  });
  file.turns[1].answer = 'confidentiel';
  file.backend.stt = 'confidentiel';
  file.key = 'confidentiel';
  assert.deepEqual(read(file), report);
  assert.doesNotMatch(JSON.stringify(report), /Tokyo|Japon|sha256|confidentiel/);
});

test('atelier · seules les lectures confirmées comptent, seuil strict et P90 au rang supérieur', () => {
  const file = bench();
  file.turns = Array.from({length:11}, (_, i) => ({
    mode:'audio', renderConfirmed:i !== 10, sttMs:20, replyMs:50, onsetMs:795+i, drainedMs:990
  }));
  const r = read(file);
  assert.equal(r.count, 10);
  assert.equal(r.fast, 5);
  assert.equal(r.medianMs, 799.5);
  assert.equal(r.p90Ms, 803);
  file.turns = file.turns.slice(10);
  assert.deepEqual(read(file), {kind:'bench', samples:[], count:0, fast:null,
    medianMs:null, p90Ms:null, meanMs:null, minMs:null, maxMs:null});
});

test('atelier · export réel du SDK, aucun tour inventé à partir des agrégats', () => {
  const check = createDeviceCheck();
  check.handle({...ready, mode:'preview'});
  play(check, 1, 200);
  assert.equal(read(check.report()).count, 0);
  check.handle(ready);
  play(check, 1, 799);
  play(check, 2, 650, false);
  assert.equal(read(check.report()).fast, 1);
  play(check, 3, 800);
  play(check, 4, 810);
  const file = check.report();
  file.transcript = 'confidentiel';
  assert.deepEqual(read(file), {kind:'device', samples:[], count:3, fast:null,
    medianMs:null, p90Ms:null, meanMs:803, minMs:799, maxMs:810});
  file.timings.call.onsetMs.sumMs = 3*810;
  assert.throws(() => read(file), TypeError);
});

test('atelier · les mesures par sortie restent ordonnées par délai et identifiées par sortie', () => {
  const review = createRouteReview();
  for (const [mode, times] of [['speaker',[800,799,799]], ['bluetooth',[900]]]) {
    review.select(mode);
    review.begin('call', ready);
    review.handle(ready);
    times.forEach((ms,i) => play(review, i+1, ms));
    review.end();
  }
  const file = review.report();
  const report = read(file);
  assert.equal(report.kind,'routes');
  assert.equal(report.fast,2);
  assert.equal(report.count,4);
  assert.deepEqual(report.samples.map(t => [t.mode,t.onsetMs]), [
    ['speaker',799],['speaker',799],['speaker',800],['bluetooth',900]
  ]);
  file.speaker.bins[0][1] = 100000;
  assert.throws(() => read(file), TypeError);
  file.speaker.bins[0][1] = 3;
  assert.throws(() => read(file), TypeError);
});

test('atelier · formats inconnus, données incohérentes et limite en octets UTF-8', () => {
  for (const value of [undefined, '', 'secret {', 'null', '[]', '{}', '{"turns":[]}', '{"schema":"voix-ollobu-device/3"}']) {
    assert.throws(() => readReport(value), e => e instanceof TypeError && !e.message.includes('secret'));
  }
  for (const change of [
    f=>{f.schema='inconnu'}, f=>{f.turns[0].onsetMs='123'},
    f=>{f.turns[0].mode='secret'}, f=>{f.turns[0].drainedMs=10},
    f=>{f.turns[0].sttMs=-1}, f=>{f.turns[0].renderConfirmed='true'}
  ]) {
    const file = bench();
    change(file);
    assert.throws(() => read(file), TypeError);
  }
  assert.throws(() => readReport('é'.repeat(MAX_REPORT_BYTES/2+1)), RangeError);
  assert.throws(() => readReport(' '.repeat(MAX_REPORT_BYTES+1)), RangeError);
});
