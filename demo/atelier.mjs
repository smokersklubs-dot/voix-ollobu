import { readReport, MAX_REPORT_BYTES } from './atelier-report.mjs';
import { readGpuReport } from './atelier-gpu.mjs';

const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const portable = document.documentElement.dataset.edition === 'portable';
const restricted = new URLSearchParams(location.search).get('noMic') === '1';
const {clips, bench: reference, dialogue, quality, series, performance: trial, tuning, replays, v21} = JSON.parse($('dataset').textContent);
const lang = {fr:'Français', en:'Anglais', zh:'Mandarin'};
const model = clip => clip.provider === 'kitten' ? 'Kitten Pico' : 'Kokoro';
const fmt = value => value == null ? '—' : Math.round(value).toLocaleString('fr-FR');
const seconds = t => '0:' + String(Math.floor(t)).padStart(2,'0');
const el = (tag, cls, label) => {
  const part = document.createElement(tag);
  if (cls) part.className = cls;
  if (label != null) part.textContent = label;
  return part;
};
const drawings = {
  wave:'M2 10v4m4-8v12m4-16v20m4-15v10m4-13v16m4-10v4',
  flip:'M3 7h17m-4-4 4 4-4 4m5 6H4m4-4-4 4 4 4',
  phone:'M6 3H4a2 2 0 0 0-2 2c1 9 8 16 17 17a2 2 0 0 0 2-2v-3a2 2 0 0 0-1.6-2l-3.1-.7a2 2 0 0 0-2 .6l-1.4 1.4a15 15 0 0 1-5.3-5.4L9 9.5a2 2 0 0 0 .6-2L8.7 4.4A2 2 0 0 0 6 3Z',
  chart:'M4 20v-6m5 6V7m5 13V4m5 16V9',
  layers:'m12 3 10 5-10 5L2 8l10-5ZM2 12l10 5 10-5M2 16l10 5 10-5',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4.3 2.7Q12 12 12 14m0 3h.01',
  laptop:'M4 16V6q0-2 2-2h12q2 0 2 2v10M2 16h20l-1 3H3l-1-3Z',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  down:'m6 9 6 6 6-6',right:'M5 12h14m-6-6 6 6-6 6',
  play:'M7 4.8Q7 3 8.7 4L20 11q1.6 1 0 2L8.7 20Q7 21 7 19Z',
  pause:'M6 5h4v14H6zM14 5h4v14h-4z',
  check:'m5 12 4 4L19 6',
  volume:'M3 9h4l5-4v14l-5-4H3ZM16 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
  muted:'M3 9h4l5-4v14l-5-4H3Zm13 1 5 5m0-5-5 5',
  mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0ZM5 11v1a7 7 0 0 0 14 0v-1m-7 8v3',
  stop:'M5 5h14v14H5Z',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v6m0-10h.01',
  close:'m6 6 12 12M18 6 6 18',external:'M14 3h7v7m0-7L10 14M9 5H4v15h15v-5',
  import:'M12 16V3m-5 5 5-5 5 5M4 14v6h16v-6',
  download:'M12 15V2m-5 8 5 5 5-5M4 15v5h16v-5'
};
function icon(name, node=el('i')) {
  const fill = ['play','pause','stop'].includes(name);
  node.setAttribute('aria-hidden','true');
  node.innerHTML = '<svg viewBox="0 0 24 24" fill="'+(fill?'currentColor':'none')+'" stroke="currentColor" stroke-width="'+(fill?1:1.75)+'" stroke-linecap="round" stroke-linejoin="round"><path d="'+drawings[name]+'"/></svg>';
  return node;
}
all('[data-icon]').forEach(i => icon(i.dataset.icon,i));
function issue(message='') {
  $('error').textContent = message;
  $('error').hidden = !message;
}
const themes = [
  ['#20125d','#6750ec','#bea9ff','#a2f6ff','#5342c6'],
  ['#081f4d','#1059af','#44dce1','#90f4c5','#03677b'],
  ['#862648','#fd7668','#ffd5a1','#ffa8ce','#b53760'],
  ['#322168','#8f4acf','#f7a3dd','#e8d0ff','#7a39c2']
];
// A procedural marbled sphere identifies each voice, independent of any person.
function sphere(index) {
  const c = el('canvas','sphere');
  c.width = c.height = 144;
  c.setAttribute('aria-hidden','true');
  const g = c.getContext('2d'), palette=themes[index];
  const colors = palette.map(hex => [1,3,5].map(k=>parseInt(hex.slice(k,k+2),16)));
  const pixels=g.createImageData(144,144), d=pixels.data;
  for(let y=0;y<144;y++) for(let x=0;x<144;x++) {
    const u=(x-72)/72, v=(y-72)/72, z=Math.sqrt(Math.max(0,1-u*u-v*v));
    const a=2*u+1.6*z+index, b=2.2*v-1.3*z;
    const t=(Math.sin(2*a+Math.cos(1.7*b)+index)+Math.sin(2.4*b+1.34*Math.sin(1.8*a))+2)*.98;
    const k=Math.floor(t), f=t-k, p=(y*144+x)*4;
    const light=Math.pow(Math.max(0,-u*.48-v*.6+z*.63),11)*69;
    for(let i=0;i<3;i++) d[p+i]=(colors[k][i]*(1-f)+colors[k+1][i]*f)*(.66+.39*z-.18*v)+light;
    d[p+3]=255;
  }
  g.putImageData(pixels,0,0);
  return c;
}
function canvas(id) {
  const c=$(id), w=c.clientWidth, h=c.clientHeight;
  if(!w||!h) return null;
  const scale=Math.min(2,window.devicePixelRatio || 1);
  if (c.width!==Math.round(w*scale)||c.height!==Math.round(h*scale)) {
    c.width=Math.round(w*scale); c.height=Math.round(h*scale);
  }
  const g=c.getContext('2d');
  g.setTransform(scale,0,0,scale,0,0);
  g.clearRect(0,0,w,h);
  return {g,w,h};
}
const hues=[['#42eacf','#66dafa','#8582ff','#bb81ff'],['#31aaff','#32f7dc','#479bee','#83e7ff'],['#fd9072','#ff7ba6','#b094ff','#fbbb91'],['#aa87f7','#ff95dc','#b794ff','#6965f4']];
function silk(phase=0, energy=0) {
  const dim=canvas('silk'); if(!dim) return;
  const {g,w,h}=dim, palette=hues[chosen];
  const gradient=g.createLinearGradient(0,0,w,0);
  palette.forEach((v,i)=>gradient.addColorStop(i/3,v));
  g.globalCompositeOperation='lighter';
  for(let r=0;r<3;r++) {
    const count=r===0 ? 53:32;
    for(let n=0;n<count;n++) {
      const t=n/(count-1), f=t-.5;
      g.beginPath();
      for(let x=0;x<=w+3;x+=2.6) {
        const a=x/w, b=2*Math.PI*a, pulse=1+energy*.24;
        const env=.36+.64*Math.sin(Math.PI*a);
        const mid=Math.sin(b*1.63+phase+r*.61+f*2.7)*.208 + Math.sin(b*2.96-phase*.4+r*.54+f*1.2)*.088;
        const ripple=Math.cos(b*2.05+phase*.6-r*.53+f)*.08;
        const y=h*(.51+env*pulse*(mid+ripple+f*(.36*Math.cos(b+phase+.53*r)))+(.5-r)*.017);
        if (!x) g.moveTo(x,y); else g.lineTo(x,y);
      }
      g.strokeStyle=gradient;
      g.lineWidth=n===0||n===count-1?1.18:.78;
      g.globalAlpha=(r===0 ? .34 : .145)*(.55+.45*Math.cos(Math.PI*f));
      g.stroke();
      if(n===0||n===count-1) {
        g.globalAlpha=.037;g.lineWidth=11;g.stroke();
        g.globalAlpha=.016;g.lineWidth=28;g.stroke();
      }
    }
  }
  g.globalAlpha=1;
  g.globalCompositeOperation='source-over';
}

