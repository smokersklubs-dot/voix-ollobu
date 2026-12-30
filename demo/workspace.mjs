import {createWorkspace} from '/sdk/workspace.mjs';

export function mountWorkspace($, canAccess) {
  const panel=$('desk'), content=$('deskList'), label=$('deskInfo');
  let revision=0, busy=false;
  const reset=()=>{
    ++revision;
    busy=false;
    content.replaceChildren();
    label.textContent='Connectez-vous avec la clé du studio puis actualisez.';
    $('deskRefresh').disabled=false;
  };
  function render(state) {
    const operator=state.role==='operator';
    label.textContent=(operator?'Opérateur':'Consultation')+' · '+state.callsRemaining+
      ' accès d’appel disponibles aujourd’hui pour votre entreprise.';
    content.replaceChildren();
    function line(text) {
      const p=document.createElement('p');
      p.textContent=text;
      content.append(p);
    }
    function button(text, action, id) {
      const b=document.createElement('button');
      b.type='button';
      b.textContent=text;
      b.dataset.action=action;
      b.onclick=()=>load(action,id);
      content.append(b);
    }
    line(state.canResume?'Reprise disponible. Au prochain appel, dites « Et maintenant ? ».' :
      state.memory?'Mémoire activée. Demandez où est votre commande.':
      'Sur accord, seule la référence de la commande consultée est retenue pendant 24 h.');
    button(state.memory?'Oublier la commande et désactiver':'Activer la mémoire',state.memory?'forget':'remember');
    if (!operator) return;
    if (!state.missions.length) line('Dites « Prépare un rappel ». Vous pourrez ensuite créer une tâche interne ici.');
    for (const task of state.missions) {
      const description='Relance · commande '+task.order;
      const title={review:'À confirmer',open:'Tâche ouverte',declined:'Refusée',done:'Terminée'}[task.state];
      line(description+' · '+title);
      if (task.state==='review') {
        line('La confirmation crée une tâche interne pour sept jours. Aucun envoi au client.');
        button('Créer la tâche','approve',task.id);
        button('Refuser','decline',task.id);
      } else if (task.state==='open') button('Marquer comme faite','complete',task.id);
    }
  }
  async function load(action,id) {
    if (panel.hidden || busy) return;
    if (!canAccess()) return reset();
    const identity=++revision, key=$('key').value.trim(), botId=$('botId').value;
    busy=true;
    for (const b of panel.querySelectorAll('button')) b.disabled=true;
    label.textContent='Actualisation…';
    try {
      const api=createWorkspace({botId,authorize:()=>key});
      const data=id ? await api.decide(action,id) : action==='remember'?await api.remember():
        action==='forget'?await api.forget():await api.status();
      if (revision===identity) render(data);
    } catch (e) {
      if (revision!==identity) return;
      content.replaceChildren();
      label.textContent=e.status?e.message:'Connexion interrompue. Actualisez pour vérifier la décision.';
    } finally {
      if (revision===identity) { busy=false; $('deskRefresh').disabled=false; }
    }
  }
  panel.ontoggle=()=>{if(panel.open)load()};
  $('deskRefresh').onclick=()=>load();
  return {reset,refresh:()=>{if(panel.open)load()}};
}
