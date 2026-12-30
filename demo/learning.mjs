// The server supplies opaque observation, candidate and proposal IDs. There
// is deliberately no field for transcripts, free-form terms or audio here.
const modes = {call:'Appel', dictation:'Dictée'};
const languages = {fr:'Français', en:'Anglais', zh:'Mandarin'};
const types = {
  correction:'Correction', cache:'Cache audio', vocabulary:'Lexique métier',
  language:'Qualité de langue', latency:'Délai de réponse'
};
const states = {
  pending:'À décider', accepted:'Validée', rejected:'Refusée', trial:'En essai',
  kept:'Conservée', rolled_back:'Annulée'
};
const labels = {
  enable:'Apprentissage activé pour ce compagnon.',
  feedback:'Merci, ton retour est enregistré.',
  accept:'Proposition validée.', reject:'Proposition refusée.',
  apply:'Essai lancé pour les prochains tours.', keep:'Changement conservé.',
  rollback:'Réglage précédent rétabli.', erase:'Apprentissage désactivé et effacé.'
};
const stamp = new Intl.DateTimeFormat('fr-FR', {day:'2-digit', month:'short', hour:'2-digit', minute:'2-digit'});
const ms = n => Number.isFinite(n) ? Math.round(n).toLocaleString('fr-FR') + ' ms' : '—';
const context = r => modes[r.mode] + ' · ' + languages[r.lang];
const plural = (n, term) => n + ' ' + term + (n > 1 ? 's' : '');
function node(tag, value, name) {
  const part = document.createElement(tag);
  if (name) part.className = name;
  if (value !== undefined) part.textContent = value;
  return part;
}
const note = s => node('p',s,'note');
function button(label, fn, name = '') {
  const b = node('button',label,name);
  b.type = 'button';
  b.onclick = fn;
  return b;
}
function group(...children) {
  const div = node('div', undefined, 'learn-controls');
  div.append(...children);
  return div;
}
function tabs(items, current, select, title) {
  const bar = group();
  bar.classList.add('learn-tabs');
  bar.setAttribute('role','group');
  bar.setAttribute('aria-label',title);
  for (const [id,label] of items) {
    const b = button(label, () => select(id));
    b.dataset.view = id;
    b.setAttribute('aria-pressed',String(current === id));
    bar.append(b);
  }
  return bar;
}
function scores(stat) {
  const list = node('dl',undefined,'learn-scores');
  const ratio = stat?.ratings ? stat.positive + ' / ' + stat.ratings : '—';
  for (const [term,value] of [
    ['Tours',stat?.turns ?? 0], ['Corrections',stat?.corrections ?? 0],
    ['Avis positifs',ratio], ['Délai moyen',ms(stat?.latencyMs)]
  ]) {
    const pair = node('div');
    pair.append(node('dt',term),node('dd',value));
    list.append(pair);
  }
  return list;
}
function reading(stat) {
  const cell = node('div');
  cell.append(scores(stat),note(plural(stat?.measured ?? 0,'délai') + ' pris en compte'));
  return cell;
}
function compare(p) {
  const grid = node('div',undefined,'learn-comparison');
  for (const [label,stat] of [['Avant',p.before],['Pendant l’essai',p.after]]) {
    const cell = reading(stat);
    cell.prepend(node('strong',label));
    grid.append(cell);
  }
  return grid;
}

