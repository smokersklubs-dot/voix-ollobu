// Local, read-only projection of Ollobu timings. Never return free-form fields,
// including transcript, user, browser and file names. No hardware certification.
export const MAX_REPORT_BYTES = 1024 * 1024;
const MAX_TURNS = 4096;
const record = x => !!x && typeof x === 'object' && !Array.isArray(x);
const ms = x => Number.isSafeInteger(x) && x >= 0 && x <= 300000;
function check(valid) {
  if (!valid) throw new TypeError('Rapport Ollobu inconnu ou mesures incohérentes.');
}

function summarize(kind, samples) {
  const values = samples.map(s => s.onsetMs).sort((a,b) => a-b);
  const count = values.length;
  // Same nearest-rank P90 and minimum sample size as the phone summary.
  return {
    kind, samples, count,
    fast: count ? values.filter(t => t < 800).length : null,
    medianMs: count < 2 ? null : (values[(count-1)>>1] + values[count>>1])/2,
    p90Ms: count < 2 ? null : values[Math.ceil(.9*count)-1],
    meanMs: count ? values.reduce((a,b) => a+b, 0)/count : null,
    minMs: values[0] ?? null, maxMs: values.at(-1) ?? null
  };
}

function device(file) {
  // The SDK export contains aggregate call timings, never an ordered history.
  // Never synthesize turns, percentiles or a success rate from an average.
  check(record(file) && file.schema === 'voix-ollobu-device/3' &&
    file.hardwareVerified === false && record(file.timings?.call) &&
    record(file.timings.preview) && record(file.timings.dictation) &&
    Number.isSafeInteger(file.sessions?.call) && file.sessions.call >= 0 &&
    record(file.capture) && record(file.playback) &&
    !Object.hasOwn(file.timings.preview, 'onsetMs') &&
    !Object.hasOwn(file.timings.dictation, 'onsetMs'));
  const result = summarize('device', []);
  const stats = file.timings.call.onsetMs;
  if (stats === undefined) return result;
  check(record(stats));
  const {count, sumMs, minMs, maxMs} = stats;
  check(Number.isSafeInteger(count) && count > 0 && count <= 1000000 &&
    ms(minMs) && ms(maxMs) && minMs <= maxMs &&
    Number.isSafeInteger(sumMs) &&
    minMs*(count-1)+maxMs <= sumMs && sumMs <= maxMs*(count-1)+minMs &&
    file.sessions.call > 0 &&
    [file.capture?.speechStarts, file.capture?.ends, file.capture?.frames,
      file.playback?.rendered, file.playback?.drainedWithAck].every(n => Number.isSafeInteger(n) && n >= count));
  const fast = maxMs < 800 ? count : minMs >= 800 ? 0 : count === 2 ? 1 : null;
  return {...result, count, minMs, maxMs, meanMs: sumMs/count, fast};
}

function routes(file) {
  // Each route is a histogram of confirmed renders. Preserve its label,
  // never infer the chronological order or the actual output device.
  check(file.hardwareVerified === false && file.open === false);
  const samples = [];
  for (const mode of ['speaker','bluetooth']) {
    const route = file[mode];
    check(Array.isArray(route?.bins) && route.bins.length <= MAX_TURNS);
    const summary = device(route.observations);
    let count = 0, sumMs = 0, previous = -1;
    for (const row of route.bins) {
      check(Array.isArray(row) && row.length === 4 && row.every(ms));
      const [delay, n, yes, no] = row;
      check(delay > previous && n > 0 && yes + no <= n && samples.length+n <= MAX_TURNS);
      previous = delay;
      sumMs += n*delay;
      count += n;
      for (let i=0; i<n; i++) {
        samples.push({mode, onsetMs: delay, sttMs:null, firstReplyMs:null, drainedMs:null});
      }
    }
    check(count === summary.count && (!count || (
      route.bins[0][0] === summary.minMs && previous === summary.maxMs &&
      sumMs === route.observations.timings.call.onsetMs.sumMs)));
  }
  return summarize('routes', samples);
}

function bench(file) {
  // V16 loopback harness timestamps are measured from the last active input
  // frame. Server metrics use a different clock and are deliberately excluded.
  check(file.physical === false && record(file.backend) &&
    typeof file.sha256 === 'string' && /^[a-f0-9]{64}$/.test(file.sha256) &&
    Array.isArray(file.turns) && file.turns.length <= MAX_TURNS);
  const samples = [];
  for (const turn of file.turns) {
    check(record(turn) && ['text-only','audio','offline','restored'].includes(turn.mode) &&
      typeof turn.renderConfirmed === 'boolean');
    if (!turn.renderConfirmed || turn.failed === true) continue;
    const {mode, onsetMs, sttMs, replyMs:firstReplyMs, drainedMs} = turn;
    check([onsetMs, sttMs, firstReplyMs, drainedMs].every(ms) &&
      sttMs <= firstReplyMs && firstReplyMs <= onsetMs && onsetMs <= drainedMs);
    samples.push({mode, onsetMs, sttMs, firstReplyMs, drainedMs});
  }
  return summarize('bench', samples);
}

export function readReport(raw) {
  check(typeof raw === 'string');
  if (raw.length > MAX_REPORT_BYTES || new TextEncoder().encode(raw).length > MAX_REPORT_BYTES) {
    throw new RangeError('Fichier trop volumineux. Limite de 1 Mio.');
  }
  let file;
  try { file = JSON.parse(raw); }
  catch { throw new TypeError('Le fichier doit contenir un rapport JSON valide.'); }
  check(record(file));
  if (file.schema === 'voix-ollobu-device/3') return device(file);
  if (file.schema === 'voix-ollobu-routes/1') return routes(file);
  check(file.schema === undefined);
  return bench(file);
}
