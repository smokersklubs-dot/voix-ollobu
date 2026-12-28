// Local reviewer aid. A complete checklist is not proof of acoustic quality.
import { readFileSync, statSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { createDeviceCheck, deviceChecks } from '../sdk/device-check.mjs';

const targets = ['ios','android','windows','macos'];
const timings = ['pauseMs','sttMs','firstReplyMs','firstAudioMs','renderAckMs','webRenderMs','webSignalMs','manualAckMs'];
const integer = n=>Number.isSafeInteger(n) && n>=0;
const record = x=>x!==null && typeof x==='object' && !Array.isArray(x);
const keys = (x,expected)=>record(x) && Object.keys(x).length===expected.length &&
  expected.every(k=>Object.hasOwn(x,k));
const expect = valid=>{if (!valid) throw TypeError('Rapport de réception invalide.');};

export function validate(data) {
  const schema=createDeviceCheck().report();
  const legacy=['voix-ollobu-device/1','voix-ollobu-device/2'].includes(data?.schema);
  if (legacy) {
    schema.schema=data.schema;
    delete schema.animation.distinctVisemes;
    delete schema.animation.restAfterPlayback;
    if (data.schema==='voix-ollobu-device/1') delete schema.recovery;
  }
  expect(keys(data,Object.keys(schema)) && data.schema===schema.schema && data.hardwareVerified===false);
  expect([...targets,'linux','unknown'].includes(data.platform));
  for (const [section,fields] of Object.entries(schema)) {
    if (!record(fields)) continue;
    const values=data[section];
    expect(keys(values,Object.keys(fields)));
    for (const [k,v] of Object.entries(values)) {
      if (section==='review') expect(['unverified','pass','fail'].includes(v));
      else if (section==='capabilities') expect(typeof v==='boolean');
      else if (section==='timings') {
        expect(record(v));
        for (const [metric,stats] of Object.entries(v)) {
          expect((timings.includes(metric) || (!legacy && k==='call' && metric==='onsetMs')) && keys(stats,['count','sumMs','minMs','maxMs']));
          const {count,sumMs,minMs,maxMs}=stats;
          expect(Object.values(stats).every(integer) && count>0 && maxMs<=300000 &&
            minMs<=maxMs && sumMs>=minMs*count && sumMs<=maxMs*count);
        }
      } else expect(integer(v));
    }
  }
  expect(data.playback.played<=data.playback.rendered &&
    data.capture.echoCorrections<=data.capture.frames && data.state.denied<=data.state.errors && data.state.confirmedCuts<=data.state.manualCuts &&
    data.state.confirmedCuts+data.state.speechCuts<=data.state.bargeIn);
  if (!legacy) {
    const {animation,playback,capture,timings}=data;
    const count=timings.call.onsetMs?.count??0;
    expect(animation.distinctVisemes<=Math.min(8,animation.acoustic+animation.phoneme) &&
      animation.restAfterPlayback<=Math.min(playback.drainedWithAck,animation.open,animation.none) &&
      count<=Math.min(capture.speechStarts,capture.ends,capture.frames,playback.rendered,playback.drainedWithAck));
  }
  if (data.recovery) {
    const r=data.recovery;
    expect(r.foreground<=r.background && r.resumedAfterBackground<=r.foreground &&
      r.resumedAfterBackground<=r.resumedCalls && r.resumedAfterNetwork<=r.resumedCalls &&
      r.resumedCalls<=data.state.reconnecting &&
      (r.resumedCalls===0 || r.resumedCalls<Math.min(data.sessions.call,data.capture.receipts)) &&
      r.context+r.background+r.track<=data.state.suspended);
  }
}

function supports(key,data) {
  const {sessions,capture,playback,state,animation,timings}=data;
  const live=sessions.call>0 && capture.frames>0 && capture.receipts>0;
  const output=playback.signals>0 && playback.played>0 && playback.drainedWithAck>0;
  switch (key) {
    case 'physicalDevice': return true;
    case 'permissions': return live || state.denied>0;
    case 'dictation': return sessions.dictation>0 && capture.receipts>0 && capture.drafts>0;
    case 'stop': return state.confirmedCuts>0 && playback.rendered>0;
    case 'doubleTalk': return live && state.speechCuts>0 && playback.rendered>0;
    case 'reconnect': return live && (data.recovery ? data.recovery.resumedAfterNetwork>0 :
      state.reconnecting>0 && sessions.call>=2 && capture.receipts>=2);
    case 'background': return live && (!['ios','android'].includes(data.platform) ||
      data.recovery?.resumedAfterBackground>0);
    case 'echo': return live && output;
    case 'mouthSync': return output && animation.open>0;
    default: return output && !!(timings.call.webSignalMs || timings.preview.webSignalMs);
  }
}

export function deviceMatrix(reports) {
  for (const data of reports) validate(data);
  const rows=targets.map(platform=>{
    const candidates=reports.filter(d=>d.platform===platform && d.review.physicalDevice==='pass');
    const unresolved=[], failed=[];
    for (const key of deviceChecks) {
      if (candidates.some(d=>d.review[key]==='fail')) failed.push(key);
      else if (!candidates.some(d=>d.review[key]==='pass' && supports(key,d))) unresolved.push(key);
    }
    const received = candidates.length;
    return {platform,received,failed,unresolved,
      status:failed.length?'needs-review':unresolved.length?'incomplete':'observations-collected'};
  });
  return {hardwareVerified:false, excluded:reports.length-rows.reduce((n,r)=>n+r.received,0),rows};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) {
  try {
    const mobile=process.argv[2]==='--require-mobile';
    const strict=mobile || process.argv[2]==='--require-all';
    const reports=process.argv.slice(strict?3:2).map(file=>{
      const attrs=statSync(file);
      expect(attrs.isFile() && attrs.size<=65536);
      return JSON.parse(readFileSync(file,'utf8'));
    });
    const result=deviceMatrix(reports);
    console.log(JSON.stringify(result,null,2));
    if (strict && result.rows.some(row=>(!mobile || ['ios','android'].includes(row.platform)) &&
      row.status!=='observations-collected')) process.exitCode=2;
  } catch {
    console.error('Rapport invalide ou inaccessible. Aucun contenu n’a été importé.');
    process.exitCode=1;
  }
}
