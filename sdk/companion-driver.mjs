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
const widths=Object.freeze({round:.58,pucker:.44,wide:1.28,teeth:1,bite:.88,tongue:.86,mid:.91});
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

// Reduce the assistant's rendered sentence to a stage direction immediately.
// Never retain text, inspect user input or derive phoneme timing from words.
function gestureFor(text) {
  if (typeof text!=='string' || text.length>1000) return null;
  const line=text.toLowerCase().replace(/’/g,"'").replace(/[ "»”’）)]+$/u,'');
  if (/(?:^|\s)(je comprends|pas de souci|prends ton temps|on a le temps|je suis désolée?|take your time|no rush|i understand|i'm sorry|no worries)(?=[^\p{L}]|$)|别担心|慢慢来|不着急|我理解/u.test(line)) return 'reassure';
  if (/[?？]$/u.test(line)) return 'question';
  if (/[!！]$/u.test(line) &&
      /(?:^|\s)(bravo|super|génial|félicitations|excellente nouvelle|bien joué|well done|congratulations|great news|wonderful|excellent)(?=[^\p{L}]|$)|太好了|恭喜|真棒/u.test(line)) return 'celebrate';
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
  let hold=null, accent=0, previousStrength=0, lipWidth=1;
  let timer, state='idle', frame=null, generation=0, mouth=0, lastSound=null;

  function emit(next,{level=0,viseme=null,evidence='none',contextTime=null,predicted=false}={}) {
    const p=profiles[selected];
    const t=contextTime??now()/1000;
    const speaking=next==='speaking' && level>floor;
    const speakingTime=speaking ? t : 0;
    const strength=clamp(Math.sqrt(Math.max(0,level-floor)/.23));
    const dt=lastSound===null ? .035 : Math.max(0,Math.min(.12,t-lastSound));
    // Attack follows a rise in actual output energy. Decay uses AudioContext
    // time, independent of the UI frame rate. Silence always closes the jaw.
    const beat=lastSound===null ? 0 : clamp(1.7*(strength-previousStrength));
    accent=speaking && !reducedMotion ? Math.max(beat,accent*Math.exp(-dt/.105)) : 0;
    previousStrength=strength;
    const gesture=speaking ? active?.gesture??null : null;
    const smile=gesture==='celebrate' ? .66+.31*accent : gesture==='reassure' ? .25 : 0;
    const browLift=speaking && !reducedMotion ? clamp((gesture==='question' ? .43 : .07)+.48*accent) : 0;
    const aim=speaking ? p.amplitude*strength*(viseme ? aperture[viseme] : .82+.09*accent) : 0;
    if (!speaking || aim===0) mouth=0;
    else {
      const tau=aim>mouth ? .023 : .058;
      mouth+= (clamp(aim)-mouth)*(1-Math.exp(-dt/tau));
    }
    // Width follows the same rendered clock as the jaw, independently of
    // screen refresh. Occlusion, pause and silence reset both immediately.
    const width=widths[viseme]??1;
    lipWidth=!mouth ? 1 : reducedMotion ? width :
      lipWidth+(width-lipWidth)*(1-Math.exp(-dt/.031));
    lastSound=speaking?t:null;
    const focused=next==='thinking', attentive=next==='hearing'||next==='listening';
    const scale=reducedMotion?0:p.gaze;
    const angle=Math.PI*2*(speakingTime/p.period+phase);
    const gazeX=scale*(focused ? (phase>.5 ? .47 : -.47) : speaking ? .23*Math.sin(angle) : 0);
    const gazeY=scale*(focused ? -.41 : attentive ? -.06 :
      speaking ? .09*Math.cos(angle*.73)-.12*strength-.19*browLift : 0);
    const blinkPhase=(speakingTime+phase*p.blink)%p.blink;
    const blink=(!reducedMotion && speaking && blinkPhase<.15) ? Math.sin(Math.PI*blinkPhase/.15) : 0;
    const expression=next==='interrupted' ? 'surprised' : focused ? 'focused' :
      next==='hearing' && selected==='bright' ? 'curious' : attentive ? 'attentive' :
      gesture==='question' ? 'curious' : gesture==='reassure' || gesture==='celebrate' ? 'warm' :
      speaking ? p.expression : 'neutral';
    state=next;
    frame=Object.freeze({botId,profile:selected,state,expression,gazeX,gazeY,blink,gesture,accent,smile,browLift,
      mouthOpen:mouth,lipWidth,predicted:speaking&&evidence==='phoneme'&&predicted,viseme:speaking?viseme:null,evidence:speaking?evidence:'none',level,contextTime,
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
    active=phone=hold=null;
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
    if (muted && !['rendered','level','phoneme','silence','played','drained','playbackPaused','playbackResumed'].includes(e.type)) return;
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
    if (e.type==='playbackPaused' || e.type==='playbackResumed') {
      if (!Number.isSafeInteger(e.id) || !Number.isFinite(e.contextTime) || e.contextTime<0 ||
          e.contextTime<lastPosition || e.id<lastId || wasInterrupted) return;
      if (e.type==='playbackPaused') {
        // A tentative overlap freezes the worklet cursor. Keep the fragment
        // so a false alarm can resume without a second rendered event.
        hold={id:e.id,turn:e.turn,at:e.contextTime};
        ++generation;
        cancel(timer);
        phone=null;
        emit(rest(),{contextTime:e.contextTime});
      } else if (hold && e.id===hold.id && e.turn===hold.turn && e.contextTime>=hold.at) {
        hold=null;
        lastPosition=e.contextTime;
        arm(staleMs,rest);
      }
      return;
    }
    if (hold) return;
    if (e.type==='rendered') {
      if (!Number.isSafeInteger(e.id) || e.id<=lastId || !Number.isFinite(e.contextTime) || e.contextTime<0) return;
      if (Number.isSafeInteger(e.turn)) {
        if (e.turn<=blockedThrough) return;
        lastRenderedTurn=e.turn;
      }
      wasInterrupted=false;
      lastId=e.id;
      const sameTurn=active && active.turn===e.turn;
      if (!sameTurn) { lastSound=null; mouth=accent=previousStrength=0; lipWidth=1; }
      const gesture=e.text==='' && sameTurn ? active.gesture : gestureFor(e.text);
      active={id:e.id,turn:e.turn,origin:e.contextTime,gesture};
      phone=null;
      lastPosition=-1;
      arm(staleMs,rest);
      return;
    }
    if (!active || active.played || wasInterrupted || e.id!==active.id || e.turn!==active.turn ||
        !Number.isFinite(e.contextTime) || e.contextTime<active.origin) return;
    if (e.type==='played') {
      if (e.contextTime<lastPosition) return;
      // Seal this fragment against late frames. Keep the last pose across
      // adjacent WAVs until new output, a real silence or the stale timer.
      active.played=true;
      phone=null;
      if (e.queueEmpty===true) reset(rest());
      return;
    }
    if (e.type==='phoneme') {
      if (e.predicted) return; // bounded by the current rendered block below
      if (e.contextTime<lastPosition || (phone && e.contextTime<phone.at)) return;
      const shape=phonemeHint(e.phoneme);
      phone=shape ? {shape,at:e.contextTime} : null;
      return;
    }
    if (e.type!=='level' || e.source!=='output' || !Number.isFinite(e.level) ||
        e.level<0 || e.level>1 || e.contextTime<lastPosition) return;
    lastPosition=e.contextTime;
    if (e.renderAgeMs!=null && (!Number.isFinite(e.renderAgeMs) || e.renderAgeMs<0 || e.renderAgeMs>=staleMs)) {
      phone=null;
      if (state==='speaking') emit(rest());
      return;
    }
    const measured=typeof e.viseme==='string' && Object.hasOwn(aperture,e.viseme) ? e.viseme : null;
    const end=Number.isFinite(e.contextEndTime) ? e.contextEndTime : e.contextTime;
    if (e.level<=floor && phone && phone.at<=end) phone=null;
    const hinted=phone && phone.at<=end && end-phone.at<=.18 ? phone.shape : null;
    const predicted=phonemeHint(e.predictedPhone);
    emit(e.level>floor?'speaking':rest(),{
      level:e.level, contextTime:e.contextTime, viseme:measured||hinted||predicted,
      predicted:!measured&&!hinted&&!!predicted,
      evidence:measured?'acoustic':hinted||predicted?'phoneme':'energy'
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
