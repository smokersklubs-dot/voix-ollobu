// Local, offline consistency checks for /telephone exports.
// Even an entirely consistent report cannot authenticate hardware or acoustic output.
import { readFileSync, statSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual } from 'node:util';
import { validate } from '../tests/device-matrix.mjs';
import { configuration, devices, protocol, reviews, routes } from '../demo/phone-routes.mjs';

const expect=condition=>{if (!condition) throw new TypeError('Rapport mobile invalide.');};
const exact=(x,keys)=>x && typeof x==='object' && !Array.isArray(x) &&
  Object.keys(x).length===keys.length && keys.every(k=>Object.hasOwn(x,k));
const number=n=>Number.isSafeInteger(n) && n>=0 && n<=300000;
const targets={iphone:'ios',samsung:'android'};

function score(sample) {
  expect(exact(sample,['config','provider','changed','routeChanged','fallback','heard','bins','observations']));
  const {config,provider,changed,routeChanged,fallback,heard,bins,observations:d}=sample;
  expect(['unseen','local','other'].includes(provider) && reviews.includes(heard));
  expect([changed,routeChanged,fallback].every(x=>typeof x==='boolean'));
  if (config!==null) {
    expect(exact(config,['lang','voice','style','regularSpeed','profile']));
    expect(isDeepStrictEqual(config,configuration({...config,speed:config.regularSpeed?1:0})));
  }
  validate(d);
  expect(d.schema==='voix-ollobu-device/3' && Object.values(d.review).every(x=>x==='unverified'));
  expect(!d.sessions.preview && !d.sessions.dictation && !d.sessions.other);
  expect(Array.isArray(bins) && bins.length<=2048);
  let minMs=null,maxMs=null,count=0,sumMs=0,under800=0,useful=0,poor=0,usefulUnder800=0;
  for (const row of bins) {
    expect(Array.isArray(row) && row.length===4 && row.every(number));
    const [ms,n,yes,no]=row;
    expect((maxMs===null || ms>maxMs) && n>0 && yes+no<=n);
    minMs??=ms;
    maxMs=ms;
    count+=n;
    sumMs+=ms*n;
    useful+=yes;
    poor+=no;
    if (ms<800) {under800+=n;usefulUnder800+=yes}
  }
  expect(count<=2048);
  expect(isDeepStrictEqual(d.timings.call.onsetMs,count?{count,sumMs,minMs,maxMs}:undefined));
  expect(!count || (config && d.sessions.call>0 && d.playback.played>=count));
  expect(heard==='unverified' || count>0);
  expect(routeChanged===Boolean(d.recovery.output+d.recovery.sink));
  const pending=count-useful-poor, excluded=d.capture.speechStarts-count;
  const rank=i=>{
    for (const [ms,n] of bins) {if (i<=n)return ms; i-=n}
  };
  const reasons=[];
  if (!d.capabilities.secure || !d.capabilities.worklet || !d.capabilities.microphone) reasons.push('missing-browser-capabilities');
  if (!config || config.lang!=='fr' || !['ff_amelie','fm_theo'].includes(config.voice) ||
    !config.regularSpeed || config.style==='other' || config.profile==='other' || provider!=='local') reasons.push('outside-reference-profile');
  if (changed || routeChanged || fallback) reasons.push('mixed-configuration');
  if (d.state.errors) reasons.push('sdk-errors');
  if (!d.capture.receipts || !d.playback.signals || !d.playback.drainedWithAck || !d.state.closed) reasons.push('incomplete-media');
  if (heard!=='pass') reasons.push(heard==='fail'?'output-failed':'output-not-reviewed');
  if (count<10) reasons.push('need-10-turns');
  if (excluded) reasons.push('unmeasured-turns');
  if (pending) reasons.push('missing-reviews');
  if (poor) reasons.push('unhelpful-answer');
  if (count && under800!==count) reasons.push('threshold-missed');
  return {
    count,excluded,pending,under800,useful,poor,usefulUnder800,
    medianMs:count<2?null:(rank(Math.ceil(count/2))+rank(Math.floor(count/2)+1))/2,
    p90Ms:count<2?null:rank(Math.ceil(.9*count)),maxMs,reasons
  };
}

export function reviewPair(files) {
  expect(Array.isArray(files) && files.length<=2);
  const seen=new Set(), blockers=new Set(), rows=[];
  let reference=null;
  for (const file of files) {
    expect(exact(file,['schema','hardwareVerified','device','automated','open',...routes]));
    expect(file.schema===protocol && file.hardwareVerified===false && devices.includes(file.device));
    expect(typeof file.automated==='boolean' && typeof file.open==='boolean');
    if (file.open) blockers.add('call-still-open');
    if (file.automated || file.device==='simulator') blockers.add('simulation');
    if (seen.has(file.device)) blockers.add('duplicate-device-family');
    seen.add(file.device);
    for (const route of routes) {
      const row=score(file[route]);
      if (file[route].observations.platform!==targets[file.device]) blockers.add('incompatible-platform');
      if (row.reasons.length) blockers.add('incomplete-or-failed-route');
      if (reference && !isDeepStrictEqual(reference,file[route].config)) blockers.add('inconsistent-profiles');
      reference??=file[route].config;
      rows.push({declaredDevice:file.device,route,...row});
    }
  }
  for (const family of Object.keys(targets)) if (!seen.has(family)) blockers.add('missing-'+family);
  return {hardwareVerified:false, acousticDelayMeasured:false,
    status:blockers.size?'needs-review':'ready-for-manual-review',
    blockers:[...blockers],rows};
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href===import.meta.url) {
  try {
    const paths=process.argv.slice(2);
    expect(paths.length<=2);
    const files=paths.map(path=>{
      const attrs=statSync(path);
      expect(attrs.isFile() && attrs.size<=131072);
      return JSON.parse(readFileSync(path,'utf8'));
    });
    const result=reviewPair(files);
    console.log(JSON.stringify(result,null,2));
    if (result.blockers.length) process.exitCode=2;
  } catch {
    console.error('Fichiers de comparaison mobiles invalides ou inaccessibles.');
    process.exitCode=1;
  }
}
