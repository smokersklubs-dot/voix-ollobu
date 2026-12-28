// An original, procedural study for the studio. No companion asset is loaded
// or modified. The driver alone supplies the pose, gaze and mouth evidence.
const palettes = {
  focused:['#dcffe9','#75dfbd','#196c68','#082c3e'],
  calm:['#daffff','#7fcde5','#3466a4','#192853'],
  gentle:['#ffefdf','#ffbc9b','#be6a7e','#561d4c'],
  bright:['#fffed0','#e6ee87','#63bf85','#1a544b']
};
const labels = {
  acoustic:'Visèmes acoustiques',
  phoneme:'Forme estimée par phonèmes',
  energy:'Ouverture selon l’énergie rendue',
  none:'Bouche au repos'
};
const clamp=(value,min=0,max=1)=>Math.max(min,Math.min(max,Number(value)||0));
export function orb(canvas,caption) {
  const c=canvas.getContext('2d');
  let frame={};
  function oval(x,y,rx,ry,fill) {
    c.beginPath();
    c.ellipse(x,y,rx,ry,0,0,Math.PI*2);
    c.fillStyle=fill;
    c.fill();
  }
  function draw() {
    const {profile,expression,state,viseme}=frame;
    const evidence = state==='speaking' && labels[frame.evidence] ? frame.evidence : 'none';
    const open = evidence==='none' ? 0 : clamp(frame.mouthOpen);
    const energy = evidence==='none' ? 0 : clamp(Math.sqrt(frame.level||0)*2);
    if (canvas.dataset.evidence!==evidence) {
      canvas.dataset.evidence=evidence;
      caption.textContent=labels[evidence];
    }
    const size = Math.round(canvas.clientWidth*Math.min(devicePixelRatio,2));
    if (!size || document.hidden) return;
    if (canvas.width!==size) canvas.width=canvas.height=size;
    c.setTransform(size/220,0,0,size/220,size/220*110,size/220*110);
    c.clearRect(-110,-110,220,220);
    const [light,mid,shadow,deep] = palettes[profile]||palettes.focused;
    const dx = clamp(frame.gazeX,-1,1);
    const dy = clamp(frame.gazeY,-1,1);
    const blink = clamp(frame.blink);
    // Outer energy ring and contact shadow only change with the observed pose.
    const halo=c.createRadialGradient(0,0,48,0,0,108);
    halo.addColorStop(0,mid+'6d');
    halo.addColorStop(1,mid+'00');
    oval(0,0,108,108,halo);
    oval(1,87,53,6,'#031c234d');
    for (let k=0;k<2;k++) {
      c.beginPath();
      c.ellipse(0,0,86+9*k+energy*7,85+9*k+energy*7,0,0,2*Math.PI);
      c.lineWidth=k===0?1.6:.8;
      c.strokeStyle=mid+(k===0?'88':'4c');
      c.stroke();
    }
    c.save();
    c.translate(dx*2,dy*2);
    c.rotate(dx*.06);
    const shell=c.createRadialGradient(-26,-46,3,-10,-15,99);
    for(const [at,color] of [[0,light],[.41,mid],[.86,shadow],[1,deep]]) shell.addColorStop(at,color);
    oval(0,0,77,77,shell);
    c.save();
    c.clip();
    // Convex reflections. The shadow remains anchored opposite the key light.
    const glaze=c.createLinearGradient(-7,-75,-7,34);
    glaze.addColorStop(0,'#ffffff8e');
    glaze.addColorStop(1,'#ffffff00');
    oval(-9,-36,63,38,glaze);
    c.beginPath();
    c.ellipse(-6,13,71,55,0,.2,2.4);
    c.strokeStyle=light+'5a';c.lineWidth=1.5;c.stroke();
    c.restore();
    // A soft inset lens with a separately articulated expression.
    c.translate(dx*9,dy*7);
    oval(0,5,63,49,light+'47');
    const lens=c.createLinearGradient(0,-46,0,46);
    lens.addColorStop(0,deep);lens.addColorStop(.85,'#0b2232');lens.addColorStop(1,shadow);
    oval(0,2,63,49,lens);
    c.save(); c.clip();
    const reflection=c.createLinearGradient(0,-46,0,8);
    reflection.addColorStop(0,'#d7faff3b');reflection.addColorStop(1,'#d7faff00');
    oval(-9,-27,62,24,reflection);
    c.restore();
    const radius=expression==='surprised'?13:expression==='warm'?8:10;
    for(const side of [-1,1]) {
      const x=side*23+dx*3;
      const y=-6+dy*3+(expression==='curious' ? side*3 : 0);
      oval(x,y,6,Math.max(1.35,radius*(1-blink)),light);
      if (blink<.5) oval(x-1.6,y-3,1.9,2.2,'#fff');
    }
    c.translate(0,18);
    c.lineCap='round';
    if (open<.035 || viseme==='closed') {
      const curve=expression==='warm'?9:expression==='focused'?2:5;
      c.beginPath();c.moveTo(-10,0);c.quadraticCurveTo(0,curve,10,0);
      c.strokeStyle=light;c.lineWidth=3.25;c.stroke();
    } else {
      const rx=viseme && Number.isFinite(frame.lipWidth)
        ? 14*clamp(frame.lipWidth,.42,1.3) : 11+open*2;
      const ry=1.6+open*10;
      oval(0,2,rx,ry,light);
      if (ry>3) {
        oval(0,2,rx-2,ry-1.8,deep);
        if(['bite','teeth'].includes(viseme)) oval(0,2-ry*.37,rx*.74,1.5,'white');
        if(viseme==='tongue') oval(0,2+ry*.37,rx*.65,ry*.3,'#ffb8ae');
      }
    }
    c.restore();
  }
  new ResizeObserver(draw).observe(canvas);
  document.addEventListener('visibilitychange',draw);
  return f=>{ frame=f; draw(); };
}
