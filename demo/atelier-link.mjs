// Treat links as untrusted display preferences. No credentials, account,
// destination, consent or automatic start can be supplied by another page.
export function readAtelierLink(hash) {
  if (typeof hash !== 'string' || hash.length > 200 || !hash.startsWith('#atelier=')) return null;
  const fields = new URLSearchParams(hash.slice(1));
  for (const key of fields.keys()) {
    if (!['atelier', 'voice', 'speed'].includes(key) || fields.getAll(key).length !== 1) return null;
  }
  const mode = fields.get('atelier');
  if (!['call', 'preview', 'dictation'].includes(mode)) return null;
  const voice = fields.get('voice');
  if (voice !== null && !/^[a-zA-Z0-9_-]{1,80}$/.test(voice)) return null;
  const raw = fields.get('speed');
  if (raw !== null && !/^[01](?:\.\d{1,2})?$/.test(raw)) return null;
  const speed = Number(raw ?? '1');
  if (speed < 0.7 || speed > 1.4 || !Number.isInteger(speed * 20)) return null;
  return {mode, voice, speed};
}

// The loaded catalog and the mode-specific language options are authoritative.
// Never replace an unavailable requested voice with the first active voice.
export function applyAtelierLink(link, {catalog, $, setMode, choices, configure, note}) {
  setMode(link.mode);
  if (link.voice !== null) {
    const voice = catalog.find(v => v.id === link.voice && v.available);
    const allowed = voice && [...$('lang').options].some(o => o.value === voice.lang && !o.disabled);
    if (!allowed) {
      if (link.mode !== 'dictation') $('voice').selectedIndex = -1;
      configure();
      note(link.mode === 'dictation'
        ? 'La voix de l’atelier est indisponible. Vérifie la langue de dictée avant de commencer.'
        : 'La voix de l’atelier est indisponible dans ce mode. Choisis une autre voix dans les réglages audio.');
      return;
    }
    $('lang').value = voice.lang;
    choices();
    $('voice').value = voice.id;
    choices(); // Keep A and B distinct whenever the language has two voices.
  }
  $('speed').value = String(link.speed);
  configure();
}