export function mountLearning($, canAccess) {
  const panel = $('learning'), body = $('learningBody'), message = $('learningMessage');
  const refresh = $('learningRefresh');
  let generation = 0, request = null, data = null, view = 'journal', period = 'weekly';
  let queued = false, timer;
  function notify(s = '', error = false) {
    message.textContent = s;
    message.dataset.error = String(error);
  }
  function confirmErase(show) {
    $('confirmLearning').hidden = !show;
    $('forgetLearning').hidden = show;
  }
  function clear() {
    delete panel.dataset.enabled;
    data = null;
    body.replaceChildren();
    $('learningScope').textContent = '';
    $('learningState').textContent = 'Sur accord';
    $('learningErase').hidden = true;
    $('openLearning').textContent = 'Gérer l’apprentissage facultatif';
    confirmErase(false);
    notify();
  }
  function reset() {
    ++generation;
    request?.abort();
    request = null;
    clearTimeout(timer);
    queued = false;
    view = 'journal';
    period = 'weekly';
    panel.open = $('learningGuide').open = false;
    clear();
    busy(false);
  }
  function busy(value) {
    panel.setAttribute('aria-busy',String(value));
    refresh.disabled = value || !canAccess();
    body.inert = value;
    $('learningErase').inert = value;
  }
  function afterTurn() {
    if (!panel.open || !canAccess()) return;
    if (request) { queued = true; return; }
    clearTimeout(timer);
    timer = setTimeout(() => { if (panel.open) update(); }, 180);
  }
  async function update(change) {
    if (request) return;
    if (!canAccess()) {
      clear();
      busy(false);
      return notify('Saisis ta clé d’accès et le nom du compagnon dans Accès au studio.');
    }
    const rev = generation, bot = $('botId').value;
    const controller = new AbortController();
    request = controller;
    const timeout = setTimeout(() => controller.abort(),8000);
    const current = () => rev === generation && bot === $('botId').value && request === controller;
    busy(true);
    if (!data || change) notify(change ? 'Enregistrement…' : 'Vérification en cours…');
    try {
      const headers = {Authorization:'Bearer ' + $('key').value.trim()};
      if (change) headers['Content-Type'] = 'application/json';
      const response = await fetch('/v1/learning/' + encodeURIComponent(bot), {
        method:change ? 'POST' : 'GET', body:change && JSON.stringify(change), headers,
        cache:'no-store', credentials:'omit', redirect:'error', signal:controller.signal
      });
      if (!current()) return;
      if (!response.ok) {
        clear();
        const errors = {
          401:'Clé d’accès refusée.', 403:'Accès refusé pour cette opération. Actualise tes droits.',
          409:'Ce tour ou cet essai a changé. Actualise la liste.',
          429:'Trop de demandes. Réessaie dans un instant.'
        };
        return notify(errors[response.status] || 'Opération non confirmée. Actualise la liste.',true);
      }
      const result = await response.json();
      if (!current()) return;
      data = result;
      if (change?.action === 'erase') { view = 'journal'; period = 'weekly'; }
      if (change) confirmErase(false);
      render();
      notify(labels[change?.action]);
    } catch {
      if (!current()) return;
      clear();
      notify('État non confirmé. Vérifie la connexion puis actualise.',true);
    } finally {
      clearTimeout(timeout);
      if (current()) {
        request = null;
        busy(false);
        if (queued) { queued = false; afterTurn(); }
      }
    }
  }

  function consent() {
    const checkbox = node('input');
    checkbox.type = 'checkbox';
    checkbox.id = 'learningConsent';
    checkbox.autocomplete = 'off';
    const label = node('label',undefined,'checkbox');
    label.append(checkbox,node('span','J’autorise ce compagnon à retenir mes avis, les délais et les termes du lexique repérés dans mes appels et dictées ainsi que mes réglages audio par langue.'));
    const activate = button('Activer l’apprentissage', () => {
      if (checkbox.checked) update({action:'enable'});
    },'learn-main');
    activate.id = 'enableLearning';
    activate.disabled = true;
    checkbox.onchange = () => { activate.disabled = !checkbox.checked; };
    body.append(node('p','Tu choisis si le carnet est activé','learn-intro'),
      note('Ce carnet conserve les observations pendant 30 jours maximum, sans audio ni transcription complète. Tu peux tout effacer à tout moment.'),
      label,activate);
  }
  function entry(r) {
    const item = node('article');
    const top = node('div',undefined,'learn-head');
    top.append(node('strong',context(r)),node('span',stamp.format(new Date(r.at))));
    item.append(top);
    if (r.latencyMs != null) {
      item.append(note((r.mode === 'call' ? 'Rendu web' : 'Transcription') + ' en ' + ms(r.latencyMs)));
    }
    for (const applied of r.applied) item.append(node('p',applied,'learn-term'));
    const feedback = fields => update({action:'feedback', id:r.id, ...fields});
    if (r.satisfied != null) item.append(note(r.satisfied ? 'Avis positif enregistré' : 'Avis négatif enregistré'));
    else if (r.editable) {
      item.append(group(
        button('Satisfait',() => feedback({satisfied:true})),
        button('Insatisfait',() => feedback({satisfied:false}))
      ));
    }
    if (r.correction) {
      const chosen = r.candidates.find(c => c.id === r.correction);
      item.append(note(chosen ? 'Correction signalée · ' + chosen.label : 'Correction signalée'));
    } else if (r.editable && r.candidates.length) {
      item.append(note('Signaler une correction pour ce tour'));
      for (const c of r.candidates) {
        item.append(button(c.label,() => feedback({correction:c.id}),'learn-choice'));
      }
    }
    return item;
  }
  function proposal(p, canDecide) {
    const item = node('article');
    item.dataset.phase = p.status;
    const top = node('div',undefined,'learn-head');
    top.append(node('strong',types[p.kind]),node('span',states[p.status],'learn-tag'));
    const diagnostic = ['latency','language'].includes(p.kind);
    item.append(top,node('h3',p.label),
      note(context(p) + ' · ' + plural(p.proofs, 'observation')));
    if (canDecide && diagnostic && ['pending','accepted'].includes(p.status))
      item.append(note('La validation demande un test hors ligne. Le moteur restera inchangé.'));
    if (p.before || p.after) item.append(compare(p));
    if (p.status === 'trial' && p.before?.turns < 5)
      item.append(note('Moins de cinq tours de référence. Le retour en arrière reste manuel.'));
    if (p.automatic) item.append(note('Le moteur a rétabli le réglage précédent.'));
    const act = (action, label, name) => button(label, () => update({action,id:p.id}),name);
    if (p.status === 'pending') {
      if (canDecide && !diagnostic) item.append(note('Après validation, tu décides quand lancer l’essai.'));
      const actions = group();
      if (canDecide) actions.append(act('accept','Valider','learn-main'));
      actions.append(act('reject','Refuser'));
      item.append(actions);
    } else if (canDecide && p.canApply) item.append(group(act('apply','Lancer l’essai','learn-main')));
    else if (canDecide && !diagnostic && p.status === 'accepted')
      item.append(note('Pour lancer l’essai, termine tout essai en cours et réunis trois tours comparables.'));
    if (canDecide && p.status === 'trial' && !p.canKeep)
      item.append(note('Tu pourras garder ce réglage après cinq tours comparables.'));
    if (p.canRollback || (canDecide && p.canKeep)) {
      const actions = group();
      if (canDecide && p.canKeep) actions.append(act('keep','Garder','learn-main'));
      if (p.canRollback) actions.append(act('rollback','Revenir en arrière'));
      item.append(actions);
    }
    return item;
  }
  function select(key) {
    if (['weekly','monthly'].includes(key)) period = key;
    else view = key;
    notify();
    render();
    body.querySelector('[data-view="' + key + '"]').focus({preventScroll:true});
  }
  function render() {
    const {enabled,proposals,recent} = data;
    // Older standalone notebooks have no enterprise decision flag.
    const canDecide = data.canDecide === undefined || data.canDecide === true;
    panel.dataset.enabled = String(enabled);
    const waiting = proposals.filter(p => p.status === 'pending').length;
    $('learningScope').textContent = 'Compagnon · ' + $('botId').value;
    $('learningState').textContent = enabled ? (waiting ? waiting + (canDecide ? ' à décider' : ' à consulter') : 'Activé') : 'Désactivé';
    $('openLearning').textContent = enabled ? 'Gérer l’apprentissage actif' : 'Gérer l’apprentissage facultatif';
    $('learningErase').hidden = !enabled;
    body.replaceChildren();
    if (!enabled) return consent();
    body.append(tabs([['journal','Journal'], ['ideas','Propositions'], ['report','Bilan']],view,select,'Apprentissage'));
    if (view === 'journal') {
      if (!recent.length) body.append(note('Le prochain appel ou brouillon transcrit apparaîtra ici.'));
      else {
        body.append(note('Pour chaque tour, tu peux donner un avis et signaler une correction une seule fois.'));
        const list = node('div',undefined,'learn-log');
        list.append(...recent.map(entry));
        body.append(list);
      }
    } else if (view === 'ideas') {
      if (!canDecide) body.append(note('Ton rôle permet de refuser une proposition ou de revenir en arrière. Seul un opérateur peut valider, essayer ou garder un réglage dans son propre carnet.'));
      if (!proposals.length) body.append(note('Les propositions apparaîtront lorsque plusieurs observations se recoupent.'));
      else {
        const archive = node('details');
        archive.append(node('summary','Décisions passées'));
        const priority = ['trial','pending','accepted','kept','rolled_back','rejected'];
        for (const p of [...proposals].sort((a,b) => priority.indexOf(a.status)-priority.indexOf(b.status)))
          (['rolled_back','rejected'].includes(p.status) ? archive : body).append(proposal(p,canDecide));
        if (archive.childElementCount > 1) body.append(archive);
      }
    } else {
      body.append(tabs([['weekly','7 jours'], ['monthly','30 jours']],period,select,'Période glissante'));
      if (!data[period].length) body.append(note('Aucun tour sur cette période.'));
      for (const stat of data[period]) {
        const item = node('article');
        item.append(node('strong',context(stat)),reading(stat));
        body.append(item);
      }
      body.append(note('Délai depuis la fin de parole détectée, jusqu’au rendu web en appel ou au texte final en dictée. Les avis absents sont exclus.'));
    }
  }
  panel.ontoggle = () => { if (panel.open) update(); };
  refresh.onclick = () => update();
  $('openLearning').onclick = () => {
    if (panel.open) update(); else panel.open = true;
    panel.querySelector('summary').focus();
    panel.scrollIntoView({block:'start'});
  };
  $('forgetLearning').onclick = () => confirmErase(true);
  $('cancelLearning').onclick = () => confirmErase(false);
  $('eraseLearning').onclick = () => update({action:'erase'});
  return {
    reset,
    observe(e) {
      if (e.type === 'ready') {
        if (!data || panel.open) update();
      } else if (e.learningId || (data?.enabled && ['drained','barge_in'].includes(e.type))) afterTurn();
    }
  };
}