let chosen=0, currentView='home', queue=[], playIndex=null, serial=0, frame;
let player = new Audio();
const buffers = clips.map(c=>Uint8Array.from(atob(c.audio),ch=>ch.charCodeAt(0)));
const urls = buffers.map(raw=>URL.createObjectURL(new Blob([raw],{type:'audio/wav'})));
const levels = buffers.map(raw=>{
  const pcm=new DataView(raw.buffer,44), blocks=[];
  for(let i=0;i<pcm.byteLength;i+=480){
    let sq=0;
    for(let j=i;j<Math.min(pcm.byteLength,i+480);j+=2) sq+=(pcm.getInt16(j,true)/32768)**2;
    blocks.push(Math.sqrt(sq/240));
  }
  return blocks;
});
function progress() {
  const duration=clips[chosen].durationMs/1000;
  const position=playIndex===chosen ? player.currentTime : Number($('seek').value)*duration/1000;
  const fraction=Math.min(1,position/duration);
  $('elapsed').textContent=seconds(position);
  $('duration').textContent=seconds(Math.ceil(duration));
  $('seek').value=String(Math.round(fraction*1000));
  $('seek').setAttribute('aria-valuetext',position.toFixed(1)+' secondes sur '+duration.toFixed(1));
  const dim=canvas('peaks'); if(!dim) return;
  const {g,w,h}=dim, bars=Math.floor(w/4), data=levels[chosen], peak=Math.max(...data);
  for(let i=0;i<bars;i++){
    const height=3+(h-6)*Math.pow(data[Math.floor(i*data.length/bars)]/peak,.75);
    g.fillStyle=i/bars<=fraction?'#97eedb':'#9a9fc3';
    g.fillRect(i*4,(h-height)*.5,2,height);
  }
}
function redraw(){ if(currentView==='home'){silk();progress();} }
function transport(){
  const on=playIndex!==null && !player.paused;
  document.querySelector('.player').classList.toggle('on',on && currentView==='home');
  $('play').replaceChildren(icon(on?'pause':'play'));
  $('play').setAttribute('aria-label',on?'Mettre en pause':'Lire l’extrait');
  for(const [i,b] of all('[data-ab]').entries()) {
    const selected=on && playIndex===picks[i];
    b.replaceChildren(icon(selected?'stop':'play'),selected ? 'Arrêter' : 'Écouter '+(i?'B':'A'));
  }
  $('both').querySelector('span').textContent=on?'Arrêter':'Écouter A puis B';
  icon(on?'stop':'play',$('both').querySelector('i'));
}
function halt() {
  ++serial; cancelAnimationFrame(frame);
  stopSample('replay');
  stopSample('emotion');
  player.pause();
  playIndex=null; queue=[];
  $('seek').value=0;
  $('playerState').textContent='Extrait de référence';
  $('abStatus').textContent='';
  transport();redraw();
}
let lastFrame=0;
const staticArt = matchMedia('(prefers-reduced-motion: reduce)');
function animate(t) {
  if(player.paused||playIndex===null||currentView!=='home')return;
  frame=requestAnimationFrame(animate);
  if(t-lastFrame<46)return;
  lastFrame=t;
  progress();
  const level=levels[chosen][Math.floor(player.currentTime*100)]||0;
  if(!staticArt.matches) silk(player.currentTime*1.85,Math.min(1,level*8));
}
function playClip(i, pos=0, next=[]) {
  stopMic();halt();issue();
  const id=serial, item=clips[i];
  queue=next;
  playIndex=i;
  // A fresh element fences delayed events from an interrupted clip.
  const a=player=new Audio(urls[i]);
  a.muted=muted;
  a.playbackRate=Number($('speed').value);
  if(pos) a.currentTime=pos;
  function failed(){
    if(id!==serial)return;
    halt();issue('Impossible de lire cet extrait. Ouvre l’atelier dans un navigateur autorisant le son.');
  }
  a.onerror=failed;
  a.onplaying=()=>{
    if(id!==serial)return;
    $('playerState').textContent='Lecture en cours';
    $('abStatus').textContent='Lecture de '+item.name;
    transport();cancelAnimationFrame(frame);frame=requestAnimationFrame(animate);
  };
  a.onended=()=>{
    if(id!==serial)return;
    if(queue.length) return playClip(queue[0],0,queue.slice(1));
    halt();
    $('playerState').textContent='Extrait lu';
    $('abStatus').textContent='Fin de la lecture de '+item.name+'.';
  };
  a.play().catch(failed);
  transport();
}
function selectVoice(i){
  halt();issue();
  chosen=i;
  const c=clips[i];
  $('voiceName').textContent=c.name;
  $('voiceLang').textContent=lang[c.lang]+' · '+model(c);
  $('quote').textContent='« '+c.text+' »';
  $('quote').lang=c.lang;
  $('liveVoice').value=c.voiceId;
  all('#voices button').forEach((b,j)=>{
    b.setAttribute('aria-pressed',String(i===j));
    b.replaceChildren(sphere(j),caption(j),icon(i===j?'check':'play'));
  });
  redraw();
}
function caption(i){
  const c=clips[i], wrap=el('span','caption');
  wrap.append(el('b','',c.name),el('small','',lang[c.lang]+' · '+model(c)));
  return wrap;
}
let muted=false;
$('volume').onclick=()=>{
  player.muted=muted=!muted;
  $('volume').replaceChildren(icon(muted?'muted':'volume'));
  $('volume').setAttribute('aria-label',muted?'Réactiver le son':'Couper le son');
};
$('play').onclick=()=>{
  if(playIndex===chosen&&!player.paused) {
    player.pause();cancelAnimationFrame(frame);transport();progress();
    $('playerState').textContent='En pause';
  } else playClip(chosen,Number($('seek').value)*clips[chosen].durationMs/1e6);
};
$('seek').oninput=()=>{
  if(playIndex===chosen) player.currentTime=Number($('seek').value)*clips[chosen].durationMs/1e6;
  progress();
};
$('speed').onchange=()=>{
  player.playbackRate=Number($('speed').value);
  $('abSpeed').textContent='Débit '+$('speed').selectedOptions[0].textContent;
};
$('nbVoices').textContent=clips.length;
clips.forEach((c,i)=>{
  const b=el('button','voice');
  b.setAttribute('aria-label','Écouter '+c.name+' en '+lang[c.lang].toLowerCase());
  b.onclick=()=>{
    if(chosen===i&&playIndex===i&&!player.paused){halt();return;}
    selectVoice(i);playClip(i);
  };
  $('voices').append(b);
  $('liveVoice').add(new Option(c.name+' · '+lang[c.lang],c.voiceId));
});
const picks=[0,1];
function drawPair(){
  $('ab').replaceChildren();
  picks.forEach((idx,i)=>{
    const card=el('article','panel'), line=el('div','line');
    line.append(sphere(idx),el('span','badge',model(clips[idx])));
    const label=el('label','','Voix '+(i?'B':'A')), select=el('select');
    clips.forEach(c=>select.add(new Option(c.name+' · '+lang[c.lang],c.voiceId)));
    select.selectedIndex=idx;
    select.onchange=()=>{
      halt();
      if(select.selectedIndex===picks[1-i]) picks[1-i]=idx;
      picks[i]=select.selectedIndex;drawPair();
      all('#ab select')[i].focus();
    };
    label.append(select);
    const buttons=el('div','btns'), listen=el('button','solid'), choose=el('button','outline','Choisir');
    listen.dataset.ab=i;
    listen.onclick=()=>playIndex===idx?halt():playClip(idx);
    choose.onclick=()=>{selectVoice(idx);navigate('home');};
    buttons.append(listen,choose);
    const quote=el('p','','« '+clips[idx].text+' »');quote.lang=clips[idx].lang;
    card.append(line,label,quote,buttons);
    $('ab').append(card);
  });
  transport();
}
$('swap').onclick=()=>{halt();picks.reverse();drawPair();};
$('both').onclick=()=>playIndex===null?playClip(picks[0],0,[picks[1]]):halt();


