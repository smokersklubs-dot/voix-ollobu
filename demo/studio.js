import { readAtelierLink, applyAtelierLink } from './atelier-link.mjs';
import { dialogueLabel, mountPC } from './pc.mjs';
import { phoneSession } from './telephone.mjs';
import { VoiceClient } from '/sdk/voice.mjs';
import { createCompanionDriver, companionProfiles } from '/sdk/companion-driver.mjs';
import { createDeviceCheck, deviceChecks } from '/sdk/device-check.mjs';
import { mountTrace } from './call-trace.mjs';
import { mountWorkspace } from './workspace.mjs';
import { mountLearning } from './learning.mjs';
import { orb } from './orb.mjs';
import { micDiagnostic } from './mic-diagnostic.mjs';

const $ = id => document.getElementById(id);
const trace = mountTrace($('callTrace'));
const modes = document.querySelectorAll('button[data-mode]');
const samples = {
  fr: 'Bonjour, je suis Ollobu. Quelle belle journée pour essayer une nouvelle voix !',
  en: 'Hello, I am Ollobu. What a wonderful day to try a new voice!',
  zh: '你好，我是 Ollobu。今天天气真好，我们一起试试新的声音吧！'
};
const personalities = {
  neutral: ['Des réponses directes.', 'Un débit régulier.'],
  calm: ['Un ton posé, une idée à la fois.', 'Un rythme plus lent.'],
  warm: ['Un ton bienveillant et attentif.', 'Une diction un peu plus douce.'],
  lively: ['Des réponses courtes et enthousiastes.', 'Un rythme plus soutenu.']
};
const styleName = value => Array.from($('style').options).find(o => o.value === value)?.label;
const errors = {
  'call.languageUnavailable': 'Cette langue est disponible uniquement en dictée ou en préécoute sur ce serveur.',
  'call.hostFailed': 'L’application n’a pas pu vérifier la réponse. Réessaie dans un instant.',
  'call.sttFailed': 'Transcription impossible. Vérifie le moteur de reconnaissance.',
  'call.ttsFailed': 'La synthèse a échoué. Vérifie le moteur ou choisis une autre voix.',
  'call.llmFailed': 'Le moteur de conversation n’a pas répondu.',
  'call.directLong': 'Entrée trop longue. Pose une question de moins de dix secondes.',
  'call.directFailed': 'Le modèle vocal direct est indisponible. Aucun autre moteur ne reçoit cet audio.',
  'call.noSpeech': 'Aucune parole reconnue. Réessaie près du micro.',
  'call.timeout': 'Le délai de réponse est dépassé.',
  'call.rateLimited': 'Limite de requêtes atteinte. Attends avant de réessayer.',
  'call.invalid': 'Cette combinaison de paramètres est indisponible.',
  'call.fallback': 'Le service a utilisé le moteur de secours.'
};
let catalog = [], stt, llm, mode = 'call', client = null, column = 1;
let listening = false, muted = false, ready = false, started, pending = false;
let accountRevision = 0;
const testedEngines = new Map();
const supportsOutput = typeof globalThis.AudioContext?.prototype?.setSinkId === 'function';
const settings = () => ({
  lang: $('lang').value, speed: Number($('speed').value), style: $('style').value,
  voice: $('voice').value, profile:$('profile').value
});
const phonePage = location.pathname === '/telephone';
let atelierEnabled = false, catalogReady = false;
const atelierPreset = phonePage ? null : readAtelierLink(location.hash);
if (!phonePage && location.hash.startsWith('#atelier=')) {
  history.replaceState(history.state, '', location.pathname + location.search);
}
if (new URLSearchParams(location.search).get('noMic') === '1') $('atelierLink').href = '/atelier?noMic=1';
function restoreAtelier() {
  if (!catalogReady || !atelierPreset || client || pending) return;
  applyAtelierLink(atelierPreset, {catalog, $, setMode, choices, configure, note});
}
const check = createDeviceCheck({summarizeCalls:phonePage});
const phoneReport = phonePage
  ? (await import('./phone-report.mjs')).mountPhoneReport($,check)
  : null;
const routeReview = phonePage
  ? (await import('./phone-routes.mjs')).mountRouteReview($)
  : null;
const reviewNames = {
  physicalDevice:'Appareil physique', permissions:'Permission du micro', speaker:'Haut-parleur',
  headphones:'Écouteurs', naturalness:'Naturel de la voix', pronunciation:'Prononciation',
  mouthSync:'Synchronisation de la bouche', echo:'Réduction de l’écho', doubleTalk:'Parole simultanée',
  reconnect:'Reconnexion', background:'Retour au premier plan', stop:'Interruption', dictation:'Dictée'
};
for (const key of deviceChecks) {
  const item=document.createElement('label');
  item.textContent=reviewNames[key];
  const choice=document.createElement('select');
  choice.name=key;
  for (const [status,name] of [['unverified','Non vérifié'],['pass','Satisfaisant'],['fail','À corriger']])
    choice.add(new Option(name,status));
  choice.onchange=()=>check.review(key,choice.value);
  item.append(choice);
  $('checks').append(item);
}
const portrait = orb($('portrait'),$('evidence'));
for (const item of companionProfiles) $('profile').add(new Option(item.label,item.id));
const visualProfile = () => settings().profile !== 'auto' ? settings().profile :
  ({neutral:'focused',warm:'gentle',calm:'calm',lively:'bright'})[settings().style] || 'focused';
