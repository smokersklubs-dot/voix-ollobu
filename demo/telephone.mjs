// Test lab only. Persistent app keys never enter this page.
// The cookie is HttpOnly. VoiceClient sees only single-use v1 tickets.
export function phoneSession($, reset, controls) {
  let timer, deadline=0, generation=0, busy=false, checking=null;
  const entry=$('pairEntry'), code=$('pairCode'), submit=$('pairButton');
  const message=text=>{$('pairStatus').textContent=text};
  const active=()=>deadline>performance.now() && document.body.dataset.phone==='ready';
  const expired='Session expirée. Exporte tes mesures avant de fermer cette page.';
  function end(text) {
    ++generation;
    clearInterval(timer);
    checking=null;
    deadline=0;
    code.value=$('phrase').value=$('query').value='';
    $('pairGranted').hidden=$('revoke').hidden=true;
    reset();
    document.body.dataset.phone='report';
    $('pairReport').hidden=false;
    message(text);
  }
  async function post(url,body,signal=AbortSignal.timeout(8000)) {
    const response=await fetch(url,{
      credentials:'same-origin',cache:'no-store',redirect:'error',signal,method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
    });
    if (!response.ok) throw Object.assign(new Error('Accès au test refusé.'),{status:response.status});
    return response.json();
  }
  function tick() {
    if (!deadline) return;
    if (deadline<=performance.now()) return end(expired);
    if (!active()) return;
    const seconds=Math.ceil((deadline-performance.now())/1000);
    message('Test privé · '+Math.floor(seconds/60)+' min '+String(seconds%60).padStart(2,'0')+' s restantes');
  }
  async function pair(restore=false) {
    if (busy || deadline || (!restore && !code.checkValidity())) return;
    const id=++generation;
    const started=performance.now();
    busy=submit.disabled=true;
    message('Vérification…');
    try {
      const session=restore ? await post('/telephone/etat',{}) :
        await post('/telephone/associer',{code:code.value});
      if (generation!==id) return;
      if (!/^test[12]$/.test(session.bot) || !Number.isInteger(session.seconds) ||
          session.seconds<1 || session.seconds>900) throw new Error();
      $('botId').value=session.bot;
      deadline=started+session.seconds*1000;
      document.body.dataset.phone='ready';
      entry.hidden=true;
      $('pairGranted').hidden=$('pairReport').hidden=$('revoke').hidden=false;
      timer=setInterval(tick,1000);
      reset();
      if (document.visibilityState==='hidden') visibility();
      else tick();
    } catch (e) {
      if (generation!==id) return;
      message(restore && e.status===401 ? '' :
        e.status===401 ? 'Code incorrect ou déjà utilisé.' :
        e.status===410 ? 'Codes expirés ou déjà utilisés. Relance le banc sur ton ordinateur.' :
        e.status===429 ? 'Trop de tentatives. Relance le banc sur ton ordinateur.' :
        'Serveur de test inaccessible. Vérifie ton réseau.');
    } finally {
      if (generation===id || deadline) {code.value='';busy=submit.disabled=false}
    }
  }
  // Hide private fields before suspension. On some phones the local monotonic
  // clock pauses in sleep, while the lease on the computer keeps running.
  function visibility() {
    if (!deadline) return;
    const id=++generation;
    checking=null;
    document.body.dataset.phone='pair';
    $('pairGranted').hidden=$('pairReport').hidden=true;
    message('Vérification de la session…');
    if (deadline<=performance.now()) return end(expired);
    if (document.visibilityState==='hidden') return;
    if (navigator.onLine===false) {
      message('Retour du réseau attendu pour vérifier la session.');
      return;
    }
    const started=performance.now();
    checking=post('/telephone/etat',{}).then(session=>{
      if (generation!==id) return;
      if (session.bot!==$('botId').value || !Number.isInteger(session.seconds) ||
          session.seconds<1 || session.seconds>900) return end(expired);
      deadline=Math.min(deadline,started+session.seconds*1000);
      if (deadline<=performance.now()) return end(expired);
      document.body.dataset.phone='ready';
      $('pairGranted').hidden=$('pairReport').hidden=false;
      controls();
      tick();
    }).catch(e=>{
      if (generation!==id) return;
      end(e.status===401 || e.status===403 ? expired :
        'Vérification impossible. Exporte tes mesures puis recharge la page.');
    }).finally(()=>{if(generation===id) checking=null});
  }
  function hide() {
    ++generation;
    clearInterval(timer);
    checking=null;
    deadline=0;
    busy=false;
    code.value='';
    entry.hidden=false;
    $('pairGranted').hidden=$('revoke').hidden=$('pairReport').hidden=true;
    document.body.dataset.phone='pair';
    message('');
  }
  $('pairing').hidden=false;
  $('pairConsent').append($('consent').parentElement);
  submit.onclick=()=>pair();
  code.onkeydown=e=>{if(e.key==='Enter')pair()};
  code.oninput=()=>{code.value=code.value.replace(/[^0-9]/g,'')};
  $('revoke').onclick=async()=>{
    end('Fermeture de la session…');
    const id=generation;
    try {
      await post('/telephone/quitter',{});
      if(generation===id) message('Accès révoqué. Exporte tes mesures avant de fermer cette page.');
    } catch {
      if(generation===id) message('Fermeture locale. Révocation serveur non confirmée. Arrête le banc sur ton ordinateur.');
    }
  };
  document.addEventListener('visibilitychange',visibility);
  window.addEventListener('online',()=>{
    if (deadline && !active() && !checking && document.visibilityState!=='hidden') visibility();
  });
  window.addEventListener('pageshow',event=>{if(event.persisted)pair(true)});
  hide();
  message('Chargement du catalogue de test…');
  return {
    active,hide,
    init:()=>pair(true),
    async ticket(body,signal) {
      if (checking) await checking;
      if (!active()) throw Object.assign(new Error('Session indisponible.'),{code:'auth'});
      const id=generation;
      try {
        const response=await post('/v1/tickets',body,signal);
        if (generation!==id || !active()) throw Object.assign(new Error('Session fermée.'),{code:'auth'});
        return response.ticket;
      } catch(e) {
        if (e.status===429) throw Object.assign(new Error('Quota du test atteint.'),{code:'quota'});
        if (e.status===401 || e.status===403) {
          if (generation===id) end('Accès expiré. Exporte tes mesures puis relance le banc pour réessayer.');
          throw Object.assign(new Error('Session expirée.'),{code:'auth'});
        }
        throw e;
      }
    }
  };
}