// Short-lived local level meter. Never create a recorder or connect a destination.
let micRun=null;
const meter=Array.from({length:34},()=>el('b'));
$('meter').append(...meter);
function stopMic(label='Micro fermé') {
  const instance=micRun;micRun=null;
  if(instance){
    clearTimeout(instance.timer);cancelAnimationFrame(instance.frame);
    instance.stream?.getTracks().forEach(t=>t.stop());
    instance.context?.close().catch(()=>{});
  }
  $('micState').textContent=label;
  $('db').textContent='— dBFS';
  $('testMic').setAttribute('aria-pressed','false');
  $('testMic').replaceChildren(icon('mic'),'Tester le micro');
  for(const s of meter)s.className='';
}
async function testMic(){
  if(micRun){stopMic();return;}
  halt();issue();
  if(restricted || !navigator.mediaDevices?.getUserMedia || !window.AudioContext) {
    stopMic(restricted?'Micro désactivé sur ce lien':'Micro indisponible dans ce navigateur');
    return;
  }
  const run=micRun={};
  $('testMic').replaceChildren(icon('stop'),'Arrêter le test');
  $('testMic').setAttribute('aria-pressed','true');
  $('micState').textContent='Autorisation demandée…';
  run.timer=setTimeout(()=>{if(micRun===run)stopMic('Demande expirée');},30000);
  try{
    run.context=new AudioContext();
    const [stream]=await Promise.all([
      navigator.mediaDevices.getUserMedia({audio:true}).then(s=>{
        if(micRun!==run)s.getTracks().forEach(t=>t.stop());
        else run.stream=s;
        return s;
      }),
      run.context.resume()
    ]);
    if(micRun!==run)return;
    const source=run.context.createMediaStreamSource(stream), analyser=run.context.createAnalyser();
    analyser.fftSize=1024;
    source.connect(analyser);
    clearTimeout(run.timer);
    run.timer=setTimeout(()=>{if(micRun===run)stopMic('Test arrêté · micro fermé');},20000);
    $('micState').textContent='Micro ouvert · en attente de son';
    stream.getAudioTracks()[0].onended=()=>{if(micRun===run)stopMic('Micro déconnecté');};
    const values=new Float32Array(analyser.fftSize);
    let at=0, confirmed=false;
    const update=t=>{
      if(micRun!==run)return;
      run.frame=requestAnimationFrame(update);
      if(t-at<66)return;
      at=t;
      analyser.getFloatTimeDomainData(values);
      let energy=0;
      for(const sample of values)energy+=sample*sample;
      const db=10*Math.log10(energy/values.length);
      if(!confirmed && energy>0){confirmed=true;$('micState').textContent='Signal reçu · test local';}
      $('db').textContent=(Number.isFinite(db)?Math.round(db):'−∞')+' dBFS';
      meter.forEach((s,i)=>s.className=(db+60)/60>i/meter.length?(i>=30?'hot':'lit'):'');
    };
    run.frame=requestAnimationFrame(update);
  }catch(e){
    if(micRun===run)stopMic(e.name==='NotAllowedError'?'Accès micro refusé':e.name==='NotFoundError'?'Aucun micro détecté':'Ouverture du micro impossible');
  }
}
$('testMic').onclick=testMic;

const referenceReport=readReport(JSON.stringify(reference));
const delayText = n => n == null ? '—' : n.toLocaleString('fr-FR')+' ms';
const fraction = (n,total) => total ? n+' / '+total : '—';
const modelNames = {
  'qwen3:0.6b':'Qwen3 0,6B',
  'qwen3:1.7b':'Qwen3 1,7B',
  'qwen3:4b-instruct':'Qwen3 4B Instruct'
};
const deviceLabel = row => row.fallback ? 'Repli sur CPU' : row.backend === 'cuda' ? 'GPU · CUDA' : 'CPU';
function setPlayback(button, active) {
  button.setAttribute('aria-pressed',String(active));
  const symbol=icon(active?'stop':'play');
  if (button.dataset.take) button.firstElementChild.replaceWith(symbol);
  else button.replaceChildren(symbol,active?'Arrêter':'Écouter');
}

function stopSample(channel, status='') {
  const audio=$(channel+'Audio');
  if (audio.hasAttribute('src')) {
    audio.onplaying=audio.onended=audio.onerror=null;
    audio.pause();
    audio.removeAttribute('src');
    audio.load();
  }
  const selector=channel==='emotion'?'[data-take]':'.replayPlay';
  for (const button of all(selector+'[aria-pressed=true]')) setPlayback(button,false);
  $(channel+'Status').textContent=status;
}

function listen(button, label, wav, onComplete) {
  const active=button.getAttribute('aria-pressed')==='true';
  halt();
  if (active) return;
  // Replace the player so queued media events cannot affect a new comparison.
  const channel=button.dataset.take?'emotion':'replay';
  const audio=el('audio'), id=serial, status=$(channel+'Status');
  audio.hidden=true;
  audio.id=channel+'Audio';
  $(audio.id).replaceWith(audio);
  setPlayback(button,true);
  status.textContent='Préparation de la lecture…';
  audio.onplaying=()=>{
    if (id===serial) status.textContent='Lecture en cours · '+label;
  };
  audio.onended=()=>{
    if (id!==serial) return;
    stopSample(channel,'Lecture terminée · '+label);
    onComplete?.();
  };
  function failed() {
    if (id===serial) stopSample(channel,'Lecture impossible dans ce navigateur.');
  }
  audio.onerror=failed;
  audio.src='data:audio/wav;base64,'+wav;
  audio.play().catch(failed);
}