let companion, diagnostic;
function displayProfile() {
  const profile = visualProfile();
  if (companion) {
    if (companion.current().profile !== profile) companion.setProfile(profile);
  } else portrait({profile,state:'idle'});
}
function measured(status,text) {
  $('diagResult').dataset.status = status;
  $('diagResult').textContent = text;
  $('diagResult').hidden = !text;
}
function resetCheck() {
  check.reset();
  phoneReport?.reset();
  routeReview?.reset();
  $('review').open = false;
  $('review').hidden = true;
  for (const field of $('checks').querySelectorAll('select')) field.value='unverified';
  $('export').disabled = true;
  $('exportStatus').textContent = 'Rapport JSON local sans audio ni texte de conversation.';
}
const phone = phonePage
  ? phoneSession($, () => {
    close();
    clearTranscript();
    $('consent').checked = false;
    note();
    controls();
  }, controls)
  : null;
const canAccess = () => phone ? phone.active() : Boolean($('key').value.trim()) && $('botId').checkValidity();
const learning = mountLearning($, canAccess);
const desk = mountWorkspace($, canAccess);
const pc = mountPC($, canAccess);
function note(message = '') {
  $('notice').textContent = message;
  $('notice').hidden = !message;
}
function state(title, signal = 'Sans signal', live = false) {
  if ($('state').textContent !== title) $('state').textContent = title;
  if ($('signal').textContent !== signal) $('signal').textContent = signal;
  $('monitor').dataset.live = String(live);
}
function idle() {
  state(mode === 'preview' ? 'Écoute comparative' : 'Micro fermé');
}
function limits() {
  const hints = [];
  if (mode !== 'preview' && stt === 'off') hints.push('Reconnaissance désactivée. Active Whisper ou essaie l’écoute A/B sans micro.');
  if (mode === 'call' && llm === 'rules') hints.push('Réponses locales prédéfinies, sans modèle de dialogue.');
  $('limit').hidden = !hints.length;
  $('limit').textContent = hints.join(' ');
}
let acknowledgedStyle = '';
function persona() {
  const {style} = settings();
  const [dialogue, voice] = personalities[style] || personalities.neutral;
  const conversation = mode === 'call' && llm !== 'rules';
  const confirmed = ready && style === acknowledgedStyle;
  $('persona').dataset.ack = String(confirmed);
  $('styleLabel').textContent = conversation ? 'Style de conversation' : 'Style de voix';
  $('styleDetail').textContent = conversation ? dialogue + ' ' + voice : voice;
  $('styleScope').textContent = mode === 'preview' ?
    'Le texte reste identique pour les deux voix.' :
    client ? confirmed ? 'Style confirmé pour les prochains tours.' : 'En attente de confirmation du style…' :
      'Tu peux changer de style pendant l’appel. Le réglage est associé à ce compagnon.';
}
function controls() {
  const active = Boolean(client), preview = mode === 'preview';
  document.querySelector('main').dataset.active = String(active);
  $('atelierLink').hidden = !atelierEnabled || active || pending;
  const direct = mode === 'call' && $('lang').value === 'en' && $('direct').dataset.available === 'yes';
  $('directBox').hidden = !direct;
  if (!direct) $('direct').checked = false;
  $('direct').disabled = active || pending;
  pc.controls(mode === 'call' && !$('direct').checked, active || pending);
  $('callTrace').hidden = mode !== 'call' || $('direct').checked;
  persona();
  if ($('direct').checked) {
    $('styleScope').textContent = 'Voix et diction fixes pour cet appel direct.';
    $('synth').textContent = 'LFM Audio';
    $('model').textContent = 'LFM Audio';
    $('recognizer').textContent = 'Sans STT';
  } else {
    $('model').textContent = llm === 'rules' ? 'Réponses fixes' : llm === 'local' ? 'Modèle local' : llm || '—';
    $('recognizer').textContent = stt || '—';
  }
  const canStart = canAccess() && $('consent').checked && !pending &&
    (mode === 'dictation' || !!$('voice').value) && (preview || $('direct').checked || (stt && stt !== 'off'));
  const start = $('start');
  start.disabled = !active && (!canStart || (preview && !$('phrase').value.trim()));
  start.classList.toggle('stop', active);
  start.textContent = active ? (preview ? 'Arrêter' : 'Raccrocher') :
    ({call:'Démarrer l’appel', dictation:'Dicter', preview:'Écouter A'})[mode];
  $('auditionB').hidden = !preview || active;
  $('frenchPair').hidden = !preview || !['ff_amelie','fm_theo'].every(id =>
    catalog.some(v => v.lang === 'fr' && v.provider === 'kitten' && v.id === id && v.available));
  $('frenchPair').disabled = active || pending;
  $('auditionB').disabled = start.disabled || !$('voiceB').value || $('voiceB').value === $('voice').value;
  $('interrupt').hidden = !active || preview || !ready;
  $('mute').hidden = !active || preview || !ready;
  $('mute').textContent = muted ? 'Réactiver le micro' : 'Couper le micro';
  $('mute').setAttribute('aria-pressed',String(muted));
  for (const id of ['botId','key']) $(id).disabled = active || pending;
  for (const id of ['input','lang','style','profile','speed','voice','voiceB','phrase']) {
    $(id).disabled = pending || (active && (preview || !ready));
  }
  if ($('direct').checked) for (const id of ['lang','style','profile','voice','speed']) $(id).disabled = true;
  $('output').disabled = !supportsOutput || (active && !ready);
  if ($('catalog').open) searchVoices();
  $('forget').disabled = $('load').disabled = active || pending || !canAccess();
  $('openLearning').disabled = pending || !canAccess();
  $('delete').disabled = pending;
  for (const button of modes) button.disabled = active || pending;
  $('hint').textContent = active ? (preview ? 'Lecture seule, micro fermé.' :
    'Interrompre annule le tour en cours. Raccrocher ferme le micro.') :
    !canAccess() ? (phone ? 'Accès temporaire requis pour tester le micro.' : 'Renseigne ta clé d’accès et le nom du compagnon.') :
    !$('consent').checked ? 'Autorise le traitement audio pour commencer.' :
    !preview && !$('direct').checked && stt === 'off' ? 'Reconnaissance vocale désactivée.' :
    mode !== 'dictation' && !$('voice').value ? 'Aucune voix disponible dans cette langue.' :
    ({preview:'Écoute une même phrase avec deux voix, sans micro.',dictation:'Enregistre un brouillon modifiable sans envoyer de message.',call:'Parle pendant une réponse pour l’interrompre.'})[mode];
}
function setMode(next) {
  if (client) return;
  mode = next;
  trace.reset();
  const dictation = mode === 'dictation', preview = mode === 'preview';
  for (const button of modes) button.setAttribute('aria-pressed', String(button.dataset.mode === mode));
  $('audition').hidden = !preview;
  $('diagnostic').hidden = !!phone || mode !== 'call';
  $('persona').hidden = $('outChannel').hidden = dictation;
  $('micChannel').hidden = preview;
  $('signalNote').hidden = mode !== 'call';
  $('transcript').hidden = preview;
  $('inputs').hidden = preview;
  $('outputs').hidden = $('ttsControls').hidden = dictation;
  $('history').hidden = dictation;
  $('empty').hidden = dictation || !!$('history').childElementCount;
  $('draft').hidden = $('draftNote').hidden = !dictation;
  $('logTitle').textContent = dictation ? 'Brouillon privé' : 'Échanges';
  $('voiceLabel').textContent = preview ? 'Voix A' : 'Voix';
  $('aHead').textContent = preview ? 'A' : 'Délai';
  $('bHead').hidden = !preview;
  $('origin').textContent = preview ? 'Depuis la demande de préécoute.' :
    'Délais cumulés depuis la fin de parole détectée. Côté client, le repère est la réception de cette détection.';
  for (const row of document.querySelectorAll('tr[data-field]')) {
    row.cells[2].hidden = !preview;
    row.hidden = preview ? ['sttMs','firstTokenMs','firstReplyMs','replyToAudioMs','inputToSignalMs','onsetMs'].includes(row.dataset.field) :
      dictation && row.dataset.field !== 'sttMs';
  }
  for (const option of $('lang').options) {
    option.disabled = (mode === 'call' && option.dataset.calls === 'no') ||
      !dictation && option.value !== 'auto' &&
      !catalog.some(v => v.lang === option.value && v.available);
  }
  if ($('lang').selectedOptions[0]?.disabled) resetSettings();
  else choices();
  $('clock').textContent = '00:00';
  resetMetrics();
  idle();
  refresh();
}
function engineCaption() {
  $('testEngines').textContent = [...testedEngines].sort().map(([n,name]) => (n === 1 ? 'A' : 'B') + ' · ' + name).join('   /   ');
}
function showRoute(e = {}) {
  const route = $('dialogueRoute');
  route.textContent = dialogueLabel(e);
  route.hidden = !route.textContent;
}
function resetMetrics(which) {
  if (!which) showRoute();
  if (which) testedEngines.delete(which); else testedEngines.clear();
  engineCaption();
  for (const row of document.querySelectorAll('tr[data-field]')) {
    for (const i of which ? [which] : [1,2]) row.cells[i].textContent = '—';
  }
}
function metrics(event) {
  for (const row of document.querySelectorAll('tr[data-field]')) {
    const value = event[row.dataset.field];
    if (Number.isFinite(value) && value >= 0) row.cells[column].textContent = Math.round(value) + ' ms';
  }
}
const selected = (id = 'voice') => catalog.find(v => v.id === $(id).value);
function selectable(v) {
  return v.available && [...$('lang').options].some(o => o.value===v.lang && !o.disabled);
}
function choices() {
  for (const id of ['voice','voiceB']) {
    const before = $(id).value;
    const available = catalog.filter(v => selectable(v) && (settings().lang === 'auto' || v.lang === settings().lang));
    $(id).replaceChildren(...available.map(v => new Option(
      v.name + ' · ' + v.lang.toUpperCase() + ' · ' + v.provider, v.id)));
    if (available.some(v => v.id === before)) $(id).value = before;
  }
  if ($('voiceB').value === $('voice').value && $('voiceB').length > 1) {
    // When A and B collide, prefer a distinct French timbre from the same
    // provider. Keep a custom B as long as it is still available.
    const a = selected();
    const others = Array.from($('voiceB').options).filter(o => o.value !== a.id);
    const contrast = a.lang === 'fr' && catalog.find(v => v.lang === 'fr' &&
      v.provider === a.provider && v.pack === a.pack && v.gender !== a.gender && v.available);
    $('voiceB').value = contrast ? contrast.id : others[0].value;
  }
}
const normalize = text => String(text).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
function searchVoices() {
  const terms = normalize($('query').value).split(/\s+/);
  const hits = catalog.filter(v => {
    const language = {fr:'français',en:'anglais',zh:'chinois mandarin'}[v.lang] || Array.from($('lang').options).find(o => o.value === v.lang)?.text;
    const haystack = normalize([v.id,v.name,v.locale,v.lang,v.provider,language,
      v.gender === 'female' ? 'féminine' : 'masculine'].join(' '));
    return terms.every(q=>haystack.includes(q));
  });
  const available = hits.filter(v=>v.available).length;
  $('matches').textContent = hits.length ? available + ' activées sur ' + hits.length + ' références' :
    'Aucune voix ne correspond à ta recherche.';
  const group = document.createDocumentFragment();
  for (const v of hits) {
    const row = document.createElement('li'), info = document.createElement('span'), name = document.createElement('b');
    info.className='note';
    name.textContent=v.name;
    info.append(name,document.createTextNode([v.locale || v.lang.toUpperCase(),v.provider,
      v.kind==='mix' ? 'Mix' : '', !v.available ? 'Désactivée' : ''].filter(Boolean).join(' · ')));
    row.append(info);
    if (selectable(v)) for (const id of mode==='preview' ? ['voice','voiceB'] : ['voice']) {
      const b = document.createElement('button');
      b.textContent = mode==='preview' ? (id==='voice'?'A':'B') : 'Choisir';
      b.setAttribute('aria-label',b.textContent + ' · ' + v.name);
      b.setAttribute('aria-pressed',String($(id).value===v.id));
      b.disabled=$(id).disabled || (id==='voiceB' && settings().lang!=='auto' && settings().lang!==v.lang);
      b.addEventListener('click',()=>{
        if (settings().lang!=='auto' && settings().lang!==v.lang) $('lang').value=v.lang;
        choices();
        $(id).value=v.id;
        if (id==='voice') choices();
        $('catalog').open=false;
        configure();
        $(id).focus();
      });
      row.append(b);
    }
    group.append(row);
  }
  $('results').replaceChildren(group);
}
function refresh() {
  displayProfile();
  for (const [id,label] of [['voice','license'],['voiceB','licenseB']]) {
    const v = selected(id);
    $(label).textContent = v ? [({female:'Féminine',male:'Masculine'})[v.gender],v.license].filter(Boolean).join(' · ') :
      'Aucune voix disponible.';
    if (v?.experimental) $(label).textContent += ' · Voix en essai';
    if (id === 'voiceB' && v && v.id === $('voice').value)
      $(label).textContent += ' · Choisis une autre voix ou une langue avec deux voix disponibles.';
  }
  $('synth').textContent = mode === 'dictation' ? '—' : selected()?.provider || '—';
  if (!$('phrase').value || Object.values(samples).includes($('phrase').value))
    $('phrase').value = samples[selected()?.lang] || samples.en;
  $('speedLabel').textContent = settings().speed.toFixed(2).replace('.',',') + ' ×';
  limits();
  controls();
}
function configure() {
  if (!client || mode === 'preview') resetMetrics();
  refresh();
  if (ready && client && mode !== 'preview') {
    try { client.configure(settings()); } catch (e) { note(e.message); }
  }
}

