// Attach the result of an already authorized host job to a specific call.
// No execution, generated prompts, write access, or second speech renderer.
export function agentResults({account, botId, onResult, onUnavailable = () => {}, onNativeVisual,
  maxAgeMs = 45000, quietMs = 350}) {
  if (typeof account !== 'string' || !account || typeof botId !== 'string' || !botId ||
      typeof onResult !== 'function' || typeof onUnavailable !== 'function' ||
      (onNativeVisual !== undefined && typeof onNativeVisual !== 'function') ||
      !Number.isFinite(maxAgeMs) || maxAgeMs < 100 || maxAgeMs > 300000 ||
      !Number.isFinite(quietMs) || quietMs < 0 || quietMs > 3000) throw TypeError('Invalid call scope');
  const tasks = new Map(), seen = new Set();
  let callId, active = false, receiving = false, busy = false, timer, last = 0;
  let closed = false, native = false, started = false, finalSeen = false, latestId, renderedId;
  function invalidate() {
    clearTimeout(timer);
    for (const entry of tasks.values()) clearTimeout(entry.expiry);
    tasks.clear();
    started = finalSeen = false;
    latestId = renderedId = null;
    busy = native;
  }
  function reset() {
    native = active = receiving = false;
    callId = null;
    invalidate();
    seen.clear();
    last = 0;
  }
  function forget(item) {
    if (tasks.get(item.id) !== item) return false;
    clearTimeout(item.expiry);
    tasks.delete(item.id);
    return true;
  }
  function flush() {
    clearTimeout(timer);
    if (!active || !receiving || busy || tasks.size === 0) return;
    const wait = quietMs - (performance.now() - last);
    if (wait > 0) {
      timer = setTimeout(flush, Math.ceil(wait));
      return;
    }
    for (const item of tasks.values()) {
      if (!item.ready || !forget(item)) continue;
      const notice = {id:item.id, account, botId, callId};
      if (performance.now() >= item.until) continue;
      // Local playback cannot certify completion of the native agent's turn.
      // Never use this weaker evidence to trigger the general delivery path.
      if (native) onNativeVisual({...notice, text:item.text || null, evidence:'localQueueEmpty'});
      else if (!item.text) onUnavailable(notice);
      else onResult({...notice, text:item.text});
      // One notification per quiet interval. The host can pause or dispose synchronously.
      last=performance.now();
      if (tasks.size) timer=setTimeout(flush,quietMs);
      return;
    }
  }
  function observe(e) {
    if (closed) return;
    if (e.type === 'ready') {
      reset();
      callId=e.callId;
      native=e.native===true;
      busy=native;
      active=e.mode==='call' && typeof callId==='string' && !!callId &&
        (e.botId===undefined || e.botId===botId) && (e.account===undefined || e.account===account) &&
        (!native || !!onNativeVisual);
      return;
    }
    if (!active) return;
    if (['error','suspended','status'].includes(e.type)) {reset();return;}
    if (['interrupted','barge_in','muted'].includes(e.type)) {
      // A stale task must not be announced over a correction. The host job itself
      // is independent: only Ollobu decides whether it needs cancellation.
      invalidate();
      receiving=receiving && e.type==='barge_in' && e.ack==null;
      last=performance.now();
      return;
    }
    if (native) {
      if (e.type==='notice') {invalidate();return;}
      if (e.type==='vad' && e.speaking) {
        // A new utterance may supersede a pending visual even without barge_in.
        if (started) invalidate();
        started=true;
      }
      if (e.type==='final') {
        if (finalSeen) invalidate();
        started=finalSeen=true;
        latestId=renderedId=null;
      }
      if (e.type==='outputPending') {
        busy=true;
        latestId=finalSeen && Number.isSafeInteger(e.id) ? e.id : null;
        renderedId=null;
      }
      if (e.type==='rendered' && e.id===latestId) renderedId=e.id;
      if (e.type==='played' && e.queueEmpty===true && latestId!==null &&
          e.id===latestId && e.id===renderedId) {
        busy=false;
        latestId=renderedId=null;
      }
    }
    if (e.type==='listening') receiving=true;
    if (['vad','reply','rendered','signal','final'].includes(e.type)) busy=true;
    // A silent buffer between two clauses is not an end-of-turn acknowledgement.
    if (!native && e.type==='drained' && e.renderConfirmed===true) busy=false;
    if (e.type==='level' && (e.source!=='input' || e.level<.015)) return;
    if (!['listening','vad','reply','rendered','signal','final','drained','level','played','outputPending'].includes(e.type)) return;
    last=performance.now();
    flush();
  }
  function attach(scope, result) {
    if (!active || !receiving || !scope || scope.callId!==callId || scope.account!==account || scope.botId!==botId ||
        typeof scope.id!=='string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(scope.id) ||
        seen.has(scope.id) || tasks.size>=4 || seen.size>=256) return false;
    const item={id:scope.id, ready:false, until:performance.now()+maxAgeMs};
    seen.add(item.id);tasks.set(item.id,item);
    item.expiry=setTimeout(()=>forget(item),maxAgeMs);
    function done(text) {
      if (tasks.get(item.id)!==item) return;
      item.ready=true;
      item.text=typeof text==='string' && text.length<=500 ? text.trim() : '';
      flush();
    }
    Promise.resolve(result).then(done,()=>done(''));
    return true;
  }
  return {observe, attach, cancel(id){const item=tasks.get(id);return !!item && forget(item);},
    close(){closed=true;reset();}};
}