if (replays?.length) {
  const verdicts={
    correct:'Réponse juste',late:'Information tardive',wrong:'Erreur',
    failed:'Échec',incomplete:'Incomplète',clarification:'Précision demandée'
  };
  const select=$('replaySelect');
  $('replayLab').hidden=$('replayLink').hidden=false;
  for (const [i,row] of replays.entries()) {
    select.add(new Option((i+1)+' · '+row.question,String(i)));
  }
  function displayQuestion() {
    halt();
    const row=replays[select.selectedIndex];
    $('replayQuestion').textContent=row.question;
    const edition=row.variants.some(r=>r.profile==='candidat')?'V21':'V20';
    $('replayVoice').textContent=edition+' · '+clips.find(c=>c.voiceId===row.voice).name;
    $('replayCards').replaceChildren();
    for (const record of row.variants) {
      const card=el('section','replayCard'), heading=el('div','line');
      card.dataset.profile=record.profile;
      const label=record.profile==='temoin'?'Témoin':record.profile==='candidat'?'V21':'Réponse directe';
      heading.append(el('h3','',label),el('span','badge '+(record.verdict==='correct'?'ok':'wip'),verdicts[record.verdict]));
      const stats=el('dl');
      for (const [name,key] of [['Transcription','sttMs'],['Réponse','replyMs'],['Premier son','onsetMs']]) {
        const pair=el('div');
        pair.append(el('dt','',name),el('dd',key==='onsetMs'?'replayOnset':'',delayText(record[key])));
        stats.append(pair);
      }
      const button=el('button','replayPlay '+(record.profile==='temoin'?'outline':'solid'));
      button.disabled=!record.audio;
      button.setAttribute('aria-pressed','false');
      button.setAttribute('aria-label','Lecture de la réponse · '+label);
      if (record.audio) {
        button.append(icon('play'),'Écouter');
        button.onclick=()=>listen(button,label,record.audio);
      } else button.textContent='Audio indisponible';
      card.append(heading,el('small','','Transcription entendue'),
        el('div','replayHeard',record.recognized||'—'),el('small','','Réponse'),
        el('div','replayAnswer',record.answer||'—'),stats,button);
      $('replayCards').append(card);
    }
  }
  select.onchange=displayQuestion;
  displayQuestion();
}
if (v21?.profiles?.length) {
  $('v21Link').hidden=$('v21Lab').hidden=false;
  if (typeof v21.require95Met==='boolean') {
    $('v21Conclusion').hidden=false;
    $('v21Conclusion').textContent=modelNames[v21.modelId]+' · '+deviceLabel(v21)+' · '+
      (v21.require95Met?'Objectif global atteint sur le banc.':'Objectif global non atteint.')+
      ' Les deux groupes doivent atteindre 95 %, sans échec ni détournement des questions confiées à Qwen.';
  }
  function showV21(scope) {
    $('v21All').setAttribute('aria-pressed',String(scope==='all'));
    $('v21Qwen').setAttribute('aria-pressed',String(scope==='llm'));
    $('v21Info').textContent=scope==='llm'?
      'Uniquement les tours confiés à Qwen. Leur nombre peut varier entre les deux profils.' :
      'Tous les tours comptent, y compris les outils, les demandes de précision et les échecs.';
    $('v21Cards').replaceChildren();
    for (const profile of v21.profiles) {
      const group=profile[scope], n=group.attempts, useful=group.usefulBelow800;
      const rate=n ? 100*useful/n : 0;
      const card=el('section','v21Card'), bar=el('div','qualityBar'), fill=el('div');
      card.dataset.profile=profile.name;
      fill.style.width=rate+'%';
      bar.setAttribute('aria-hidden','true');
      bar.append(fill);
      const target=Math.ceil(95*n/100);
      card.append(el('h3','',profile.name),
        el('strong','',n ? rate.toLocaleString('fr-FR',{maximumFractionDigits:1})+' %' : '—'),
        el('div','',n ? fraction(useful,n)+' utiles sous 800 ms' : 'Aucun tour'),
        bar,
        el('b','',!n?'Non mesuré':useful>=target?'Objectif atteint ici':'Objectif · '+fraction(target,n)));
      const stats=el('dl');
      for (const [label,value] of [['Justes',fraction(group.correct,n)],
        ['Médiane',delayText(group.p50Ms)],['P95',delayText(group.p95Ms)]]) {
        stats.append(el('dt','',label),el('dd','',value));
      }
      card.append(stats);
      $('v21Cards').append(card);
    }
  }
  $('v21All').onclick=()=>showV21('all');
  $('v21Qwen').onclick=()=>showV21('llm');
  showV21('all');

  const takes=(v21.emotions||[]).filter(pair=>pair.neutral&&pair.expressive);
  if (takes.length) {
    $('emotionLab').hidden=$('emotionJump').hidden=false;
    $('v21Label').textContent='Conversation et émotions';
    $('emotionJump').onclick=()=>{
      $('emotionTitle').focus({preventScroll:true});
      $('emotionLab').scrollIntoView();
    };
    const voice=$('emotionVoice'), style=$('emotionStyle');
    const names={ff_amelie:'Amélie',fm_theo:'Théo'};
    const styles={warm:'Chaleur',calm:'Calme',lively:'Enthousiasme',neutral:'Neutre',
      'context-lively':'Encouragement','context-calm':'Inquiétude',
      'context-warm':'Découragement','context-neutral':'Paiement refusé'};
    const choices=all('#emotionVote [data-choice]');
    // Each pair gets an independent, in-memory ballot. No persistence or upload.
    const ballots=new Map();
    for (const key of new Set(takes.map(pair=>pair.voice))) {
      voice.add(new Option(names[key]||key,key));
    }
    function selectPair() {
      halt();
      const pair=takes.find(row=>row.voice===voice.value&&row.style===style.value);
      const context=$('emotionContext');
      context.hidden=!pair.question;
      context.textContent=pair.question?'Tu dis « '+pair.question+' » '+
        (pair.selectedStyle==='neutral'?'Le paiement impose ici le même ton neutre pour A et B.':
          'Ollobu adapte le ton de la réponse en B.'):'';
      const label='B · '+(pair.question?styles[pair.selectedStyle]:'Expressif');
      $('emotionTakeLabel').textContent=label;
      choices.find(b=>b.dataset.choice==='expressive').textContent=label;
      $('emotionText').textContent='« '+pair.text+' »';
      if (!ballots.has(pair)) ballots.set(pair,{completed:new Set(),vote:null});
      const ballot=ballots.get(pair);
      function renderVote() {
        for (const b of choices) {
          b.disabled=ballot.completed.size!==2;
          b.setAttribute('aria-pressed',String(b.dataset.choice===ballot.vote));
        }
        $('emotionReset').hidden=!ballot.vote;
      }
      for (const b of choices) b.onclick=()=>{ballot.vote=b.dataset.choice;renderVote();};
      $('emotionReset').onclick=()=>{ballot.vote=null;renderVote();};
      for (const button of all('#emotionLab [data-take]')) {
        const take=button.dataset.take;
        button.onclick=()=>listen(button,button.textContent,pair[take],()=>{
          ballot.completed.add(take);
          renderVote();
        });
      }
      renderVote();
    }
    function selectVoice() {
      const previous=style.value;
      style.replaceChildren();
      for (const row of takes.filter(pair=>pair.voice===voice.value)) {
        style.add(new Option(styles[row.style]||row.style,row.style,false,row.style===previous));
      }
      selectPair();
    }
    voice.onchange=selectVoice;
    style.onchange=selectPair;
    selectVoice();
  }
}
if (tuning) {
  const rows = tuning.rows, attempts = rows[0].all.attempts;
  $('tuningLink').hidden = $('tuningLab').hidden = false;
  $('tuningLabel').textContent = 'Comparer les '+rows.length+' réglages';
  $('tuningSource').textContent = modelNames[tuning.modelId]+' · '+deviceLabel(tuning)+
    ' · Même série en français pour chaque réglage. Voix synthétique et rendu Chromium. Réponses évaluées sur texte par IA.';
  function showTuning(scope) {
    const llm = scope === 'llm';
    $('tuningAll').setAttribute('aria-pressed',String(!llm));
    $('tuningQwen').setAttribute('aria-pressed',String(llm));
    $('tuningInfo').textContent = llm ?
      'Le nombre de tours confiés à Qwen varie selon la transcription et les outils utilisés.' :
      'Objectif de '+Math.ceil(95*attempts/100)+' réponses utiles sous 800 ms sur '+attempts+' tours, outils et demandes de précision inclus.';
    $('tuningRows').replaceChildren();
    for (const profile of rows) {
      const group = profile[scope], n = group.attempts;
      const line = el('tr'), heading = el('th','',profile.name);
      heading.scope = 'row';
      const score = el('td','tuningScore'), count = el('div','line');
      count.append(el('strong','',fraction(group.usefulBelow800,n)));
      score.append(count);
      if (n) {
        const rate = 100*group.usefulBelow800/n;
        count.append(el('span','',rate.toLocaleString('fr-FR',{maximumFractionDigits:1})+' %'));
        const bar = el('div','qualityBar'), fill = el('div');
        bar.setAttribute('aria-hidden','true');
        fill.style.width = rate+'%';
        bar.append(fill);
        score.append(bar);
      }
      const time = value => value == null ? '—' : value.toLocaleString('fr-FR');
      line.append(heading,el('td','',fraction(group.correct,n)),score,
        el('td','',time(group.p50Ms)),el('td','',time(group.p95Ms)));
      $('tuningRows').append(line);
    }
  }
  $('tuningAll').onclick=()=>showTuning('all');
  $('tuningQwen').onclick=()=>showTuning('llm');
  $('gpuJump').onclick=()=>{
    $('gpuHelp').open=true;
    $('gpuTitle').focus({preventScroll:true});
    $('gpuLab').scrollIntoView();
  };
  showTuning('all');
}
if (trial) {
  const {reference:before, candidate:after} = trial;
  const label = row => modelNames[row.modelId] + ' · ' + deviceLabel(row);
  const decimal = n => n.toLocaleString('fr-FR',{maximumFractionDigits:1});
  const ratio = group => group.attempts ? group.usefulBelow800 * 100 / group.attempts : null;
  const percent = group => ratio(group) == null ? '—' : decimal(ratio(group))+' %';
  $('latencyModel').textContent = label(before) === label(after) ?
    label(after)+' · Entrées synthétiques · Rendu Chromium' :
    'Témoin · '+label(before)+' / Candidat · '+label(after)+' · Entrées synthétiques et rendu Chromium';
  $('homeScore').textContent = percent(after.all);
  $('latencyLink').hidden = $('latencyLab').hidden = false;

  function compareScope(scope) {
    const a=before[scope], b=after[scope], llm=scope==='llm';
    $('scopeAll').setAttribute('aria-pressed',String(!llm));
    $('scopeQwen').setAttribute('aria-pressed',String(llm));
    $('scopeInfo').textContent = llm ?
      'Seuls les tours attribués à Qwen sont comptés. Leur nombre peut varier entre les deux versions.' :
      'Outils locaux et demandes de précision inclus. Le score exige une réponse juste, informative dès le début et rendue sous 800 ms.';
    for (const [id,group] of [['Before',a],['After',b]]) {
      $('rate'+id).textContent=percent(group);
      $('count'+id).textContent=fraction(group.usefulBelow800,group.attempts);
    }
    const change=ratio(a)==null || ratio(b)==null ? null : ratio(b)-ratio(a);
    $('scoreChange').textContent=change==null ? 'Écart non mesurable' :
      change===0 ? 'Même taux de réussite' :
      (change>0?'+':'−')+decimal(Math.abs(change))+(Math.abs(change)===1?' point':' points')+' par rapport au témoin';
    const target=Math.ceil(95*b.attempts/100), missing=target-b.usefulBelow800;
    $('goalBar').style.width=(ratio(b) || 0)+'%';
    $('gapToTarget').textContent=!b.attempts ? 'Aucun tour attribué au candidat' :
      (missing>0 ? 'Il manque '+missing+' succès' : 'Seuil atteint sur cette série')+
      ' · Objectif de '+target+' sur '+b.attempts;
    $('latencyRows').replaceChildren();
    for(const [name,value] of [
      ['Premier son médian',g=>delayText(g.p50Ms)],
      ['Premier son au P95',g=>delayText(g.p95Ms)],
      ['Rendus confirmés',g=>fraction(g.confirmed,g.attempts)],
      ['Réponses jugées justes',g=>fraction(g.correct,g.attempts)],
      ['Utiles mais trop lentes',g=>g.useful-g.usefulBelow800],
      ['Erreurs',g=>g.wrong],
      ['Demandes de précision',g=>g.clarifications],
      ['Incomplets ou en échec',g=>g.failed+g.incomplete],
      ...(a.pendingReview||b.pendingReview?[['À évaluer',g=>g.pendingReview]]:[])
    ]) {
      const row=el('tr'), heading=el('th','',name);
      heading.scope='row';
      row.append(heading,el('td','',value(a)),el('td','',value(b)));
      $('latencyRows').append(row);
    }
  }
  $('scopeAll').onclick=()=>compareScope('all');
  $('scopeQwen').onclick=()=>compareScope('llm');
  compareScope('all');

  const stages = [
    ['sttMs','Fin de parole → transcription','transcription'],
    ['replyMs','Transcription → premier segment','génération du premier segment'],
    ['audioMs','Premier segment → son','mise en voix']
  ];
  const peak=Math.max(1,...Object.values(before.stages),...Object.values(after.stages));
  const longest=Math.max(...Object.values(after.stages));
  const names=stages.filter(([key])=>after.stages[key]===longest).map(([,,name])=>name);
  $('largestStage').textContent=after.llm.confirmed ?
    'Étape la plus longue en médiane pour le candidat · '+names.join(' / ')+' ('+delayText(longest)+').' :
    'Aucun rendu Qwen confirmé pour le candidat.';
  for (const [key,name] of stages) {
    const box=el('div','stage');
    box.append(el('b','',name));
    for (const [title,value] of [['Témoin',before.stages[key]],['Candidat',after.stages[key]]]) {
      const line=el('div','line'),track=el('div','stageTrack'),fill=el('div');
      line.append(el('span','',title),el('span','',delayText(value)));
      track.setAttribute('aria-hidden','true');
      fill.style.width=Math.max(0,value)*100/peak+'%';
      track.append(fill);
      box.append(line,track);
    }
    $('stageRows').append(box);
  }
}
// The local text diagnostic is independent of every Web Audio benchmark.
let gpuRevision = 0;
const gpuDefault = $('gpuStatus').textContent;
const gpuStates = {
  absent:'Modèle absent du PC',
  incompatible:'Version du modèle non reconnue',
  unavailable:'Ollama ou modèle indisponible',
  unconfirmed:'Chargement complet sur GPU non confirmé'
};
function clearGpu(status) {
  ++gpuRevision;
  $('gpuResults').replaceChildren();
  $('gpuResults').hidden = $('gpuClear').hidden = true;
  delete $('gpuStatus').dataset.error;
  $('gpuStatus').textContent=status;
}
function showGpu(doc) {
  let complete=0, measured=0;
  const ms=us=>us==null?'—':delayText(us/1000);
  for(const entry of doc.models) {
    const card=el('section','gpuCard qualityCard');
    card.append(el('h3','',modelNames[entry.model]));
    if(entry.status==='measured') {
      ++measured;
      const stats=entry.summary;
      if(stats.confirmed===stats.attempts) ++complete;
      const details=el('dl');
      for(const [name,value] of [
        ['Textes complets',fraction(stats.confirmed,stats.attempts)],
        ['Reconnus par le test',fraction(stats.recognized,stats.attempts)],
        ['Reconnus sous '+ms(doc.deadlineUs),fraction(stats.recognizedBeforeDeadline,stats.attempts)],
        ['Premier texte médian',ms(stats.medianFirstTextUs)],
        ['Texte complet médian',ms(stats.medianCompleteUs)],
        ['Texte complet au P95',ms(stats.p95CompleteUs)]
      ]) details.append(el('dt','',name),el('dd','',value));
      card.append(el('small','','Chargement GPU déclaré par Ollama'),details);
    } else card.append(el('small','',gpuStates[entry.status]));
    $('gpuResults').append(card);
  }
  $('gpuResults').hidden = $('gpuClear').hidden = false;
  const summary=measured ? 'Séries complètes sur GPU selon Ollama · '+fraction(complete,doc.models.length)+'.' :
    'Aucune mesure avec chargement GPU confirmé par Ollama.';
  $('gpuStatus').textContent=summary+' Le fichier ne certifie ni la carte utilisée ni la qualité vocale.';
}
$('gpuImport').onclick=()=>$('gpuFile').click();
$('gpuClear').onclick=()=>clearGpu(gpuDefault);
$('gpuFile').onchange=async e=>{
  const file=e.target.files[0];
  e.target.value='';
  if(!file)return;
  clearGpu('Vérification du diagnostic…');
  const attempt=gpuRevision;
  try {
    const report=await readGpuReport(file);
    if(attempt===gpuRevision)showGpu(report);
  } catch {
    if(attempt!==gpuRevision)return;
    clearGpu(file.size>32768 ? 'Fichier trop volumineux. Limite de 32 Kio.' :
      'Diagnostic illisible ou incompatible. Choisis le fichier gpu-*.json du choix 18 de l’agent Windows.');
    $('gpuStatus').dataset.error='true';
  }
};

