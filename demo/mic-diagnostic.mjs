import { agentResults } from '../sdk/agent-results.mjs';

// The studio's only local background task. Use the same delivery fence as
// an authorized host job, without granting the studio permission to run one.
export function micDiagnostic({account,botId,notify,quietMs=350,
  spawn=()=>new Worker(new URL('./mic-worker.mjs',import.meta.url), {type:'module'})}) {
  let enabled = false, job, serial=0, callId;
  const gate = agentResults({account,botId,quietMs,maxAgeMs:100000,
    onResult: e => {
      if (job?.id !== e.id) return;
      cleanup();
      notify('result',e.text);
    },
    onUnavailable: e => {
      if (job?.id !== e.id) return;
      cleanup();
      notify('failed','Diagnostic indisponible sur cet appareil.');
    }
  });
  function cleanup() {
    if (!job) return;
    const old = job;
    job = undefined;
    gate.cancel(old.id);
    clearTimeout(old.timeout);
    old.worker?.terminate();
    old.resolve('');
  }
  function begin() {
    if (job || !enabled || !callId) return;
    const task = {id:'levels-'+(++serial)};
    const result = new Promise(resolve => { task.resolve=resolve; });
    if (!gate.attach({account,botId,callId,id:task.id},result)) {
      notify('failed','Diagnostic indisponible pour ce tour.');
      return;
    }
    job=task;
    task.timeout = setTimeout(()=>{
      if (job !== task) return;
      cleanup();
      notify('cancelled','Diagnostic expiré.');
    },95000);
    try {
      task.worker=spawn();
      task.worker.onmessage=({data})=>{
        if (job !== task) return;
        task.resolve(data);
        task.worker.terminate();
        notify('waiting','Mesure prête. Affichage à la prochaine pause.');
      };
      task.worker.onerror=()=>{
        if (job === task) task.resolve('');
      };
      notify('running','Mesure du niveau de parole en cours…');
    } catch { task.resolve(''); }
  }
  function observe(e) {
    if (e.type==='ready') {
      cleanup();
      callId=e.mode==='call' ? e.callId : undefined;
    }
    gate.observe(e);
    if (!enabled) return;
    if (['error','suspended','status','interrupted','barge_in','muted'].includes(e.type) ||
        (e.type==='notice' && e.key!=='call.fallback')) {
      if (job) {
        cleanup();
        notify('cancelled','Mesure annulée. Reprends la parole pour un nouvel essai.');
      }
      return;
    }
    if (e.type==='vad' && e.speaking) begin();
    if (!job?.worker || job.sealed) return;
    if (e.type==='level' && e.source==='input' && Number.isFinite(e.level))
      job.worker.postMessage(e.level);
    if (e.type==='vad' && !e.speaking) {
      job.sealed=true;
      job.worker.postMessage('finish');
    }
  }
  return {
    observe,
    enable(on) { enabled=!!on; if (!enabled) cleanup(); },
    close() { cleanup(); gate.close(); enabled=false;callId=undefined; }
  };
}
