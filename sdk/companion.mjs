// Wire format of server/src/clientshared/companionVisemes.ts.
// Only accept a track for the duration actually decoded by the host.
const shapes = new Set(['rest','closed','teeth','mid','wide','round','pucker','bite','tongue']);

export function cuesFor(track, durationMs) {
  if (!Number.isFinite(durationMs) || durationMs <= 0 || durationMs > 30000 ||
      track?.version !== 1 || !Number.isFinite(track.durationMs) ||
      Math.abs(durationMs - track.durationMs) > 25 ||
      !Array.isArray(track.cues) || !track.cues.length || track.cues.length > 512) return null;
  let previous = 0;
  const verified = [];
  for (const c of track.cues) {
    if (!Number.isInteger(c?.startMs) || !Number.isInteger(c?.endMs) ||
        c.startMs < previous || c.startMs >= durationMs || c.startMs >= c.endMs ||
        c.endMs > durationMs + 25 || !shapes.has(c.shape)) return null;
    // Integer cues must end inside the decoded sound, even after resampling.
    const endMs=Math.min(c.endMs,Math.floor(durationMs));
    if (endMs<=c.startMs) return null;
    verified.push({startMs:c.startMs,endMs,shape:c.shape});
    previous = c.endMs;
  }
  return verified;
}

export function shapeAt(cues, positionMs) {
  if (!cues || !Number.isFinite(positionMs)) return null;
  return cues.find(c => positionMs >= c.startMs && positionMs < c.endMs)?.shape ?? 'rest';
}

export function phonesFor(phones, durationMs) {
  if (!Array.isArray(phones) || phones.length > 512 || !Number.isFinite(durationMs)) return [];
  let last = -1;
  const predicted=phones[0]?.predicted===true, verified=[];
  for (const p of phones) {
    if (!Number.isFinite(p?.startMs) || p.startMs < 0 || p.startMs < last || p.startMs >= durationMs ||
        typeof p.phoneme !== 'string' || !p.phoneme || p.phoneme.length > 32 ||
        (p.predicted===true)!==predicted || (p.predicted!=null && p.predicted!==true)) return [];
    if (predicted) {
      // The decoder may round to the nearest audio frame on resampling.
      if (!Number.isFinite(p.endMs) || p.endMs<=p.startMs || p.endMs>durationMs+.25) return [];
      last=Math.min(p.endMs,durationMs);
      verified.push({startMs:p.startMs,endMs:last,phoneme:p.phoneme,predicted:true});
    } else {
      last=p.startMs;
      verified.push({startMs:p.startMs,phoneme:p.phoneme});
    }
  }
  return verified;
}

// Adapt to the bot-scoped channels already owned by Ollobu. Never change the rig.
export function companionOutput({ level, viseme, listening, speaking, hearing }) {
  let timeout, held=null, fragment=null, lastTurn=-1, blocked=-1, awaitingRender=false;
  const matches=e=>!fragment || (e.id===fragment.id && e.turn===fragment.turn);
  const reset = () => {
    clearTimeout(timeout);
    level?.(0);
    viseme?.(null);
    speaking?.(false);
  };
  return e => {
    switch (e.type) {
      case 'rendered':
        if (fragment && fragment.turn===e.turn && Number.isSafeInteger(e.id) &&
            Number.isSafeInteger(fragment.id) && e.id<=fragment.id) break;
        if (Number.isSafeInteger(e.turn)) {
          if (e.turn<=blocked || e.turn<lastTurn) break;
          lastTurn=e.turn;
        }
        fragment={id:e.id,turn:e.turn};
        awaitingRender=false;
        break;
      case 'played':
        if (!matches(e)) break;
        if (fragment) awaitingRender=true;
        if (e.queueEmpty===true) reset();
        break;
      case 'playbackPaused':
        held={id:e.id,turn:e.turn};
        reset();
        break;
      case 'playbackResumed':
        if (held?.id===e.id && held?.turn===e.turn) held=null;
        break;
      case 'level':
        if (e.source === 'output' && !held && !awaitingRender && matches(e)) {
          if (Number.isSafeInteger(e.turn)) {
            if (e.turn<=blocked || e.turn<lastTurn) break;
            lastTurn=e.turn;
          }
          clearTimeout(timeout);
          if (!Number.isFinite(e.level) || e.level<0 || e.level>1 ||
              (e.renderAgeMs!=null && (!Number.isFinite(e.renderAgeMs) || e.renderAgeMs<0 || e.renderAgeMs>=220))) {
            reset();
            break;
          }
          level?.(e.level);
          viseme?.(e.level>.018 && shapes.has(e.viseme) ? e.viseme : null);
          speaking?.(e.level > .018);
          timeout = setTimeout(reset, 220-(e.renderAgeMs||0));
        }
        break;
      case 'listening': listening?.(true); break;
      case 'vad': hearing?.(e.speaking); break;
      case 'status':
      case 'suspended':
      case 'error':
        lastTurn=blocked=-1;
        fragment=null;
        awaitingRender=true;
        held=null;
        listening?.(false);
        hearing?.(false);
        reset();
        break;
      case 'muted':
        held=null;
        listening?.(false);
        hearing?.(false);
        reset();
        break;
      case 'interrupted':
      case 'barge_in':
        blocked=lastTurn;
        awaitingRender=true;
        held=null;
        reset();
        break;
      case 'drained':
      case 'silence':
        if (Number.isSafeInteger(e.turn) && e.turn<lastTurn) break;
        // Wait for the next clause when the host provides rendered events.
        // Energy-only hosts have no fragment identity and retain their fallback.
        if (fragment) awaitingRender=true;
        held=null;
        reset();
        break;
    }
  };
}
