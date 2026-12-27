// Display evidence from the existing client. No extra capture, timer, transcript
// or network access. The server and the browser have distinct clock origins.
const ms = n => Number.isFinite(n) && n >= 0 ? Math.round(n) + ' ms' : '';
const isTurn = n => Number.isSafeInteger(n) && n >= 0;
const fields = ['sttMs','firstTokenMs','hostMs','controlMs','firstReplyMs','firstAudioMs'];

export function callTrace(paint) {
  let turn, active, stopped, listening, t, headline, status;
  function reset() {
    turn = null;
    active = stopped = listening = false;
    t = {};
    headline = 'En attente d’un appel';
    status = 'idle';
    draw();
  }
  function draw() {
    const rows = [];
    function row(name, measured, pending = false) {
      rows.push({name, value: measured || '—', state: measured ? 'seen' :
        active && pending ? 'current' : 'waiting'});
    }
    const endOfVoice = ms(t.pauseMs) ? 'Pause de ' + ms(t.pauseMs) : 'Fin détectée';
    row('Ta parole', t.vadEnd ? endOfVoice : t.vad ? 'Détectée' :
      listening ? 'Micro confirmé' : '', !t.vadEnd);
    row('Transcription', ms(t.sttMs) || (t.final ? 'Texte reçu' : t.partial ? 'Provisoire' : ''), t.vadEnd);
    const source = ms(t.hostMs) ? 'Application' : ms(t.controlMs) ? 'Commande' : 'Premier jeton';
    row(source, ms(t.firstTokenMs) || ms(t.hostMs) || ms(t.controlMs), t.final && !t.reply);
    row('Premier texte à dire', ms(t.firstReplyMs) || (t.reply ? 'Texte reçu' : ''), t.final);
    row('Premier bloc audio', ms(t.firstAudioMs), t.reply && !t.render);
    row('Rendu Web Audio', ms(t.localMs) || (t.render ? 'Bloc reçu' : ''), !!ms(t.firstAudioMs));
    row('Retour à l’écoute', t.resumed ? 'Confirmé' : '', t.render);
    paint({rows, headline, status, signal:ms(t.signalMs), total:ms(t.inputToSignalMs)});
  }
  function end(text, state = 'stopped') {
    active = false;
    stopped = true;
    headline = text;
    status = state;
    t.resumed = false;
  }
  function handle(e) {
    // A server-initiated interruption can carry the *new* turn number.
    if (e.type === 'ready') {
      reset();
      headline = 'Vérification du micro';
    } else if (e.type === 'listening') {
      listening = true;
      if (!active && !stopped) headline = 'Micro confirmé';
    } else if (e.type === 'vad' && e.speaking) {
      if (!isTurn(e.turn) || (isTurn(turn) && e.turn <= turn)) return;
      turn = e.turn;
      active = true;
      stopped = false;
      status = 'active';
      headline = 'Parole détectée';
      t = {vad:true};
    } else if (e.type === 'interrupted') {
      listening = false;
      end(e.reason === 'mute' ? 'Micro coupé' : 'Interruption demandée');
    } else if (e.type === 'barge_in') {
      if (isTurn(turn) && isTurn(e.turn) && e.turn < turn) return;
      end('Interruption confirmée');
    } else if (e.type === 'muted' || e.type === 'inputChange') {
      listening = false;
      if (e.on) end('Micro coupé');
      else if (!active) {
        headline = 'Vérification du micro';
        t.resumed = false;
        stopped = false;
      }
    } else if (e.type === 'status' && e.state === 'reconnecting') {
      listening = false;
      end('Connexion perdue');
    } else if (e.type === 'error') {
      listening = false;
      end('Erreur audio');
    } else if (e.type === 'close') {
      listening = false;
      if (active) end('Tour interrompu');
      else if (!stopped) headline = 'Micro fermé';
    } else {
      if (!active || e.turn !== turn) return;
      switch (e.type) {
        case 'vad':
          t.vadEnd = true;
          t.pauseMs = e.pauseMs;
          headline = 'Transcription';
          break;
        case 'partial': t.partial = true; break;
        case 'final':
          t.final = true;
          headline = 'Réponse en préparation';
          break;
        case 'reply':
          if (t.reply) return;
          t.reply = true;
          headline = 'Texte reçu';
          break;
        case 'metrics':
          for (const k of fields) if (ms(e[k])) t[k] = e[k];
          if (ms(t.firstAudioMs) && !t.render) headline = 'Audio produit';
          break;
        case 'rendered':
          if (t.render) return;
          t.render = true;
          t.localMs = e.latencyMs;
          headline = 'Rendu commencé';
          break;
        case 'signal':
          t.signalMs = e.latencyMs;
          t.inputToSignalMs = e.inputToSignalMs;
          headline = 'Signal détecté';
          break;
        case 'playbackPaused':
          headline = 'Lecture en pause';
          break;
        case 'playbackResumed':
          headline = 'Reprise de la lecture';
          break;
        case 'played': t.played = true; return;
        case 'drained':
          if (e.renderConfirmed && t.render && t.played && ms(t.signalMs)) {
            end('Lecture confirmée', 'confirmed');
            t.resumed = listening;
          } else end('Lecture non vérifiée');
          break;
        case 'control':
          if (e.name !== 'stop') return;
          end('Arrêt vocal');
          break;
        case 'notice':
          if (e.key === 'call.fallback') return;
          end(e.key === 'call.noSpeech' ? 'Parole non reconnue' : 'Réponse indisponible');
          break;
        default: return;
      }
    }
    draw();
  }
  reset();
  return {reset, handle};
}

export function mountTrace(root) {
  const list = root.querySelector('ol');
  const title = root.querySelector('summary span');
  const signal = root.querySelector('[data-signal]');
  const total = root.querySelector('[data-total]');
  const update = (node, text) => { if (node.textContent !== text) node.textContent = text; };
  return callTrace(view => {
    root.dataset.state = view.status;
    update(title, view.headline);
    update(signal, view.signal || '—');
    update(total, view.total || '—');
    view.rows.forEach(({name,value,state},i) => {
      let row = list.children[i];
      if (!row) {
        row = document.createElement('li');
        row.append(document.createElement('span'),document.createElement('b'));
        list.append(row);
      }
      row.dataset.state = state;
      update(row.firstChild, name);
      update(row.lastChild, value);
    });
  });
}
