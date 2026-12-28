// Display exactly the aggregate computed by device-check. No event or free text
// is handed to the clipboard. The v3 JSON download remains unchanged.
const countText=n=>n===1?'1 tour mesuré':n+' tours mesurés';
const time=n=>n===null ? '—' : n.toLocaleString('fr-FR')+' ms';
const platform=key=>key==='ios'?'iOS':key==='android'?'Android':'navigateur';

export function phoneSummaryText(r) {
  return [
    'Ollobu · '+platform(r.platform)+' · rendu logiciel',
    countText(r.count)+' · '+r.unmeasured+' hors mesure'+(r.pending?' · 1 en cours':''),
    'Dernier délai '+time(r.lastMs)+' · médiane '+time(r.medianMs)+' · P90 '+time(r.p90Ms),
    'Sous 800 ms · '+(r.count?r.below800+' sur '+r.count:'—'),
    'Interruptions confirmées · '+r.speechCuts+' par la voix · '+r.confirmedCuts+' par bouton',
    'Bouche · '+r.visemes+' formes distinctes · '+r.mouthRest+' retours au repos',
    'Reprises · '+r.resumes+' · brouillons de dictée · '+r.drafts,
    'Sortie physique et synchronisation à vérifier sur l’appareil.'
  ].join('\n');
}

export function mountPhoneReport($,check) {
  const panel=$('phoneReport'),copy=$('copyPhoneReport'),status=$('phoneCopyStatus');
  const manual=$('phoneCopyText');
  let revision=0;
  function clearCopy() {
    ++revision;
    manual.value=status.textContent='';
    manual.hidden=true;
  }
  function reset() {
    clearCopy();
    $('phoneDetails').open=false;
    paint();
  }
  function paint() {
    const row=check.callSummary();
    $('phoneCount').textContent=countText(row.count);
    $('phoneLast').textContent=time(row.lastMs);
    $('phoneMedian').textContent=time(row.medianMs);
    $('phoneP90').textContent=time(row.p90Ms);
    $('phoneFast').textContent=row.count ? row.below800+' / '+row.count : '—';
    const pending=row.pending?'Tour en cours. Mesure après la fin du rendu.':
      !row.count && !row.unmeasured?'Pose une question et laisse finir la réponse.':
      row.count<2?'La médiane et le P90 apparaissent dès deux mesures.':
      row.count<10?'Sur moins de dix tours, le P90 est le délai le plus long.':
      'Mesures cumulées sur cette page.';
    if ($('phonePending').textContent!==pending) $('phonePending').textContent=pending;
    $('phoneSkipped').textContent=String(row.unmeasured);
    $('phoneSpeech').textContent=String(row.speechCuts);
    $('phoneButton').textContent=String(row.confirmedCuts);
    $('phoneVisemes').textContent=String(row.visemes);
    $('phoneRest').textContent=String(row.mouthRest);
    $('phoneResumes').textContent=String(row.resumes);
    $('phoneDrafts').textContent=String(row.drafts);
    copy.disabled=!(row.count || row.unmeasured || row.drafts);
  }
  // Update on transitions only. The microphone and render callbacks do not
  // sort samples or touch the DOM for each audio block.
  function update(type) {
    if (['vad','drained','listening','draft'].includes(type)) clearCopy();
    if (['ready','status','notice','control','vad','draft','listening','drained',
      'interrupted','barge_in','error','suspended','muted'].includes(type)) paint();
  }
  copy.onclick=async()=>{
    clearCopy();
    const id=revision;
    const text=phoneSummaryText(check.callSummary());
    try {
      await navigator.clipboard.writeText(text);
      if (id===revision) status.textContent='Résumé copié. Joins aussi le fichier JSON.';
    } catch {
      if (id!==revision) return;
      manual.value=text;
      manual.hidden=false;
      manual.focus();
      manual.select();
      status.textContent='Copie le texte sélectionné puis joins le fichier JSON.';
    }
  };
  panel.hidden=false;
  reset();
  return {update,reset};
}
