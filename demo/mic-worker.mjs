// Inputs are scalar block RMS levels only. Keep counters, never a sequence.
export function analyzer() {
  let total=0, active=0, high=0, peak=0, squares=0;
  return {
    add(level) {
      if (!Number.isFinite(level) || level < 0 || level > 1 || total >= 2000) return;
      total++;
      if (level < .015) return;
      active++;
      squares += level * level;
      peak = Math.max(peak, level);
      if (level >= .7) high++;
    },
    summary() {
      if (active < 5) return 'Trop peu de parole pour comparer les niveaux. Essaie une phrase plus longue.';
      const db = rms => Math.round(20 * Math.log10(rms));
      const mean = db(Math.sqrt(squares / active));
      const advice = high > 1 ? 'Niveau élevé. Essaie de reculer le micro.' :
        mean < -30 ? 'Signal faible. Essaie de rapprocher le micro.' :
        'Le niveau moyen de parole est dans la plage de test.';
      return 'Parole à ' + mean + ' dBFS en moyenne. Trame la plus forte à ' + db(peak) +
        ' dBFS sur ' + active + ' trames actives. ' + advice;
    }
  };
}

if (typeof WorkerGlobalScope !== 'undefined' && self instanceof WorkerGlobalScope) {
  const meter = analyzer();
  self.onmessage = ({data}) => {
    if (data === 'finish') {
      self.postMessage(meter.summary());
      self.close();
    } else meter.add(data);
  };
}