async function devices() {
  if (!supportsOutput) $('deviceNote').textContent = 'Sélectionne la sortie audio dans les réglages de ton appareil.';
  if (!navigator.mediaDevices?.enumerateDevices) {
    $('deviceNote').textContent = 'Accès au micro indisponible. Utilise HTTPS ou localhost avec un navigateur compatible.';
    return;
  }
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    for (const id of ['input','output']) {
      if (id === 'output' && !supportsOutput) continue;
      const before = $(id).value;
      const found = devices.filter(d => d.kind === 'audio' + id && d.deviceId && d.deviceId !== 'default');
      $(id).replaceChildren($(id).options[0], ...found.map((d,i) => new Option(d.label || 'Appareil ' + (i + 1), d.deviceId)));
      if (found.some(d => d.deviceId === before)) $(id).value = before;
    }
  } catch { $('deviceNote').textContent = 'Liste des appareils inaccessible. Vérifie les permissions audio.'; }
}

// Keep both real signals when the speakers overlap. Each bar is the strongest
// measured block RMS in a display interval. No activity is inferred from text.
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const channels = ['mic','out'].map(id => ({
  canvas: $(id + 'Wave'), indicator: $(id + 'Level'),
  color: id === 'mic' ? '#b1ffca' : '#8bd9fd',
  peaks: new Float32Array(68), next: 0
}));
let lastDraw = 0, lastUtterance = null, inSpeech = false;
let cutTimer;
function draw(channel) {
  const { canvas, peaks, indicator, color } = channel;
  const ctx = canvas.getContext('2d');
  const scale = Math.min(devicePixelRatio,2);
  const width = Math.round(canvas.clientWidth * scale), height = Math.round(canvas.clientHeight * scale);
  if (!width || !height) return;
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const last = peaks[peaks.length - 1];
  indicator.textContent = last > 0 ? Math.round(20 * Math.log10(last)) + ' dBFS' : '—';
  const step = width / peaks.length;
  ctx.clearRect(0,0,width,height);
  ctx.lineWidth = Math.max(1,step * .47);
  ctx.lineCap = 'round';
  for (let i=0; i<peaks.length; i++) {
    const h = Math.min(.44, Math.sqrt(peaks[i]) * .53) * height;
    ctx.strokeStyle = peaks[i] ? color : '#577c74';
    ctx.beginPath();
    ctx.moveTo((i+.5)*step,height/2-h);
    ctx.lineTo((i+.5)*step,height/2+h+.1);
    ctx.stroke();
  }
}
function resetGraph() {
  inSpeech = false;
  lastUtterance = null;
  channels.forEach(ch => {
    ch.peaks.fill(0);
    ch.next = 0;
    ch.indicator.textContent = '—';
    draw(ch);
  });
  clearTimeout(cutTimer);
  $('cut').hidden = true;
}
channels.forEach(ch => new ResizeObserver(() => draw(ch)).observe(ch.canvas));
setInterval(() => {
  if (!client || document.hidden) return;
  const now = performance.now();
  if (reduced.matches && now-lastDraw < 250) return;
  lastDraw = now;
  channels.forEach(ch => {
    ch.peaks.copyWithin(0,1);
    ch.peaks[ch.peaks.length - 1] = ch.next;
    ch.next = 0;
    draw(ch);
  });
  const elapsed = Math.floor((now - started)/1000);
  $('clock').textContent = [Math.floor(elapsed/60), elapsed%60].map(n => String(n).padStart(2,'0')).join(':');
}, 50);

