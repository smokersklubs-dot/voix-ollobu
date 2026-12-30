// Adapt a frame to an existing Ollobu manifest. No network request, asset
// generation or fallback to another character. The host arbitrates priority.
export function createOllobuPose({botId, characterId, animation, approvedRig,
    validateVisemeRig, presence, reducedMotion=false, allowPredictedVisemes=false}) {
  if (!botId || !characterId || typeof animation?.companionLoop!=='function' ||
      typeof animation?.companionMood!=='function') throw TypeError('Contrat de personnage absent.');
  const known=Object.hasOwn(animation.ANIMATED_COMPANIONS??{},characterId);
  const rig=known && approvedRig && typeof validateVisemeRig==='function'
    ? validateVisemeRig(characterId,approvedRig) : null;
  const loop=mood=>animation.companionLoop(characterId,mood);
  return (frame,{hostState='idle',locked=false}={})=>{
    if (!known || frame?.botId!==botId || locked ||
        !['idle','listening','speaking'].includes(hostState)) return null;
    const talking=frame.state==='speaking' && frame.level>.018 &&
      Number.isFinite(frame.contextTime);
    if (talking && frame.evidence==='acoustic' && rig && Object.hasOwn(rig,frame.viseme)) {
      return {characterId,kind:'rig',shape:frame.viseme,src:rig[frame.viseme]};
    }
    // A validated rig may accept model estimates explicitly. Keep the provenance
    // on every such pose; the default rendering contract remains unchanged.
    if (!reducedMotion && allowPredictedVisemes===true && talking && frame.predicted===true &&
        frame.evidence==='phoneme' && rig && Object.hasOwn(rig,frame.viseme)) {
      return {characterId,kind:'rig',shape:frame.viseme,src:rig[frame.viseme],predicted:true};
    }
    if (reducedMotion) return null;
    let mood;
    if (talking) {
      if (frame.profile==='bright') mood=loop('talk_happy');
      mood??=loop(animation.companionMood('speaking'));
    } else if (frame.state==='thinking') mood=loop(animation.companionMood('thinking'));
    else if (frame.state==='interrupted') mood=loop('surprised');
    else if (frame.state==='hearing' && frame.expression==='curious' &&
             (!presence || presence.companionAttention(hostState)!=='locked')) mood=loop('curious');
    return mood ? {characterId,kind:'loop',mood} : null;
  };
}
