// Presentation only. The host owns the art, emotion loops, credentials and dialogue.
const profiles = Object.freeze({
  calm:    {label:'Paisible', amplitude:.78, gaze:.38, period:5.7, blink:4.7, expression:'warm'},
  bright:  {label:'Enjoué', amplitude:1.15, gaze:.92, period:3.1, blink:3.2, expression:'curious'},
  focused: {label:'Concentré', amplitude:.95, gaze:.55, period:4.3, blink:4.1, expression:'focused'},
  gentle:  {label:'Bienveillant', amplitude:.88, gaze:.64, period:4.9, blink:3.7, expression:'warm'}
});

export const companionProfiles = Object.freeze(Object.entries(profiles)
  .map(([id,{label}])=>Object.freeze({id,label})));

const aperture = Object.freeze({rest:0, closed:0, teeth:.25, mid:.72, wide:1, round:.74,
  pucker:.39, bite:.21, tongue:.34});
const clamp = x => Math.max(0,Math.min(1,x));
const floor = .018;
const staleMs = 220;

// A phonetic cue is not an acoustic mouth measurement. Unknown and compound
// symbols fall back to energy, never to a guessed sequence of syllables.
export function phonemeHint(symbol) {
  if (typeof symbol !== 'string' || symbol.length>32) return null;
  const ipa = symbol.normalize('NFD').replace(/[ˈˌːˑ\u0300-\u036f]/gu,'');
  if (ipa==='tʃ' || ipa==='dʒ' || ipa==='ts' || ipa==='tɕ') return 'teeth';
  if (!ipa || [...ipa].length!==1) return null;
  for (const [letters,shape] of [
    ['bmp','closed'],['fvɱ','bite'],['θðlɫɾ','tongue'],['uoʊwyɥø','pucker'],
    ['ɔɒœɯ','round'],['aɑɐæ','wide'],['eɛəɜɚʌɤkgɡŋʁh','mid'],
    ['iɪjʝszʃʒʂʐɕʑntd','teeth']
  ]) if (letters.includes(ipa)) return shape;
  return null;
}

function stablePhase(id) {
  let n=0;
  for (const c of id) n=(n*43+c.codePointAt(0))%997;
  return n/997;
}

