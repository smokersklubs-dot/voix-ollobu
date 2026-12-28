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
    const endMs=Math.min(c.endMs,Math.round(durationMs));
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
  for (const p of phones) {
    if (!Number.isFinite(p?.startMs) || p.startMs < 0 || p.startMs < last || p.startMs >= durationMs ||
        typeof p.phoneme !== 'string' || !p.phoneme || p.phoneme.length > 32) return [];
    last = p.startMs;
  }
  return phones;
}

// Adapt to the bot-scoped channels already owned by Ollobu. Never change the rig.
export function companionOutput({ level, viseme, listening, speaking, hearing }) {
  let timeout;
  const reset = () => {
    clearTimeout(timeout);
    level?.(0);
    viseme?.(null);
    speaking?.(false);
  };
  return e => {
    switch (e.type) {
      case 'level':
        if (e.source === 'output') {
          clearTimeout(timeout);
          level?.(e.level);
          viseme?.(e.viseme);
          speaking?.(e.level > .018);
          timeout = setTimeout(reset, 220);
        }
        break;
      case 'listening': listening?.(true); break;
      case 'vad': hearing?.(e.speaking); break;
      case 'status':
      case 'muted':
      case 'suspended':
        listening?.(false);
        hearing?.(false);
        reset();
        break;
      case 'interrupted':
      case 'barge_in':
      case 'silence': reset(); break;
    }
  };
}