let currentReply;
function showCut(confirmed) {
  if (muted) return;
  // Stop the live output indicator on the cut. History stays visible.
  const out = channels[1];
  out.next = out.peaks[out.peaks.length-1] = 0;
  draw(out);
  $('cut').textContent = confirmed ? 'Interruption confirmée' : 'Interruption demandée';
  $('cut').hidden = false;
  if (confirmed && currentReply?.isConnected) {
    const flag = document.createElement('span');
    flag.className = 'cut-label';
    flag.textContent = 'Tour interrompu · lecture incomplète';
    currentReply.dataset.cut = 'true';
    currentReply.querySelector('strong').append(flag);
    currentReply = null;
  }
  clearTimeout(cutTimer);
  cutTimer = setTimeout(() => { $('cut').hidden = true; }, 2500);
}
function append(text, reply, style, turn, lang) {
  // The text stream can be ahead of playback. Mark the whole interrupted
  // response, including earlier fragments, without guessing the last word heard.
  const log = $('history');
  if (reply && Number.isSafeInteger(turn) && currentReply?.isConnected &&
      currentReply === log.lastElementChild && currentReply.dataset.turn === String(turn)) {
    const words = currentReply.querySelector('.words');
    words.append((lang === 'zh' ? '' : ' ') + text);
    log.scrollTop = log.scrollHeight;
    return;
  }
  const line = document.createElement('p'), role = document.createElement('strong');
  role.textContent = reply ? 'Ollobu' : 'Toi';
  if (reply) {
    line.className = 'reply';
    currentReply = line;
    if (Number.isSafeInteger(turn)) line.dataset.turn = String(turn);
    if (styleName(style)) {
      const badge = document.createElement('span');
      badge.className = 'response-style';
      badge.textContent = styleName(style);
      role.append(badge);
    }
  }
  const words = document.createElement('span');
  words.className = 'words';
  words.textContent = text;
  line.append(role,words);
  log.append(line);
  while (log.childElementCount > 40) log.firstChild.remove();
  log.scrollTop = log.scrollHeight;
  $('empty').hidden = true;
}
function close() {
  showRoute();
  const old = client;
  routeReview?.end();
  if (old) trace.handle({type:'close'});
  client = null;
  diagnostic?.close();
  diagnostic = null;
  companion?.dispose();
  companion = null;
  if (mode==='call' && $('analyze').checked && $('diagResult').dataset.status !== 'result')
    measured('idle','Diagnostic arrêté avec l’appel.');
  if (old && old.phase !== 'closed') {
    old.close();
    check.handle({type:'status',state:'closed'});
    phoneReport?.update('status');
  }
  listening = muted = ready = false;
  currentReply = null;
  acknowledgedStyle = '';
  resetGraph();
  $('partial').textContent = '';
  idle();
  controls();
}
function waiting() {
  state(muted ? 'Micro coupé' : listening ? 'À l’écoute' : 'Vérification du micro…',
    listening && !muted ? 'Micro confirmé' : 'Sans signal', listening && !muted);
}
let firstRender = false, currentEngine = '';
function event(e) {
  const preview = mode === 'preview';
  if (!phone && !preview && !$('direct').checked &&
      ['ready', 'draft', 'final', 'drained', 'barge_in'].includes(e.type)) learning.observe(e);
  const inputToSignalMs = e.type === 'signal' && lastUtterance !== null ? e.atMs-lastUtterance : null;
  if (mode === 'call' && !$('direct').checked && e.type !== 'level' && e.type !== 'phoneme') {
    trace.handle(e.type === 'signal' ? {...e, inputToSignalMs} : e);
  }
  const onsetMs = check.handle(e);
  pc.observe(e, onsetMs);
  phoneReport?.update(e.type);
  routeReview?.handle(e);
  if (Number.isFinite(onsetMs)) metrics({onsetMs});
  companion?.handle(e);
  if (e.type==='ready') {
    diagnostic?.close();
    diagnostic = null;
    if (mode==='call' && e.account) {
      diagnostic = micDiagnostic({account:e.account,botId:$('botId').value,notify:measured});
      diagnostic.enable($('analyze').checked);
    }
    if ($('analyze').checked && mode==='call') {
      if (diagnostic) measured('armed','Mesure activée pour le prochain tour.');
      else measured('failed','Diagnostic indisponible pour cette session.');
    }
  }
  diagnostic?.observe(e);
  switch (e.type) {
    case 'status':
      if (e.state === 'closed') close();
      if (e.state === 'reconnecting') {
        listening = ready = false;
        acknowledgedStyle = '';
        currentReply = null;
        resetGraph();
        $('partial').textContent = '';
        state('Reconnexion…');
        controls();
      }
      break;
    case 'configured':
      acknowledgedStyle = e.style || '';
      persona();
      break;
    case 'ready':
      showRoute();
      ready = true;
      $('export').disabled = false;
      $('review').hidden = false;
      // hello carries this style, validated before ready on the v1 bench.
      acknowledgedStyle = e.style || settings().style;
      $('synth').textContent = mode === 'dictation' ? '—' : e.tts || selected()?.provider || '—';
      state(preview ? 'Préparation…' : muted ? 'Micro coupé' : 'Vérification du micro…');
      if (!preview) devices();
      controls();
      break;
    case 'listening': listening = true; waiting(); break;
    case 'level': {
      const ch = channels[e.source === 'input' ? 0 : 1];
      ch.next = Math.max(ch.next,e.level);
      if (e.source === 'input' && inSpeech && e.level >= .008) lastUtterance = e.atMs;
      break;
    }
    case 'vad':
      inSpeech = e.speaking;
      if (e.speaking) {
        currentReply = lastUtterance = null;
        firstRender = false;
        resetMetrics();
        state('Tu parles','Parole détectée',true);
      } else state($('direct').checked ? 'Réponse audio…' : 'Transcription…','Fin de parole');
      break;
    case 'control': if (e.name === 'stop') waiting(); break;
    case 'partial': $('partial').textContent = e.text; break;
    case 'final':
      $('partial').textContent = '';
      if (mode === 'call') { append(e.text,false); state('Réflexion…','Réponse en cours'); }
      break;
    case 'reply': if (mode === 'call') append(e.text,true,e.style,e.turn,e.lang); break;
    case 'draft':
      if (mode === 'dictation') {
        const d = $('draft');
        d.setRangeText((d.value && !/\s$/.test(d.value) ? ' ' : '') + e.text,d.value.length,d.value.length,'preserve');
        $('partial').textContent = '';
        waiting();
      }
      break;
    case 'rendered':
      if (!firstRender) {
        metrics({localMs:e.latencyMs});
        firstRender = true;
        state('Début du rendu…','Rendu Web Audio');
      }
      break;
    case 'signal':
      state(preview ? 'Voix ' + (column === 1 ? 'A' : 'B') : 'Ollobu parle','Rendu Web Audio',true);
      metrics({signalMs:e.latencyMs, inputToSignalMs});
      break;
    case 'playbackPaused':
      state('Lecture en pause','Voix superposées possibles');
      break;
    case 'playbackResumed':
      state('Reprise de la lecture','Rendu Web Audio');
      break;
    case 'metrics':
      if (e.llmProfile || e.pcRoute) showRoute(e);
      metrics(e);
      break;
    case 'interrupted':
      listening = false;
      // A local cancellation pauses PCM until a fresh server receipt.
      // fall through
    case 'barge_in':
      showRoute();
      inSpeech = false;
      lastUtterance = null;
      if (!preview) showCut(e.type === 'barge_in');
      $('partial').textContent = '';
      if (preview) close(); else waiting();
      break;
    case 'drained':
      if (!preview && e.renderConfirmed) desk.refresh();
      currentReply = null;
      if (preview) {
        close();
        if (firstRender && e.renderConfirmed) {
          testedEngines.set(column,currentEngine);
          state('Lecture confirmée','Rendu Web Audio');
          engineCaption();
        }
        else note('Aucun rendu audio confirmé.');
      }
      else waiting();
      break;
    case 'notice':
      note((errors[e.key] || 'Le serveur a signalé un problème.') + (e.provider ? ' ' + e.provider : ''));
      if (e.key === 'call.fallback') {
        $('synth').textContent = e.provider || 'Secours';
        if (preview) currentEngine = e.voice + ' · secours';
      }
      else if (preview) close();
      else waiting();
      break;
    case 'error':
      $('export').disabled = false;
      $('review').hidden = false;
      note(e.message || 'Erreur audio.');
      close();
      break;
  }
}
async function start(which) {
  if (client) return close();
  if (!canAccess() || !$('consent').checked) return;
  note();
  $('confirm').hidden = true;
  column = which;
  firstRender = false;
  trace.reset();
  resetMetrics(column);
  resetGraph();
  started = performance.now();
  $('clock').textContent = '00:00';
  const voice = which === 2 ? selected('voiceB') : selected();
  $('synth').textContent = mode === 'dictation' ? '—' : voice?.provider || '—';
  if (mode === 'preview') currentEngine = voice.name + ' · ' + voice.provider;
  let session;
  try {
    if (!phone) resetCheck();
    routeReview?.begin(mode,settings());
    companion = createCompanionDriver({
      botId:$('botId').value,profile:visualProfile(),
      onFrame:f=>{ check.frame(f); routeReview?.frame(f); portrait(f); }
    });
    session = new VoiceClient({
      ...pc.ticket(), ...settings(), voice: voice?.id || '', botId:$('botId').value,
      ...(phone ? {getTicket:phone.ticket} : {key:$('key').value.trim()}),
      consent:true, mode, direct:$('direct').checked, inputId:$('input').value, outputId:$('output').value,
      onEvent:e => { if (client === session) event(e); }
    });
    client = session;
    state('Connexion…');
    controls();
    await session.start();
    if (mode === 'preview' && client === session) session.preview($('phrase').value.trim());
  } catch (error) {
    if (!session || client === session) {
      close();
      note(error.message || 'Connexion impossible.');
    }
  }
}

