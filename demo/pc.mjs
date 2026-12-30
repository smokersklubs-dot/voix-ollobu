import {callDistribution} from '../sdk/device-check.mjs';

export function dialogueLabel(e) {
  if (e.pcRoute === 'answer') return 'Dialogue sur le PC · Ollama' + (e.pcModel ? ' · ' + e.pcModel : '');
  const models = {'qwen3:0.6b':'Qwen3 0,6B','qwen3:1.7b':'Qwen3 1,7B','qwen3:4b-instruct':'Qwen3 4B Instruct'};
  if (!Object.hasOwn(models,e.llmProfile) || !['cpu','cuda'].includes(e.llmBackend)) return '';
  const fallback = {
    cuda_unavailable:'CUDA indisponible', cuda_load:'échec de chargement CUDA',
    cuda_unverified:'chargement CUDA non confirmé'
  };
  if (e.llmFallback && (e.llmBackend !== 'cpu' || !Object.hasOwn(fallback,e.llmFallback))) return '';
  const device = e.llmBackend === 'cuda' ? 'GPU CUDA' : 'CPU';
  return models[e.llmProfile] + ' · Serveur ' + device + (e.llmFallback ? ' · Repli, ' + fallback[e.llmFallback] : '');
}

// The page holds the invitation in memory only. Consent is consumed by one call.
export function mountPC($, canAccess) {
  let samples, turn, target;
  function resetResults() {
    samples = {pcFast:callDistribution(),pcCPU:callDistribution()};
    for (const id of Object.keys(samples)) $(id).textContent = '';
    turn = target = null;
  }
  let withAudio = false;
  const sound = $('pcSound');
  const stages = new Map();
  function clearStages() {
    stages.clear();
    $('pcStages').textContent = '';
  }
  let enabled = false, eligible = false, locked = false;
  let id, revision = 0, inflight = false, timer;
  const panel = $('pcPanel'), use = $('pcUse'), status = $('pcStatus');
  function clearCode() {
    clearTimeout(timer);
    $('pcCode').textContent = '';
    $('pcInvite').hidden = true;
  }
  function draw() {
    panel.hidden = !enabled || !eligible;
    const disabled = locked || inflight || panel.hidden || !canAccess();
    use.disabled = disabled || !id;
    $('pcOpt').hidden = !id;
    $('pcSoundOpt').hidden = !id || !withAudio;
    sound.disabled = disabled || !withAudio || !use.checked || !id;
    if (!use.checked || !withAudio) sound.checked = false;
    $('pcRefresh').disabled = $('pcPair').disabled = $('pcForget').disabled = disabled;
    $('pcPair').hidden = !!id;
    $('pcForget').hidden = !id && $('pcInvite').hidden;
    $('pcForget').textContent = id ? 'Révoquer ce PC' : 'Annuler le code';
  }
  function reset() {
    revision++;
    resetResults();
    clearCode();
    id = null;
    use.checked = false;
    inflight = false;
    status.textContent = 'VPS par défaut. Actualise pour vérifier ton PC.';
    $('pcRoute').textContent = '';
    $('pcCapabilities').textContent = '';
    clearStages();
    draw();
  }
  use.onchange = draw;
  async function request(method, suffix='') {
    if (locked || inflight || panel.hidden || !canAccess()) return;
    const current = ++revision;
    inflight = true;
    use.checked = false;
    status.textContent = 'Vérification…';
    draw();
    try {
      const response = await fetch('/v1/pc' + suffix, {
        method, cache:'no-store', credentials:'omit', redirect:'error',
        signal:AbortSignal.timeout(6000),
        headers:{Authorization:'Bearer ' + $('key').value.trim()}
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (current !== revision) return;
      if (suffix === '/pair') {
        clearCode();
        $('pcCode').textContent = data.code;
        $('pcInvite').hidden = false;
        timer = setTimeout(() => {
          clearCode();
          status.textContent = 'Code masqué. Actualise pour vérifier le lien.';
          draw();
        }, data.expiresIn * 1000);
        status.textContent = 'Dans Ollobu sur Windows, choisis Associer puis colle ce code.';
      } else {
        if (id !== data.pcId) resetResults();
        id = data.paired ? data.pcId : null;
        if (id || method === 'DELETE') clearCode();
        const media = data.services || [];
        const caps = [
          data.ready && data.model,
          media.includes('stt') && 'Whisper FR/EN',
          media.includes('tts') && 'Kokoro · Siwis et Heart'
        ].filter(Boolean);
        $('pcCapabilities').textContent = caps.join(' · ');
        status.textContent = id ? data.name + ' · ' + (data.ready || media.length ?
          (data.busy ? 'occupé' : 'prêt pour le calcul') : 'indisponible, relais sur le VPS') :
          'Aucun PC associé. Calcul sur le VPS.';
      }
    } catch {
      if (current !== revision) return;
      id = null;
      status.textContent = 'Opération non confirmée. Vérifie la clé puis actualise.';
    } finally {
      if (current === revision) { inflight = false; draw(); }
    }
  }
  $('pcRefresh').onclick = () => request('GET');
  $('pcPair').onclick = () => request('POST','/pair');
  $('pcForget').onclick = () => request('DELETE');
  const routes = {
    answer:'Réponse du PC', offline:'VPS · PC hors ligne',
    busy:'VPS · PC occupé ou en pause', unavailable:'VPS · PC indisponible',
    cpu_first:'VPS · texte disponible en premier', timeout:'VPS · délai du PC dépassé'
  };
  return {
    reset,
    enable(flag, audio=false) { enabled = flag && globalThis.isSecureContext; withAudio = audio; reset(); },
    controls(call, busy) {
      eligible = call;
      locked = busy;
      if (!call) use.checked = false;
      draw();
    },
    ticket() {
      turn = target = null;
      const ok = enabled && eligible && use.checked && id && !inflight;
      const audio = withAudio && sound.checked;
      sound.checked = use.checked = false;
      clearStages();
      clearCode();
      $('pcRoute').textContent = '';
      return ok ? {pcId:id, ...(audio ? {pcAudio:true} : {})} : {};
    },
    observe(e, onsetMs) {
      if (!enabled || !id) return;
      if (e.type === 'vad' && e.speaking === true) {
        turn = e.turn;
        clearStages();
        target = null;
        $('pcRoute').textContent = '';
      }
      if (e.turn !== turn || turn == null) return;
      if (e.type === 'metrics') {
        for (const [label, value] of [['Écoute',e.pcSTT],['Dialogue',e.pcRoute],['Voix',e.pcTTS]]) {
          if (Object.hasOwn(routes,value)) stages.set(label, value === 'answer' ? 'PC' : 'VPS');
        }
        $('pcStages').textContent = [...stages].map(([label,where]) => label + ' sur ' + where).join(' · ');
      }
      if (e.type === 'metrics' && Object.hasOwn(routes,e.pcRoute)) {
        $('pcRoute').textContent = routes[e.pcRoute] + (e.pcModel ? ' · ' + e.pcModel : '');
        target = e.pcRoute === 'answer' ? 'pcFast' : 'pcCPU';
      }
      if (['barge_in','interrupted','error'].includes(e.type)) turn = null;
      if (e.type !== 'drained') return;
      turn = null;
      if (!target || !e.renderConfirmed || !Number.isFinite(onsetMs) || onsetMs < 0) return;
      const stats = samples[target];
      stats.start();
      stats.record(Math.round(onsetMs));
      const {below800,count,medianMs,p90Ms,lastMs} = stats.summary(false);
      const label = target === 'pcFast' ? 'Dialogue PC' : 'Dialogue VPS';
      $(target).textContent = label + ' · ' + below800 + '/' + count + ' sous 800 ms au rendu' +
        (count === 1 ? ' · ' + lastMs + ' ms' : ' · médiane ' + medianMs + ' ms · P90 ' + p90Ms + ' ms');
    },
  };
}