if (quality) {
  function showScores(rows) {
    $('qualityGrid').replaceChildren();
    const total = rows[0].attempts;
    $('seriesInfo').textContent = (total === 41 ? 'Deux passages de 16 tours et 9 questions complémentaires.' :
      'Même série pour les trois modèles.')+' Il faut '+Math.ceil(total*.95)+' réponses utiles sur '+total+' sous 800 ms pour atteindre 95 %.';
    for (const row of rows) {
      const card = el('section','qualityCard');
      const device=deviceLabel(row);
      const share = 100 * row.usefulBelow800 / row.attempts;
      const score = el('div','line');
      score.append(
        el('strong','',share.toLocaleString('fr-FR',{maximumFractionDigits:1})+' %'),
        el('span','',fraction(row.usefulBelow800,row.attempts))
      );
      const bar = el('div','qualityBar'), fill = el('div');
      bar.setAttribute('aria-hidden','true');
      fill.style.width=share+'%';
      bar.append(fill);
      const details = el('dl');
      for (const [label,value] of [
        ['Réponses justes',fraction(row.correct,row.attempts)],
        ...(row.llmCount == null ? [] : [['Qwen seul < 800 ms',fraction(row.llmUseful,row.llmCount)]]),
        ['Médiane',delayText(row.p50Ms)],
        ['P95',delayText(row.p95Ms)]
      ]) details.append(el('dt','',label),el('dd','',value));
      card.append(el('h3','',modelNames[row.modelId]),el('small','',device),score,bar,details);
      if (row.pendingReview) card.append(el('small','',row.pendingReview+' à évaluer'));
      if (row.confirmed < row.attempts) card.append(el('small','',fraction(row.confirmed,row.attempts)+' rendus confirmés'));
      $('qualityGrid').append(card);
    }
  }
  if (series) {
    $('seriesLabel').hidden=false;
    $('series').onchange=()=>showScores(series[$('series').value] || quality);
  }
  showScores(series?.all || quality);
  $('quality').hidden=false;
  $('modelsLink').hidden=false;
}
if (dialogue) {
  const rows = [
    ['Rendus confirmés', r => fraction(r.confirmed, r.attempts)],
    ['Sous 800 ms', r => fraction(r.below800, r.attempts)],
    ['Médiane', r => delayText(r.p50Ms)],
    ['P90', r => delayText(r.p90Ms)],
    ['Fin de parole → transcription', r => delayText(r.lastInputToFinal)],
    ['Transcription → première phrase', r => delayText(r.finalToFirstClause)],
    ['Première phrase → son', r => delayText(r.firstClauseToOutput)]
  ];
  for (const [label, value] of rows) {
    const row=el('tr'), heading=el('th','',label);
    heading.scope='row';
    row.append(heading,el('td','',value(dialogue.reference)),el('td','',value(dialogue.candidate)));
    $('dialogueRows').append(row);
  }
  $('dialogue').hidden=false;
}
let revision=0;
const labels={'text-only':'Serveur seul',audio:'Audio sur PC',offline:'PC déconnecté',restored:'PC de retour',speaker:'Haut-parleur',bluetooth:'Bluetooth'};
function ratio(r){return r.fast==null?'—':r.fast+' / '+r.count;}
function amount(node,x,format=fmt) {
  node.textContent=format(x);
  if(x!=null)node.append(el('span','','ms'));
}
function showReport(r) {
  const isRef=r===referenceReport;
  const latest=isRef && dialogue?.candidate;
  $('source').textContent=isRef?'Banc de référence V16':'Bilan importé';
  $('metricInfo').textContent=isRef?'28 déc. 2026 · Linux · Chromium · CPU, sans GPU physique':
      r.kind==='device'?'Export du studio · mesures agrégées':r.kind==='routes'?'Essais par sortie déclarée · ordre des délais':'Banc logiciel · fichier local';
  $('resetData').hidden=isRef;
  const label=r.medianMs!=null?'Médiane':'Moyenne';
  $('dialogueHint').hidden=!latest;
  $('spark').replaceChildren();
  $('spark').hidden=!!latest || !r.samples.length;
  $('underBudget').replaceChildren();
  $('underBudget').hidden=!latest || !latest.attempts;
  if(latest){
    // Grouped counts, never a reconstructed time series.
    for(let i=0;i<latest.attempts;i++){
      $('underBudget').append(el('span', i<latest.below800?'under':''));
    }
    $('reference').textContent='Banc V17 · Qwen · CPU';
    amount($('median'),latest.p50Ms,n=>n?.toLocaleString('fr-FR')??'—');
    $('medLabel').textContent='Médiane';
    $('fast').textContent=fraction(latest.below800,latest.attempts);
    $('dialogueHint').textContent='P90 · '+delayText(latest.p90Ms)+' · Essai logiciel';
  }else{
    $('reference').textContent=(isRef?'Banc V16 · CPU · ':'Bilan importé · ')+fmt(r.count)+' tour'+(r.count===1?'':'s')+' mesuré'+(r.count===1?'':'s');
    amount($('median'),r.medianMs??r.meanMs);
    $('medLabel').textContent=label;
    $('fast').textContent=ratio(r);
  }
  const max=Math.max(1000,(r.maxMs??0)*1.1);
  for(const s of latest?[]:r.samples.slice(0,20)){
    const col=el('span'), fill=el('b');
    fill.style.height=(100*s.onsetMs/max)+'%';
    col.title=labels[s.mode]+' · '+fmt(s.onsetMs)+' ms';
    col.append(fill);$('spark').append(col);
  }
  $('kpis').replaceChildren();
  for(const [name,value] of [[label,r.medianMs??r.meanMs],['90ᵉ percentile',r.p90Ms],['Sous 800 ms',ratio(r)],['Tours mesurés',String(r.count)]]){
    const box=el('div'), stat=el('strong');
    if(typeof value==='string') stat.textContent=value;
    else amount(stat,value);
    box.append(stat,el('small','',name));$('kpis').append(box);
  }
  $('bars').replaceChildren();
  if(r.samples.length) {
    for(const entry of r.samples.slice(0,100)){
      const row=el('div','barLine'), line=el('div','timeline');
      const durations=entry.sttMs==null?[entry.onsetMs]:[
        entry.sttMs,entry.firstReplyMs-entry.sttMs,entry.onsetMs-entry.firstReplyMs];
      row.append(el('span','',labels[entry.mode]),line,el('strong','',fmt(entry.onsetMs)+' ms'));
      if(entry.sttMs!=null) {
        const breakdown=el('small','detail',durations.map((v,i)=>['Transcription','Réponse','Synthèse et lecture'][i]+' '+fmt(v)+' ms').join(' · '));
        row.append(breakdown);
      }
      for(const n of durations){
        const part=el('b',durations.length===1?'solo':'');
        part.style.width=n/max*100+'%';part.title=fmt(n)+' ms';line.append(part);
      }
      const target=el('i');target.style.left=800/max*100+'%';line.append(target);
      $('bars').append(row);
    }
    const key=el('div','key');
    for(const k of r.kind==='bench'?['Transcription','Réponse','Synthèse et lecture','Cible de 800 ms']:['Cible de 800 ms'])key.append(el('span','',k));
    $('bars').append(key);
  }
  $('rangeText').textContent=r.count===0?'Aucun tour avec délai mesurable.':
    'De '+fmt(r.minMs)+' à '+fmt(r.maxMs)+' ms. '+
    (isRef?'Une même question synthétique, quatre appels sur une seule machine.':
      'Médiane de référence V16 sur CPU, '+fmt(referenceReport.medianMs)+' ms. Les conditions peuvent différer.')+
    (r.kind==='device'?' L’export agrégé ne fournit pas le détail des tours.':'')+
    (r.samples.length>100?' Graphique limité à 100 mesures.':'');
}
$('importBtn').onclick=()=>$('importFile').click();
$('importFile').onchange=async e=>{
  const file=e.target.files[0];e.target.value='';
  if(!file)return;
  const attempt=++revision, status=$('importStatus');
  try{
    if(file.size>MAX_REPORT_BYTES)throw new RangeError();
    const incoming=readReport(await file.text());
    if(attempt!==revision)return;
    showReport(incoming);
    delete status.dataset.error;
    status.textContent='Bilan chargé localement. Les résultats du banc sont conservés.';
  }catch(err){
    if(attempt!==revision)return;
    status.dataset.error='true';
    status.textContent=err instanceof RangeError?'Fichier trop volumineux. Limite de 1 Mio.':'Ce fichier n’est pas un bilan Ollobu valide. Les mesures précédentes sont conservées.';
  }
};
$('resetData').onclick=()=>{++revision;showReport(referenceReport);$('importStatus').textContent='';};