function clearTranscript() {
  currentReply = null;
  $('history').replaceChildren();
  $('empty').hidden = mode !== 'call';
  $('draft').value = $('partial').textContent = '';
}
function resetSettings() {
  $('lang').value = catalog.find(v => v.lang === 'fr' && selectable(v))?.lang ||
    catalog.find(selectable)?.lang || 'fr';
  $('style').value = 'neutral';
  $('profile').value = 'auto';
  $('speed').value = '1';
  $('voice').value = $('voiceB').value = '';
  $('phrase').value = '';
  choices();
  refresh();
}
function resetIdentity() {
  ++accountRevision;
  pc.reset();
  learning.reset();
  desk.reset();
  trace.reset();
  resetCheck();
  $('query').value = '';
  $('catalog').open = false;
  $('analyze').checked = false;
  measured('idle','');
  $('consent').checked = false;
  $('confirm').hidden = true;
  clearTranscript();
  resetMetrics();
  resetSettings();
  note();
  idle();
}
async function account(remove) {
  if (client || pending || !canAccess()) return;
  if (remove) {learning.reset(); desk.reset();}
  const revision = accountRevision;
  pending = true;
  controls();
  note();
  try {
    const prefsPath = '/' + $('botId').value + '?lang=' + encodeURIComponent($('lang').value);
    const response = await fetch('/v1/me' + (remove ? '' : prefsPath), {
      method: remove ? 'DELETE' : 'GET', cache:'no-store', redirect:'error', credentials:'omit',
      headers: {Authorization:'Bearer ' + $('key').value.trim()},
      signal:AbortSignal.timeout(8000)
    });
    if (revision !== accountRevision) return;
    if (!response.ok) return note('Opération refusée. Vérifie la clé et le compagnon.');
    if (remove) {
      $('key').value = '';
      resetIdentity();
      state('Données effacées');
    } else {
      const prefs = await response.json();
      if (revision !== accountRevision) return;
      if (!prefs.lang) return note('Aucun réglage enregistré pour ce compagnon.');
      if (![...$('lang').options].some(o=>o.value===prefs.lang && !o.disabled))
        return note('Cette langue mémorisée est indisponible dans ce mode.');
      if (mode !== 'dictation' && !catalog.some(v => selectable(v) && v.id === prefs.voice &&
          (prefs.lang==='auto' || v.lang===prefs.lang)))
        return note('La voix mémorisée n’est plus disponible. Choisis une autre voix.');
      $('lang').value = prefs.lang;
      choices();
      $('voice').value = prefs.voice;
      $('style').value = prefs.style;
      $('profile').value = companionProfiles.some(item=>item.id===prefs.profile) ? prefs.profile : 'auto';
      $('speed').value = prefs.speed;
      configure();
      state('Réglages chargés');
    }
  } catch {
    note(remove ? 'Suppression non confirmée. Vérifie la connexion au service.' :
      'Réglages inaccessibles. Vérifie la connexion au service.');
  } finally { pending = false; controls(); }
}

