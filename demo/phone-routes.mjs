// Optional /telephone exercise. Reuse SDK events from the current call.
// Never open a second stream, guess a physical sink, or persist user strings.
import {createDeviceCheck} from '../sdk/device-check.mjs';

export const routes = ['speaker','bluetooth'];
export const devices = ['unknown','iphone','samsung','simulator'];
export const reviews = ['unverified','pass','fail'];
export const protocol = 'voix-ollobu-routes/1';
const label = {speaker:'Haut-parleur',bluetooth:'Bluetooth'};
const known=(value,allowed)=>allowed.includes(value)?value:'other';

// Only the fixed French test configuration can support comparisons.
// Other voices are still measurable, but their names are never exported.
export function configuration(settings) {
  return {
    lang:known(settings.lang,['fr','en','zh']),
    voice:known(settings.voice,['ff_amelie','fm_theo','flite-slt']),
    style:known(settings.style,['neutral','calm','warm','lively']),
    regularSpeed:settings.speed===1,
    profile:known(settings.profile,['auto','calm','gentle','focused','bright'])
  };
}

function segment() {
  const meter=createDeviceCheck({summarizeCalls:true});
  const bins=new Map();
  let active=false, signature=null, changed=false, last=null, fallback=false;
  let provider='unseen', heard='unverified', routeChanged=false;
  function begin(settings) {
    const next=configuration(settings);
    if (!signature) signature=next;
    else if (JSON.stringify(signature)!==JSON.stringify(next)) changed=true;
    active=true;
    last=null;
    heard='unverified';
  }
  function handle(e) {
    if (!active) return;
    if (e.type==='ready') {
      const current=e.llm==='local' && e.stt==='whisper.cpp' && e.tts==='kitten'
        && e.mode==='call' && e.direct===false ? 'local' : 'other';
      if (provider!=='unseen' && provider!==current) changed=true;
      provider=current;
      if (e.voice!==signature.voice) changed=true;
    }
    if (e.type==='configured') changed=true;
    if (e.type==='notice' && e.key==='call.fallback') fallback=true;
    if (e.type==='route' && ['sink','output'].includes(e.source)) routeChanged=true;
    if ((e.type==='vad' && e.speaking) || ['ready','suspended','barge_in','error'].includes(e.type)) last=null;
    const onset=meter.handle(e);
    if (Number.isFinite(onset)) {
      last=Math.round(onset);
      const group=bins.get(last) || [last,0,0,0];
      group[1]++;
      bins.set(last,group);
    }
    if (e.type==='status' && e.state==='closed') active=false;
  }
  function vote(useful) {
    if (last===null || typeof useful!=='boolean') return false;
    bins.get(last)[useful?2:3]++;
    last=null;
    return true;
  }
  function listen(value) {
    if (reviews.includes(value) && bins.size>0) heard=value;
  }
  function report() {
    return {
      config:signature && {...signature}, provider, changed, routeChanged, fallback, heard,
      bins:Array.from(bins.values(),row=>[...row]).sort((a,b)=>a[0]-b[0]),
      observations:meter.report()
    };
  }
  function progress() {
    let voted=0, fastUseful=0;
    for (const [ms,,yes,no] of bins.values()) {
      voted+=yes+no;
      if (ms<800) fastUseful+=yes;
    }
    return {...meter.callSummary(),voted,fastUseful,canVote:last!==null,
      heard,needsReview:changed||routeChanged||fallback};
  }
  return {begin,handle,vote,listen,report,progress,frame:f=>{if(active)meter.frame(f)}};
}