export function createCompanionDriver({botId, profile='auto', onFrame,
    reducedMotion=globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches===true,
    motion, visemes, now=()=>performance.now(), schedule=setTimeout, cancel=clearTimeout}) {
  if (typeof botId!=='string' || !botId || typeof onFrame!=='function') throw TypeError('Compagnon et rendu requis.');
  const phase=stablePhase(botId);
  const resolve=id=>{
    if (id==='auto') return companionProfiles[Math.floor(phase*companionProfiles.length)].id;
    if (!Object.hasOwn(profiles,id)) throw RangeError('Profil visuel inconnu.');
    return id;
  };
  let selected=resolve(profile);
  const sendLevel=motion?.begin(botId);
  const sendViseme=visemes?.begin(botId);
  let disposed=false, listening=false, muted=false, wasInterrupted=false;
  let active=null, latestTurn=-1, lastId=-1, lastPosition=-1, phone=null;
  let blockedThrough=-1, lastRenderedTurn=-1, paused=false;
  let timer, state='idle', frame=null, generation=0, mouth=0, lastSound=null;

  function emit(next,{level=0,viseme=null,evidence='none',contextTime=null}={}) {
    const p=profiles[selected];
    const t=contextTime??now()/1000;
    const speaking=next==='speaking' && level>floor;
    const speakingTime=speaking ? t : 0;
    const strength=clamp(Math.sqrt(Math.max(0,level-floor)/.23));
    const aim=speaking ? p.amplitude*strength*(viseme ? aperture[viseme] : .82) : 0;
    if (!speaking || aim===0) mouth=0;
    else {
      const dt=lastSound===null ? .035 : Math.max(0,Math.min(.12,t-lastSound));
      const tau=aim>mouth ? .023 : .058;
      mouth+= (clamp(aim)-mouth)*(1-Math.exp(-dt/tau));
    }
    lastSound=speaking?t:null;
    const focused=next==='thinking', attentive=next==='hearing'||next==='listening';
    const scale=reducedMotion?0:p.gaze;
    const angle=Math.PI*2*(speakingTime/p.period+phase);
    const gazeX=scale*(focused ? (phase>.5 ? .47 : -.47) : speaking ? .23*Math.sin(angle) : 0);
    const gazeY=scale*(focused ? -.41 : attentive ? -.06 :
      speaking ? .09*Math.cos(angle*.73)-.12*strength : 0);
    const blinkPhase=(speakingTime+phase*p.blink)%p.blink;
    const blink=(!reducedMotion && speaking && blinkPhase<.15) ? Math.sin(Math.PI*blinkPhase/.15) : 0;
    const expression=next==='interrupted' ? 'surprised' : focused ? 'focused' :
      next==='hearing' && selected==='bright' ? 'curious' : attentive ? 'attentive' :
      speaking ? p.expression : 'neutral';
    state=next;
    frame=Object.freeze({botId,profile:selected,state,expression,gazeX,gazeY,blink,
      mouthOpen:mouth,viseme:speaking?viseme:null,evidence:speaking?evidence:'none',level,contextTime,
      turn:active?.turn??null, id:active?.id??null});
    // Native channels accept only measured energy and the original validated track.
    // Approximate IPA hints are kept local to the optional preview renderer.
    deliver(sendLevel,level);
    deliver(sendViseme,frame.evidence==='acoustic' ? frame.viseme : null);
    deliver(onFrame,frame);
  }
  function deliver(fn,value) {
    try { fn?.(value); } catch (error) { globalThis.reportError?.(error); }
  }
  const rest=()=>listening&&!muted?'listening':'idle';
  function reset(next) {
    ++generation;
    cancel(timer);
    active=phone=null;
    lastPosition=-1;
    emit(next);
  }
  function arm(ms,next) {
    cancel(timer);
    const current=++generation;
    timer=schedule(()=>{
      if (!disposed && current===generation) reset(next());
    },ms);
    timer?.unref?.();
  }
  function handle(e) {
    if (disposed || !e || (e.botId!=null && e.botId!==botId)) return;
    if (e.type==='status' || e.type==='suspended' || e.type==='error') {
      listening=muted=wasInterrupted=false;
      paused=true;
      latestTurn=lastId=blockedThrough=lastRenderedTurn=-1;
      reset('idle');
      return;
    }
    if (e.type==='ready') { paused=false; return; }
    if (paused) return;
    if (Number.isSafeInteger(e.turn)) {
      if (e.turn<latestTurn) return;
      latestTurn=e.turn;
    }
    if (e.type==='muted') {
      muted=e.on===true;
      listening=false;
      reset('idle');
      return;
    }
    if (muted && !['rendered','level','phoneme','silence','played','drained'].includes(e.type)) return;
    if (e.type==='interrupted' || e.type==='barge_in') {
      wasInterrupted=true;
      if (e.type==='interrupted') listening=false;
      blockedThrough=lastRenderedTurn;
      reset('interrupted');
      arm(170,rest);
      return;
    }
    if (e.type==='listening') {
      listening=true;
      if (!active && state!=='hearing') reset('listening');
      return;
    }
    if (e.type==='vad') {
      if (!listening) return;
      wasInterrupted=false;
      reset(e.speaking?'hearing':'thinking');
      return;
    }
    if (e.type==='draft' || e.type==='drained' || e.type==='silence' ||
        (e.type==='notice' && e.key!=='call.fallback')) {
      if (state!=='interrupted' && state!=='hearing') reset(rest());
      return;
    }
    if (e.type==='rendered') {
      if (!Number.isSafeInteger(e.id) || e.id<=lastId || !Number.isFinite(e.contextTime) || e.contextTime<0) return;
      if (Number.isSafeInteger(e.turn)) {
        if (e.turn<=blockedThrough) return;
        lastRenderedTurn=e.turn;
      }
      wasInterrupted=false;
      lastId=e.id;
      active={id:e.id,turn:e.turn,origin:e.contextTime};
      phone=null;
      lastPosition=-1;
      arm(staleMs,rest);
      return;
    }
    if (!active || wasInterrupted || e.id!==active.id || e.turn!==active.turn ||
        !Number.isFinite(e.contextTime) || e.contextTime<active.origin) return;
    if (e.type==='phoneme') {
      const shape=phonemeHint(e.phoneme);
      phone=shape ? {shape,at:e.contextTime} : null;
      return;
    }
    if (e.type!=='level' || e.source!=='output' || !Number.isFinite(e.level) ||
        e.level<0 || e.level>1 || e.contextTime<lastPosition) return;
    lastPosition=e.contextTime;
    if (e.renderAgeMs>staleMs) {
      phone=null;
      if (state==='speaking') emit(rest());
      return;
    }
    const measured=typeof e.viseme==='string' && Object.hasOwn(aperture,e.viseme) ? e.viseme : null;
    const end=Number.isFinite(e.contextEndTime) ? e.contextEndTime : e.contextTime;
    const hinted=phone && phone.at<=end && end-phone.at<=.18 ? phone.shape : null;
    emit(e.level>floor?'speaking':rest(),{
      level:e.level, contextTime:e.contextTime, viseme:measured||hinted,
      evidence:measured?'acoustic':hinted?'phoneme':'energy'
    });
    arm(staleMs-Math.max(0,e.renderAgeMs||0),rest);
  }
  function setProfile(id) {
    if (disposed) return;
    selected=resolve(id);
    emit(state,frame??{});
  }
  function dispose() {
    if (disposed) return;
    disposed=true;
    reset('idle');
  }
  emit('idle');
  return {handle,setProfile,dispose,current:()=>frame};
}