for (const button of modes) button.onclick = () => setMode(button.dataset.mode);
for (const id of ['key','botId']) $(id).oninput = () => {
  resetIdentity();
  restoreAtelier();
};
$('load').onclick = () => account(false);
$('forget').onclick = () => { $('confirm').hidden = false; };
$('cancelDelete').onclick = () => { $('confirm').hidden = true; };
$('delete').onclick = () => account(true);
$('clear').onclick = () => {
  if (mode === 'dictation') $('draft').value = '';
  else { currentReply = null; $('history').replaceChildren(); $('empty').hidden = false; }
  $('partial').textContent = '';
};
$('consent').onchange = () => {
  if (!$('consent').checked && client) close();
  controls();
};
$('start').onclick = () => start(1);
$('auditionB').onclick = () => start(2);
$('frenchPair').onclick = () => {
  if (mode !== 'preview' || client || pending || $('frenchPair').hidden) return;
  $('lang').value = 'fr';
  choices();
  $('voice').value = 'ff_amelie';
  $('voiceB').value = 'fm_theo';
  configure();
  $('start').focus();
};
$('mute').onclick = () => {
  if (!client || !ready) return;
  muted = !muted;
  listening = false;
  client.mute(muted);
  waiting();
  controls();
};
$('interrupt').onclick = () => client?.interrupt();
$('lang').onchange = () => { choices(); configure(); };
$('analyze').onchange = () => {
  const on=$('analyze').checked;
  diagnostic?.enable(on);
  measured(on?'armed':'idle',on?'Le diagnostic commencera quand tu parleras.':'');
};
$('export').onclick = () => {
  try {
    check.download();
    $('exportStatus').textContent='Export JSON demandé. Vérifie les téléchargements de ton navigateur.';
  } catch { $('exportStatus').textContent='Export indisponible dans ce navigateur.'; }
};
$('query').oninput = searchVoices;
$('catalog').ontoggle = () => { if ($('catalog').open) searchVoices(); };
$('style').onchange = $('profile').onchange = $('speed').onchange = $('voice').onchange = $('voiceB').onchange = configure;
$('phrase').oninput = () => { resetMetrics(); controls(); };
$('speed').oninput = () => { $('speedLabel').textContent = settings().speed.toFixed(2).replace('.',',') + ' ×'; };
for (const id of ['input','output']) $(id).onchange = async () => {
  resetMetrics();
  const active = client;
  if (!active) return;
  try {
    if (id === 'input') {
      await active.setInput($(id).value);
      if (active === client) { listening = false; trace.handle({type:'inputChange'}); waiting(); }
    }
    else await active.setOutput($(id).value);
  } catch (e) {
    if (active !== client || e.code === 'cancelled') return;
    $(id).value = active[id + 'Id'];
    note(e.message);
  }
};
navigator.mediaDevices?.addEventListener('devicechange', devices);
addEventListener('pagehide', () => {
  close();
  $('key').value = '';
  phone?.hide();
  resetIdentity();
});
resetCheck();
setMode(mode);
devices();
try {
  const response = await fetch('/v1/voices', {cache:'no-store',signal:AbortSignal.timeout(8000)});
  if (!response.ok) throw Error();
  const data = await response.json();
  atelierEnabled = !phonePage && data.atelier === true;
  pc.enable(!phone && data.pcAgent === true, data.pcAudio === true);
  $('desk').hidden = data.workspace !== true;
  const priorities = {kokoro:0,kitten:1,supertonic:2,flite:3,espeak:4};
  for (const language of data.languages || []) {
    if (!/^[a-z]{2}$/.test(language.id)) continue;
    const item = new Option(language.label + ' · essai', language.id);
    item.dataset.calls = language.call ? 'yes' : 'no';
    $('lang').add(item);
    samples[language.id] = language.sample;
  }
  catalog = data.voices.sort((a,b) => (priorities[a.provider] ?? 4) - (priorities[b.provider] ?? 4));
  $('voiceCount').textContent = catalog.filter(v=>v.available).length + ' / ' + catalog.length + ' activées';
  $('direct').dataset.available = data.direct ? 'yes' : 'no';
  $('direct').onchange = () => { trace.reset(); refresh(); };
  stt = data.stt;
  llm = data.llm;
  $('recognizer').textContent = stt;
  $('model').textContent = llm === 'rules' ? 'Réponses fixes' : llm === 'local' ? 'Modèle local' : llm;
  setMode(mode);
  resetSettings();
  catalogReady = true;
  restoreAtelier();
  $('health').textContent = 'API disponible';
  $('health').dataset.online = 'true';
  if (phone) await phone.init();
  if (!catalog.some(v => v.available)) note('Aucune voix disponible. Installe un moteur de synthèse local.');
} catch {
  $('health').textContent = 'API indisponible';
  if (phone) $('pairStatus').textContent = 'Serveur de test inaccessible. Vérifie ton réseau puis recharge la page.';
  note('Le catalogue est inaccessible. Vérifie le serveur et recharge cette page.');
}