export function createRouteReview() {
  let selected='',device='unknown',open=false;
  const samples={speaker:segment(),bluetooth:segment()};
  function select(key) {
    if (open || !['',...routes].includes(key)) return false;
    selected=key;
    return true;
  }
  function declare(key) {
    if (open || !devices.includes(key) || routes.some(r=>samples[r].report().config)) return false;
    device=key;
    return true;
  }
  function begin(mode,settings) {
    if (open || mode!=='call' || !selected) return;
    open=true;
    samples[selected].begin(settings);
  }
  function end() {
    if (open) samples[selected].handle({type:'status',state:'closed'});
    open=false;
  }
  function report() {
    return {
      schema:protocol, hardwareVerified:false, device,
      automated:globalThis.navigator?.webdriver===true,
      open, speaker:samples.speaker.report(), bluetooth:samples.bluetooth.report()
    };
  }
  return {
    select,declare,begin,end,report,
    handle(e) {
      if (!open) return;
      samples[selected].handle(e);
      if (e.type==='status' && e.state==='closed') open=false;
    },
    frame(f){if(open)samples[selected].frame(f)},
    progress:key=>samples[key].progress(),
    vote:useful=>selected ? samples[selected].vote(useful) : false,
    listen:value=>{if(selected)samples[selected].listen(value)}
  };
}

export function mountRouteReview($) {
  const route=$('routePath'), device=$('routeDevice'), heard=$('routeHeard');
  const save=$('routeSave'), yes=$('routeUseful'), no=$('routeWrong'), status=$('routeStatus');
  let review,active=false,started=false;
  function paint() {
    device.disabled=active||started;
    route.disabled=active;
    save.disabled=active||!started;
    const key=route.value;
    for (const path of routes) {
      const {count,voted,fastUseful}=review.progress(path);
      $('route-'+path).textContent=label[path]+' · '+count+' mesuré(s), '+voted+' noté(s), '+fastUseful+' utile(s) sous 800 ms';
    }
    const p=key && review.progress(key);
    yes.disabled=no.disabled=!p?.canVote;
    heard.disabled=!p?.count;
    heard.value=p?.heard || 'unverified';
    const guide=!key?'Choisis une sortie avant de démarrer un appel.':
      p.needsReview?'Sortie, réglage ou moteur modifié. Refaire la série à configuration constante.':
      p.canVote?'La première phrase était-elle utile ? Note ce tour avant de reparler.':
      p.pending?'Attends la fin du rendu.':
      p.count<10?'Encore '+(10-p.count)+' réponse(s) à mesurer sur cette sortie.':
      p.voted<p.count?'Certains tours restent sans note. Ils restent dans le bilan.':
      p.heard==='unverified'?'Indique si tu as entendu la voix sur cette sortie.':
      'Exporte le fichier après avoir essayé les deux sorties.';
    if ($('routeGuide').textContent!==guide) $('routeGuide').textContent=guide;
  }
  function reset() {
    review=createRouteReview();
    device.value='unknown';
    route.value='';
    active=started=false;
    $('routePanel').open=false;
    status.textContent='';
    paint();
  }
  device.onchange=()=>{review.declare(device.value);paint()};
  route.onchange=()=>{review.select(route.value);paint()};
  heard.onchange=()=>{review.listen(heard.value);paint()};
  yes.onclick=()=>{review.vote(true);paint()};
  no.onclick=()=>{review.vote(false);paint()};
  save.onclick=()=>{
    try {
      const data=review.report();
      const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'});
      const url=URL.createObjectURL(blob);
      const a=document.createElement('a');
      a.href=url;
      a.download='ollobu-sorties-'+data.device+'.json';
      document.body.append(a);
      try {a.click()}
      finally {a.remove();setTimeout(()=>URL.revokeObjectURL(url),5000)}
      status.textContent='Export demandé. Vérifie le fichier dans tes téléchargements.';
    } catch { status.textContent='Export indisponible sur ce navigateur.' }
  };
  reset();
  return {
    reset,
    begin(mode,settings) {
      active=true;
      if (mode==='call' && route.value) started=true;
      status.textContent='';
      review.begin(mode,settings);
      paint();
    },
    end(){active=false;review.end();paint()},
    frame:f=>review.frame(f),
    handle(e){
      review.handle(e);
      if (['vad','drained','ready','notice','status','configured','route','suspended','error','barge_in'].includes(e.type)) paint();
    }
  };
}