const milestones=[
  ['Studio vocal','Appels, interruption, dictée et comparaison de voix testés en logiciel.','Testé',true],
  ['Relais PC / serveur','Déconnexion et reprise validées sur un banc local avec signaux synthétiques.','Testé',true],
  ['Réponse sous 800 ms',dialogue
    ? 'V17 · Qwen sur CPU · '+fraction(dialogue.candidate.below800,dialogue.candidate.attempts)+' sous le seuil. Ouvre Performances pour comparer les délais.'
    : 'Aucun des quatre appels du banc V16 ne respecte ce délai.','À accélérer'],
  ['NVIDIA et VPS','Mesurer le trajet complet avec une RTX 4060, le réseau client et le serveur.','À mesurer'],
  ['iPhone et Samsung','Micro, sortie physique, Bluetooth et mise en veille sur chaque appareil.','À tester'],
  ['Distribution','Signature Windows, licences des voix et revue de sécurité avant diffusion.','À valider']
];
if (quality) {
  const totals = series?.all || quality;
  const best = Math.max(...totals.map(row => row.usefulBelow800));
  const size = totals[0].attempts;
  const goal = totals.some(row => row.usefulBelow800 >= size*.95 && row.llmCount > 0 && row.llmUseful >= row.llmCount*.95);
  milestones.splice(3,0,['95 % de réponses utiles sous 800 ms',
    'V18 · Meilleur résultat avec outils locaux inclus · '+fraction(best,size),
    goal ? 'Seuil numérique atteint' : 'À améliorer',goal]);
}
if (trial) {
  const group=trial.candidate.all;
  milestones.splice(2,0,['Qualité et rapidité du candidat V19',
    'Sur le banc logiciel, '+fraction(group.usefulBelow800,group.attempts)+' réponses utiles sous 800 ms. Le contrôle porte aussi sur Qwen seul.',
    trial.require95Met ? 'Seuil atteint sur le banc' : 'À améliorer',trial.require95Met]);
}
for(const [title,desc,state,done] of milestones){
  const line=el('div','milestone'), titleBlock=el('div');
  titleBlock.append(el('b','',title),el('small','',desc));
  line.append(titleBlock,el('span','badge '+(done?'ok':'wip'),state));$('milestones').append(line);
}
const tasks=[
  ['listen','Comparer les deux voix françaises au casque'],
  ['microphone','Vérifier le micro et le niveau sur mon ordinateur'],
  ['conversation','Obtenir une réponse utile sur une question libre'],
  ['interruption','Couper la réponse à la voix et vérifier que la suite est annulée'],
  ['draft','Corriger une dictée et vérifier qu’aucun message ne part'],
  ['gpu','Contrôler la route réellement utilisée avec le GPU actif'],
  ['fallback','Arrêter le PC pendant l’appel et tester la reprise serveur'],
  ['ios','Vérifier une conversation sur un iPhone physique'],
  ['android','Vérifier une conversation sur un Samsung physique']
];
const storageKey='ollobu.atelier.recette.v16';
let checked=[];
try{
  const saved=JSON.parse(localStorage.getItem(storageKey));
  if(Array.isArray(saved))checked=tasks.map(t=>t[0]).filter(id=>saved.includes(id));
  $('planStore').textContent='Suivi local sur ce navigateur';
}catch{$('planStore').textContent='Suivi limité à cette page';}
function countTasks(write=false){
  $('planCount').textContent=checked.length+' sur '+tasks.length+' vérifications cochées';
  if(write)try{
    if(checked.length)localStorage.setItem(storageKey,JSON.stringify(checked));
    else localStorage.removeItem(storageKey);
  }catch{$('planStore').textContent='Suivi limité à cette page';}
}
for(const [id,title] of tasks){
  const row=el('div','checkline'),label=el('label'),box=el('input');
  box.type='checkbox';box.checked=checked.includes(id);
  box.onchange=()=>{
    checked=checked.filter(v=>v!==id);
    if(box.checked)checked.push(id);
    countTasks(true);
  };
  label.append(box,title);row.append(label);$('checklist').append(row);
}
$('clearPlan').onclick=()=>{
  if(checked.length&&!confirm('Effacer les vérifications cochées sur cet appareil ?'))return;
  checked=[];all('#checklist input').forEach(box=>box.checked=false);countTasks(true);
};
$('exportPlan').onclick=()=>{
  const data={schema:'ollobu-atelier/1',hardwareVerified:false,observations:tasks.map(([id,title])=>({id,title,checked:checked.includes(id)}))};
  const link=el('a');link.download='Ollobu-recette-V16.json';
  link.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),4000);
};
function liveOptions(){
  const mode=$('liveMode').value;
  $('liveChoice').hidden=mode==='dictation';
  $('liveInfo').textContent={
    dictation:'La dictée crée un brouillon modifiable. Choisis la langue dans le studio. Aucun envoi automatique.',
    call:'Le studio reprendra la voix choisie si elle est activée. Le micro reste fermé jusqu’au démarrage manuel.',
    preview:'Écris ton propre texte dans le studio. Tu pourras l’écouter avec deux voix, sans ouvrir le micro.'
  }[mode];
}
$('liveMode').onchange=liveOptions;
$('originField').hidden=!portable;
$('originTip').textContent=portable?'Indique l’adresse de ton propre studio démarré, sans chemin ni clé. HTTPS est requis sauf sur cet ordinateur.':'Tu rejoindras le studio sur cette même adresse.';
if(!portable){$('editionLabel').textContent='Studio local';$('checkAPI').textContent='Même serveur';}
$('openStudio').onclick=()=>{
  const status=$('liveStatus');
  let base;
  try {
    base=portable?new URL($('origin').value.trim()):new URL(location.origin);
    const loopback=['localhost','127.0.0.1','[::1]'].includes(base.hostname);
    if((base.protocol!=='https:'&&!(loopback&&base.protocol==='http:'))||base.username||base.password||base.pathname!=='/'||base.search||base.hash)throw Error();
  } catch {
    status.dataset.error='true';status.textContent='Adresse refusée. Indique uniquement l’origine HTTPS de confiance ou http://127.0.0.1:8765 pour un studio local.';return;
  }
  const mode=$('liveMode').value, params=new URLSearchParams({atelier:mode});
  if(mode!=='dictation'){params.set('voice',$('liveVoice').value);params.set('speed',$('speed').value);}
  if(restricted)base.searchParams.set('noMic','1');
  base.hash=params.toString();
  halt();stopMic();
  if(portable){
    const link=el('a');link.target='_blank';link.href=base.href;link.rel='noopener noreferrer';
    document.body.append(link);link.click();link.remove();
    delete status.dataset.error;
    status.textContent='Ouverture demandée. Si le studio ne répond pas, vérifie son adresse et le démarrage du serveur.';
  }else location.assign(base.href);
};

