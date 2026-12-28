// Fixed fields only. Neither SDK events nor user-entered strings are retained.
// This records the Web Audio graph. Human listening is a separate observation.
export const deviceChecks = Object.freeze([
  'physicalDevice','permissions','speaker','headphones','naturalness','pronunciation',
  'mouthSync','echo','doubleTalk','reconnect','background','stop','dictation'
]);
const serverTimings = ['pauseMs','sttMs','firstReplyMs','firstAudioMs','renderAckMs'];
const outputModes = ['call','preview'];
function platform() {
  const agent=globalThis.navigator?.userAgent || '';
  if (/Android/i.test(agent)) return 'android';
  if (/iPhone|iPad|iPod/i.test(agent) ||
      (/Macintosh/i.test(agent) && navigator.maxTouchPoints>1)) return 'ios';
  if (/Windows/i.test(agent)) return 'windows';
  if (/Macintosh|Mac OS/i.test(agent)) return 'macos';
  return /Linux/i.test(agent) ? 'linux' : 'unknown';
}
function fresh() {
  return {
    schema:'voix-ollobu-device/2', hardwareVerified:false, platform:platform(),
    capabilities:{secure:globalThis.isSecureContext===true,
      worklet:typeof globalThis.AudioWorkletNode==='function',
      microphone:typeof globalThis.navigator?.mediaDevices?.getUserMedia==='function',
      outputSelection:typeof globalThis.AudioContext?.prototype?.setSinkId==='function'},
    sessions:{call:0,preview:0,dictation:0,other:0},
    capture:{frames:0,receipts:0,speechStarts:0,ends:0,drafts:0,echoCorrections:0},
    playback:{rendered:0,signals:0,played:0,drainedWithAck:0},
    state:{reconnecting:0,closed:0,muted:0,suspended:0,manualCuts:0,confirmedCuts:0,speechCuts:0,bargeIn:0,errors:0,denied:0},
    recovery:{background:0,foreground:0,track:0,context:0,devices:0,sink:0,input:0,output:0,
      resumedCalls:0,resumedAfterBackground:0,resumedAfterNetwork:0},
    animation:{acoustic:0,phoneme:0,energy:0,none:0,open:0},
    timings:{call:{},preview:{},dictation:{}},
    review:Object.fromEntries(deviceChecks.map(key=>[key,'unverified']))
  };
}
export function createDeviceCheck() {
  let data, mode, turn, seen, rendering, pendingManual, pendingVoice;
  let callConfirmed, reconnecting, hidden, awaitingForegroundReceipt, network;
  function clearPlayback() {
    rendering=false;
    pendingManual=pendingVoice=null;
  }
  function clearRecovery() { callConfirmed=reconnecting=hidden=awaitingForegroundReceipt=network=false; }
  function reset() { data=fresh(); mode=turn=null; seen=new Set(); clearPlayback(); clearRecovery(); }
  reset();
  function timing(key,value) {
    if (!mode || !Number.isFinite(value) || value<0 || value>300000) return;
    const ms=Math.round(value);
    const stats=data.timings[mode][key]??={count:0,sumMs:0,minMs:ms,maxMs:ms};
    ++stats.count;
    stats.sumMs+=ms;
    stats.minMs=Math.min(ms,stats.minMs);
    stats.maxMs=Math.max(ms,stats.maxMs);
  }
  function handle(e) {
    if (!e) return;
    const {state,capture,playback,recovery}=data;
    switch(e.type) {
      case 'ready':
        clearPlayback();
        turn=null;
        seen.clear();
        mode=[...outputModes,'dictation'].includes(e.mode)?e.mode:null;
        ++data.sessions[mode??'other'];
        break;
      case 'status':
        clearPlayback();
        mode=null;
        if (e.state==='reconnecting') {
          ++state.reconnecting;
          if (!reconnecting) network=e.reason==='network';
          reconnecting=callConfirmed;
        }
        else clearRecovery();
        if (e.state==='closed') ++state.closed;
        break;
      case 'level':
        if (e.source==='input') {
          ++capture.frames;
          if (Number.isFinite(e.echoDelayMs)) ++capture.echoCorrections;
        }
        break;
      case 'listening':
        ++capture.receipts;
        if (mode==='call') {
          if (reconnecting) {
            ++recovery.resumedCalls;
            if (awaitingForegroundReceipt) ++recovery.resumedAfterBackground;
            if (network) ++recovery.resumedAfterNetwork;
          }
          callConfirmed=true;
          reconnecting=awaitingForegroundReceipt=false;
        }
        break;
      case 'vad':
        if (e.speaking) {
          ++capture.speechStarts;
          if (pendingVoice!==null && e.turn===pendingVoice) ++state.speechCuts;
        } else ++capture.ends;
        pendingVoice=null;
        break;
      case 'draft': ++capture.drafts; break;
      case 'rendered': rendering=true; ++playback.rendered; timing('webRenderMs',e.latencyMs); break;
      case 'signal': ++playback.signals; timing('webSignalMs',e.latencyMs); break;
      case 'played': rendering=false; ++playback.played; break;
      case 'drained': clearPlayback(); if (e.renderConfirmed===true) ++playback.drainedWithAck; break;
      case 'metrics':
        if (!Number.isSafeInteger(e.turn) || e.turn<0 || e.turn<turn) return;
        if (e.turn!==turn) { turn=e.turn; seen.clear(); }
        for (const key of serverTimings) {
          if (!Number.isFinite(e[key]) || seen.has(key)) continue;
          timing(key,e[key]); seen.add(key);
        }
        break;
      case 'interrupted':
        if (e.reason==='interrupt') {
          ++state.manualCuts;
          if (rendering && Number.isSafeInteger(e.ack)) pendingManual={id:e.ack,at:e.atMs};
        }
        rendering=false;
        pendingVoice=null;
        break;
      case 'barge_in':
        ++state.bargeIn;
        if (pendingManual && pendingManual.id===e.ack) {
          ++state.confirmedCuts;
          timing('manualAckMs',e.atMs-pendingManual.at);
          pendingManual=null;
        }
        if (rendering && mode==='call' && e.ack==null && Number.isSafeInteger(e.turn)) pendingVoice=e.turn;
        rendering=false;
        break;
      case 'muted': if (e.on) ++state.muted; break;
      case 'suspended':
        ++state.suspended;
        if (['background','track','context'].includes(e.source)) ++recovery[e.source];
        if (e.source==='background') hidden=true;
        break;
      case 'restored':
        if (hidden && e.source==='background') {
          ++recovery.foreground;
          hidden=false;
          awaitingForegroundReceipt=callConfirmed;
        }
        break;
      case 'route':
        if (['devices','sink','input','output'].includes(e.source)) ++recovery[e.source];
        break;
      case 'error': ++state.errors; if (e.code==='permission') ++state.denied; break;
    }
  }
  function frame(f) {
    if (!['acoustic','phoneme','energy','none'].includes(f?.evidence)) return;
    ++data.animation[f.evidence];
    if (Number.isFinite(f.mouthOpen) && f.mouthOpen>0) ++data.animation.open;
  }
  function review(key,status) {
    if (!deviceChecks.includes(key) || !['pass','fail','unverified'].includes(status))
      throw RangeError('Observation de recette invalide.');
    data.review[key]=status;
  }
  function report() { return JSON.parse(JSON.stringify(data)); }
  function download() {
    const blob=new Blob([JSON.stringify(report(),null,2)],{type:'application/json'});
    const url=URL.createObjectURL(blob);
    const anchor=document.createElement('a');
    anchor.download='voix-ollobu-'+data.platform+'.json';
    anchor.href=url;
    document.body.append(anchor);
    try { anchor.click(); }
    finally { anchor.remove(); setTimeout(()=>URL.revokeObjectURL(url),5000); }
  }
  return {handle,frame,review,reset,report,download};
}
