/**
 * Load an authorized Ollobu checkout, never vendoring the host's source.
 * Run via python -m scripts.check_ollobu. Only a loopback worker is eligible.
 */
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFileSync, realpathSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {join, sep} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const [checkout, port] = process.argv.slice(2);
assert.match(port, /^[1-9]\d{0,4}$/);
const base = realpathSync(join(checkout, 'server', 'src')) + sep;
const files = new Map();
const resolver = registerHooks({
  resolve(spec, ctx, next) {
    // The unbuilt TS server refers to both .js and .ts siblings.
    if (spec.startsWith('node:')) return next(spec, ctx);
    const url = new URL(spec.replace(/\.js$/, '.ts'), ctx.parentURL);
    const src = realpathSync(fileURLToPath(url));
    assert(src.startsWith(base) && src.endsWith('.ts'));
    files.set(src.slice(base.length), createHash('sha256').update(readFileSync(src)).digest('hex'));
    return next(url.href, ctx);
  }
});
const host = name => import(pathToFileURL(join(base, 'voice', name + '.ts')).href);
const {kokoroVoices, kokoroTts, kokoroTtsStream} = await host('kokoro');
const {wavOf, wavDurationMs} = await host('vad');
const {whisperFields, whisperText} = await host('whisper-context');
resolver.deregister();

const ep = {url:'http://127.0.0.1:' + port, trusted:true};
const voices = await kokoroVoices(ep);
const byId = new Map(voices.map(v => [v.id,v]));
assert.equal(byId.get('ff_amelie')?.language, 'fr');
assert.equal(byId.get('fm_theo')?.language, 'fr');
assert.equal(byId.get('ff_amelie')?.gender, 'female');
assert.equal(byId.get('fm_theo')?.gender, 'male');

function validate(buf) {
  assert(Buffer.isBuffer(buf) && buf.length>44 && buf.length%2===0);
  assert.equal(buf.toString('latin1', 0, 4), 'RIFF');
  assert.equal(buf.readUInt32LE(24),24000);
  assert.equal(buf.readUInt16LE(22),1);
  assert.equal(buf.readUInt16LE(34),16);
  assert.equal(buf.readUInt32LE(40), buf.length-44);
  assert(wavDurationMs(buf)>0);
  return buf.subarray(44);
}

const text = 'Bonjour, comment allez-vous aujourd’hui ?';
const observations=[];
const hashes = new Set();
for (const voice of ['ff_amelie','fm_theo']) {
  const request = {text, voice, speed:1};
  const full = await kokoroTts(ep,request);
  validate(full);
  const t0 = performance.now();
  let firstMs;
  const chunks=[];
  for await (const chunk of kokoroTtsStream(ep, request)) {
    firstMs ??= Math.round(performance.now()-t0);
    chunks.push(validate(chunk));
  }
  assert(chunks.length>1);
  const pcm = Buffer.concat(chunks);
  assert(pcm.some(x=>x!==0));
  const sha256 = createHash('sha256').update(pcm).digest('hex');
  hashes.add(sha256);
  const raw = execFileSync('ffmpeg',['-hide_banner','-loglevel','error','-f','s16le','-ar','24000','-ac','1',
    '-i','pipe:0','-ar','16000','-ac','1','-f','s16le','pipe:1'], {input:pcm,timeout:10000});
  const clip = wavOf(new Int16Array(Uint8Array.from(raw).buffer),16000);
  const form=new FormData();
  const fields = whisperFields(clip,'fr',true,true,true);
  assert.equal(fields.no_context,'true');
  form.append('file',new Blob([clip],{type:'audio/wav'}),'voice.wav');
  for(const [k,v] of Object.entries(fields)) form.append(k,v);
  const reply=await fetch(ep.url+'/inference',{method:'POST',body:form,signal:AbortSignal.timeout(30000)});
  assert.equal(reply.status,200);
  const transcription=whisperText((await reply.json()).text);
  const words=s=>s.toLocaleLowerCase('fr').replace(/[^\p{L}\p{N}]+/gu,' ').trim();
  assert(words(transcription).includes('bonjour'));
  observations.push({voice,fullMs: Math.round(wavDurationMs(full)), firstChunkMs:firstMs,
    chunkCount:chunks.length,streamMs:Math.round(pcm.length/48), sha256,
    requestedAudioContext:fields.audio_ctx,transcription,exactWords:words(text)===words(transcription)});
}
assert.equal(hashes.size,2);
const abort = new AbortController();
const it=kokoroTtsStream(ep,{text:text.repeat(4),voice:'ff_amelie'},abort.signal);
validate((await it.next()).value);
abort.abort();
await it.return();
const after=await kokoroTts(ep,{text:'On reprend ?',voice:'fm_theo'});
validate(after);
process.stdout.write(JSON.stringify({
  transport:'loopback', synthetic:true, node:process.version, browser:false, hardware:false,
  adapters:Object.fromEntries(files), input:text, profiles:voices.length, observations,
  closedConsumerAndReusedWorker:true, exactWords:observations.every(s=>s.exactWords)
},null,2)+'\n');