const titles={home:'Atelier vocal',compare:'Comparaison',live:'Appel et dictée',metrics:'Performances',plan:'Construction'};
function navigate(id,focus=true){
  halt();stopMic();issue();
  currentView=id;
  all('main .view').forEach(section=>{section.hidden=section.id!==id;});
  all('.rail [data-nav]').forEach(b=>{
    if(b.dataset.nav===id)b.setAttribute('aria-current','page');
    else b.removeAttribute('aria-current');
  });
  $('pageTitle').textContent=titles[id];
  if(focus)$('pageTitle').focus({preventScroll:true});
  if(id==='home')redraw();
  window.scrollTo(0,0);
}
all('[data-nav]').forEach(btn=>{btn.onclick=()=>{
  navigate(btn.dataset.nav);
  if (btn.id==='v21Link') $('v21Title').focus({preventScroll:true});
  if (btn.id==='tuningLink' && !$('v21Lab').hidden) {
    $('tuningTitle').tabIndex=-1;
    $('tuningTitle').focus({preventScroll:true});
    $('tuningLab').scrollIntoView();
  }
  if (btn.id==='replayLink') {
    $('replayTitle').focus({preventScroll:true});
    $('replayLab').scrollIntoView();
  }
  if ((v21 || tuning || replays?.length) && btn.id==='latencyLink') {
    $('latencyTitle').tabIndex=-1;
    $('latencyTitle').focus({preventScroll:true});
    $('latencyLab').scrollIntoView();
  }
  if ((v21 || trial || tuning || replays?.length) && btn.id==='modelsLink') {
    $('qualityTitle').focus({preventScroll:true});
    $('qualityTitle').scrollIntoView();
  }
};});
all('[data-help]').forEach(btn=>{btn.onclick=()=>{halt();stopMic();$('guide').showModal();};});
$('closeHelp').onclick=()=>$('guide').close();
$('goPlan').onclick=()=>{$('guide').close();navigate('plan');};
addEventListener('pagehide',()=>{halt();stopMic();});
document.addEventListener('visibilitychange',()=>{if(document.hidden){halt();stopMic();}});
addEventListener('resize',redraw);
drawPair();
selectVoice(0);
$('speed').onchange();
showReport(referenceReport);
liveOptions();
countTasks();
navigate('home',false);
