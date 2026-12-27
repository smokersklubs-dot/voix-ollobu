"""Assemble the V3 listening gallery from local fixtures. FFmpeg decodes the calls."""

import argparse
import base64
import hashlib
import io
import json
import math
import subprocess
import sys
import wave
from array import array
from html import escape
from pathlib import Path

from engine.catalogue import ALL_VOICES, BASE_VOICES, profile

LANGUAGES = {"fr": "Français", "en": "Anglais", "zh": "Mandarin"}
LOCALES = {
    "fr-FR": "Français",
    "en-US": "Anglais US",
    "en-GB": "Anglais UK",
    "zh-CN": "Mandarin",
}
GENDERS = {"female": "Féminine", "male": "Masculine"}
EVENTS = {
    "lastInput": "Dernier niveau micro significatif",
    "vad": "Fin de parole détectée",
    "final": "Transcription finale reçue",
    "control": "Commande locale reconnue",
    "rendered": "Début de rendu d’un segment",
    "signal": "Premier signal de réponse",
    "barge_in": "Interruption détectée",
    "drained": "Fin du rendu confirmée",
    "lookupReady": "Catalogue consulté en arrière-plan",
    "deferredNotice": "Résultat remis après la réponse",
}


def read_local(path, maximum, digest=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > maximum:
        raise ValueError(f"Fichier absent ou incorrect — {path.name}")
    raw = path.read_bytes()
    if digest is not None and hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Empreinte invalide — {path.name}")
    return raw


def catalogue(folder):
    rows = json.loads(read_local(folder / "manifest.json", 500_000))
    if len(rows) != len(ALL_VOICES) or {r["id"] for r in rows} != set(ALL_VOICES):
        raise ValueError("Le catalogue V3 est incomplet.")
    entries = {}
    seen = set()
    for row in rows:
        voice = row["id"]
        meta = profile(voice)
        name = f"{voice}.wav"
        if (
            meta["lang"] == "fr"
            and row["text"] != "Bonjour, comment se passe ta journée ?"
        ):
            raise ValueError("Phrase incorrecte pour la comparaison française.")
        if row["file"] != name or any(row[k] != v for k, v in meta.items()):
            raise ValueError(f"Profil incohérent — {voice}")
        digest = row["sha256"]
        if not digest or digest in seen:
            raise ValueError(f"Empreinte absente ou répétée — {voice}")
        seen.add(digest)
        raw = read_local(folder / name, 500_000, digest)
        with wave.open(io.BytesIO(raw)) as media:
            if (media.getnchannels(), media.getsampwidth(), media.getframerate()) != (
                1,
                2,
                24000,
            ):
                raise ValueError(f"WAV incompatible — {voice}")
            pcm = media.readframes(media.getnframes())
        entries[voice] = (pcm, 24000)
    return entries


def decode_call(raw):
    # Rewrap only PCM, without container metadata. No cuts, fades or silence removal.
    pcm = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-protocol_whitelist",
            "pipe",
            "-f",
            "matroska",
            "-i",
            "pipe:0",
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-t",
            "90",
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=raw,
        stdout=subprocess.PIPE,
        check=True,
        timeout=30,
    ).stdout
    if not pcm or len(pcm) >= 90 * 96000:
        raise ValueError("Enregistrement vide ou trop long.")
    return pcm, 48000


def seconds(ms):
    return f"{ms / 1000:.2f} s".replace(".", ",")


def waveform(pcm, count):
    samples = array("h", pcm)
    if sys.byteorder == "big":
        samples.byteswap()
    if len(samples) < count:
        raise ValueError("Échantillon trop court.")
    # Relative RMS bars, normalised per clip for display only.
    width = len(samples) / count
    amplitudes = []
    for i in range(count):
        part = samples[round(i * width) : round((i + 1) * width)]
        amplitudes.append(math.sqrt(sum(x * x for x in part) / len(part)))
    peak = max(amplitudes)
    if not peak:
        raise ValueError("Extrait silencieux.")
    bars = []
    for i, amplitude in enumerate(amplitudes):
        height = 1.4 + (amplitude / peak) ** 0.67 * 27
        bars.append(f"M{4 * i + 2} {30 - height:.1f}v{2 * height:.1f}")
    path = "".join(bars)
    return f'<svg viewBox="0 0 {4 * count} 60" preserveAspectRatio="none" aria-hidden="true"><path d="{path}"/></svg>'


def player(audio, title, size=86):
    pcm, rate = audio
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        w.writeframes(pcm)
    data = base64.b64encode(buffer.getvalue()).decode("ascii")
    duration = seconds(len(pcm) * 500 / rate)
    title = escape(title)
    shape = waveform(pcm, size)
    return f"""
    <div class="player" data-seconds="{len(pcm) / (2 * rate)}">
      <audio controls preload="none" aria-label="{title}" src="data:audio/wav;base64,{data}"></audio>
      <button class="play" aria-label="Écouter {title}">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3L21 12L6 21Z"/>
        <path d="M5 4H10V20H5ZM14 4H19V20H14Z"/></svg>
      </button>
      <div class="wave">{shape}<div class="elapsed">{shape}</div>
        <input aria-label="Position dans {title}" type="range" min="0" max="1000" value="0">
      </div>
      <span class="time">{duration}</span>
    </div>"""


def timing(trace):
    # Only emit known event names and numbers, never arbitrary trace data or transcripts.
    rows, marks, totals = [], [], []
    last = turn_end = None
    for event in trace:
        name = event["event"]
        if name not in EVENTS:
            continue
        ms = event.get("ms")
        if type(ms) is not int or not 0 <= ms < 100_000:
            raise ValueError(f"Horodatage invalide — {name}")
        rows.append(f"<li><span>{EVENTS[name]}</span><b>{ms} ms</b></li>")
        if name == "lastInput":
            last = ms
        elif name == "vad":
            turn_end = ms
        elif name == "signal":
            label = "Reprise" if totals else "Réponse"
            if last is None or turn_end is None or not last <= turn_end <= ms:
                raise ValueError("Repères micro et fin de parole incohérents.")
            totals.append(
                f"<tr><th>{label}</th><td>{ms - last} ms</td><td>{ms - turn_end} ms</td></tr>"
            )
            last = turn_end = None
        elif name == "barge_in":
            label = "Interruption"
        if name in {"signal", "barge_in"}:
            marks.append(
                f'<button data-ms="{ms}">{label} <b>{seconds(ms)}</b></button>'
            )
    if not totals:
        raise ValueError("Aucun signal de sortie dans la trace.")
    return f"""
    <div class="marks">{"".join(marks)}</div>
    <details><summary>Délais et chronologie</summary>
      <table><caption>Délai avant le premier signal de réponse</caption>
        <thead><tr><th>Tour</th><th>Depuis le dernier son</th><th>Depuis la fin détectée</th></tr></thead>
        <tbody>{"".join(totals)}</tbody>
      </table>
      <p>Le dernier son correspond au dernier bloc d’entrée dont le niveau RMS atteint 0,015.
      La seconde mesure exclut le temps de détection de la pause.</p>
      <h3>Depuis le début de la capture</h3><ol>{"".join(rows)}</ol>
      <p>Horloge du navigateur. Les repères de lecture sont approximatifs.
      Le signal Web Audio précède la sortie physique du haut-parleur.</p>
    </details>"""


def short_name(key):
    return profile(key)["name"].split(" · ")[0]


def conversation(folder, name, title):
    path = folder / f"{name}.json"
    trace = {}
    if name != "contact" or path.exists():
        trace = json.loads(read_local(path, 500_000))
        if not trace.get("sha256") or not trace.get("trace"):
            raise ValueError(f"Trace incomplète — {path.name}")
    data = read_local(folder / f"{name}.webm", 8_000_000, trace.get("sha256"))
    hero = name == "interruption"
    if hero:
        names = [e["event"] for e in trace["trace"]]
        if (
            names.count("signal") != 2
            or "barge_in" not in names
            or "drained" not in names
        ):
            raise ValueError("Interruption et reprise non confirmées.")
        intro = (
            f"{short_name(trace['caller'])} pose une question, puis coupe la parole à "
            f"{short_name(trace['agent'])}. Écoute le temps que prend Ollobu pour reprendre."
        )
    elif name == "bonjour":
        intro = f"{short_name(trace['caller'])} ouvre la conversation. Ollobu répond avec la voix {short_name(trace['agent'])}."
    elif any(e["event"] == "control" for e in trace.get("trace", [])):
        intro = "« Est-ce que tu m’entends ? » La commande locale déclenche une réponse prédéfinie, sur la même piste."
    else:
        intro = "La question et la réponse sont réunies sur une même piste."
    tag = "h1" if hero else "h3"
    subtitle = "<small>Conversation en français</small>" if hero else ""
    return f"""
    <article class="{"hero" if hero else "take"}">{subtitle}
      <{tag}>{title}</{tag}><p>{intro}</p>
      {player(decode_call(data), title, 210 if hero else 116)}
      {timing(trace["trace"]) if trace else ""}
    </article>"""


def card(voice, sample, letter=None):
    meta = profile(voice)
    name = short_name(voice)
    locale = LOCALES[meta["locale"]]
    badge = '<span class="mix">Mélange</span>' if meta["kind"] == "mix" else ""
    if letter:
        subtitle = (
            "Profil français de référence"
            if letter == "A"
            else "Mélange de Siwis et Michael"
        )
        heading = f'<span class="letter">{letter}</span>{name}'
        badge = ""
    else:
        subtitle = f"{locale} · {GENDERS[meta['gender']]}"
        heading = name
    return f"""
    <article class="sample" data-lang="{meta["lang"]}" data-gender="{meta["gender"]}" data-name="{name} {voice}">
      <div class="heading"><h3>{heading}</h3>{badge}</div>
      <span>{subtitle}</span>
      {player(sample, name)}
    </article>"""


def build(folder, calls=None):
    samples = catalogue(folder)
    head = "<h1>Le studio d’écoute</h1>"
    others = ""
    if calls:
        head = conversation(calls, "interruption", "Quand tu reprends la parole")
        others = conversation(calls, "bonjour", "Après le bonjour")
        if (calls / "contact.webm").exists():
            others += conversation(calls, "contact", "Premier contact")
        others = f'<section><h2>La réponse en entier</h2><div class="pair">{others}</div></section>'
    compare = card("ff_siwis", samples["ff_siwis"], "A") + card(
        "fr-nacre", samples["fr-nacre"], "B"
    )
    cards = "".join(card(voice, sample) for voice, sample in samples.items())
    languages = "".join(
        f'<button data-filter="{lang}" aria-pressed="false">{label}</button>'
        for lang, label in LANGUAGES.items()
    )
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; media-src data:; base-uri 'none'; form-action 'none'">
<title>Ollobu · Studio d’écoute V3</title><style>{CSS}</style></head>
<body><main>
<nav><strong><svg viewBox="0 0 36 36" aria-hidden="true"><path d="M8 16v4m5-9v14m5-19v24m5-17v10m5-7v4"/></svg>Ollobu</strong>
<span>Studio d’écoute · V3</span><a href="#catalogue">Catalogue ↓</a></nav>
{head}
<p class="intro">Voix synthétiques · Écoute hors ligne, sans accès au micro</p>
<section><h2>Deux timbres français</h2><p>« Bonjour, comment se passe ta journée ? »</p>
<div class="pair">{compare}</div></section>{others}
<section id="catalogue"><h2>Le catalogue vocal</h2>
<p>{len(BASE_VOICES)} profils Kokoro et deux mélanges. Chaque langue utilise une même phrase de test.</p>
<div class="filters">
<div role="group" aria-label="Langue"><button data-filter="" aria-pressed="true">Tout</button>{languages}</div>
<input type="search" aria-label="Rechercher une voix" placeholder="Nom d’une voix">
<select aria-label="Timbre"><option value="">Tous les timbres</option>
<option value="female">Féminin</option><option value="male">Masculin</option></select>
</div>
<p id="count" role="status">{len(samples)} extraits</p>
<div class="grid">{cards}</div>
</section>
<footer>Ollobu · Studio d’écoute V3
<p>Les extraits utilisent le modèle Kokoro-82M sous licence Apache 2.0. Nacre associe Siwis et Michael. Amber associe Heart et Bella.
La taille des ondes est ajustée à chaque extrait, sans modifier son niveau sonore.</p>
<p>Voix dérivée de la base SIWIS de J. Yamagishi, P.-E. Honnet, P. Garner et A. Lazaridis, University of Edinburgh.
CC BY 4.0 · DOI 10.7488/ds/1705. Les licences et les conditions d’usage figurent dans le dépôt.</p></footer>
</main><script>{SCRIPT}</script></body></html>"""


CSS = """
*{box-sizing:border-box}
:root{--ink:#132e2c;--green:#146a50;--muted:#4e6864;--line:#cfdbd3;--bright:#acfacb}
body{margin:0;color:var(--ink);background:#f4f5ef;font:16px/1.48 system-ui,sans-serif}
main{width:min(100%,1080px);padding:22px clamp(14px,4vw,36px) 48px;margin:auto}
button,a,summary,select{cursor:pointer;touch-action:manipulation}
button,input,select{font:inherit;color:inherit;min-width:0}
button,a{border:1px solid var(--line);border-radius:26px;background:none;padding:10px 15px;font-size:14px;font-weight:600}
button:hover,a:hover{border-color:currentColor}
:focus-visible{outline:3px solid #ca7735;outline-offset:3px}
nav,nav strong,.heading,nav a,.filters,.marks,.play,.letter{display:flex;align-items:center}
nav{gap:16px;padding-bottom:24px;color:var(--muted);font-size:14px}
nav strong{font-size:22px;gap:9px;letter-spacing:-.8px;color:var(--ink)}
nav svg{width:37px;stroke:var(--bright);stroke-width:2.6;stroke-linecap:round;border-radius:12px;background:var(--ink)}
nav a{margin-left:auto;color:var(--green);text-decoration:none}
.hero{background:radial-gradient(ellipse at 98% 0%,#285d4f,transparent 58%),#102f2c;color:#f4fff8;
  border-radius:30px;padding:clamp(20px,4.6vw,48px);--muted:#c0d8cf;--line:#44685e;--green:var(--bright)}
small,.intro,#count{font-size:13px;font-weight:600}
small{text-transform:uppercase;letter-spacing:1.9px;color:var(--bright)}
h1,h2,h3{letter-spacing:-.045em;line-height:1.08;margin:0;text-wrap:balance}
h1{font-size:clamp(36px,6.1vw,64px);max-width:16ch;margin-top:14px}
h2{font-size:clamp(26px,4vw,37px)}
h3{font-size:20px;letter-spacing:-.03em}
p{margin:10px 0 20px;color:var(--muted);max-width:69ch}
.hero p{margin:17px 0 24px}
.intro{margin:13px 0 0 4px;font-weight:500}
section{margin-top:42px}
.grid,.pair{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.pair{grid-template-columns:repeat(auto-fit,minmax(min(345px,100%),1fr));margin-top:18px;align-items:start}
.sample,.take{border:1px solid #dae2db;padding:21px;border-radius:20px;background:#fff;min-width:0}
.sample>span{display:block;color:var(--muted);font-size:14px;margin:6px 0 16px}
.heading{justify-content:space-between}
.heading h3{display:flex;gap:10px;align-items:center}
.letter{font-size:14px;border-radius:50%;width:30px;height:30px;justify-content:center;background:#cceddb;color:#236553}
.sample:nth-child(2) .letter{background:#ffdeca;color:#8b4b28}
.mix{color:var(--green);font-size:12px;font-weight:600}
.take p{font-size:15px}
.player>*:not(audio),.player.ready audio{display:none}
.player.ready{display:flex;align-items:center;gap:13px}
.player.ready>*:not(audio){display:flex}
audio{width:100%;height:45px}
.play{justify-content:center;flex:none;border:none;background:#d7f0e2;color:#144737;
  width:46px;height:46px;padding:12px}
.play svg{width:100%;fill:currentColor}
.play path+path,.playing .play path:first-child{display:none}
.playing .play path+path{display:block}
.play:hover,.playing .play{background:#176b51;color:white}
.hero .play{background:#ffdabf;color:#163532;width:66px;height:66px;padding:17px}
.hero .play:hover{background:#f6eece}
.wave{height:45px;flex:auto;position:relative;color:#97b9ad}
.wave svg,.wave input,.elapsed{position:absolute;width:100%;height:100%;inset:0}
.wave svg{stroke:currentColor;stroke-width:2.15;stroke-linecap:round}
.wave input{opacity:0;cursor:pointer;margin:0}
.wave:focus-within{outline:2px solid #ca7735}
.elapsed{clip-path:inset(0 100% 0 0);color:var(--green)}
.hero .wave{height:84px;color:#719d8e}
.time{color:var(--green);font-size:13px;font-weight:650;font-variant-numeric:tabular-nums;white-space:nowrap}
.marks,.filters{gap:9px;flex-wrap:wrap}
.marks{margin-top:22px}
.marks button{font-weight:500;padding:10px 13px}
.marks b{color:var(--green);margin-left:5px;font-weight:650;white-space:nowrap}
details{border-top:1px solid var(--line);margin-top:20px;color:var(--muted);font-size:14px}
details summary{padding-top:16px;font-weight:600}
details h3,caption{color:var(--green);font-size:16px;text-align:left;font-weight:650;letter-spacing:0;margin:20px 0 8px}
details p,.take details p{font-size:13px;margin:12px 0 4px}
table,ol{width:100%;font-variant-numeric:tabular-nums;border-collapse:collapse;list-style:none;padding:0}
th,td{text-align:right;font-size:14px;padding:7px 0;border-bottom:1px solid var(--line);width:35%}
th:first-child{text-align:left;width:30%}
td,li b{white-space:nowrap}
li{display:flex;justify-content:space-between;gap:6px;padding:5px 0;border-bottom:1px solid var(--line)}
.filters>div{display:flex;gap:6px;flex-wrap:wrap}
.filters [aria-pressed=true]{background:var(--ink);color:#fff;border-color:var(--ink)}
.filters input,.filters select{padding:10px 13px;border-radius:13px;background:white;border:1px solid var(--line);font-size:16px}
.filters input{margin-left:auto}
#count{margin:16px 0 10px}
footer{border-top:1px solid var(--line);padding-top:18px;margin-top:42px;font-size:13px;font-weight:600}
footer p{max-width:none;margin-bottom:8px;font-weight:400}
@media(max-width:940px){
  .grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .filters>div{width:100%}.filters input{flex:1}
}
@media(max-width:670px){
  main{padding-top:16px}nav{gap:7px;font-size:12px;padding-bottom:16px}
  nav strong{font-size:19px;gap:6px}nav svg{width:31px}
  nav a{padding:9px 10px;font-size:13px}
  .hero{border-radius:22px}.hero p{font-size:15px}.hero .play{width:50px;height:50px;padding:13px}
  .hero .wave{height:62px}.hero small{font-size:11px}
  .intro{font-size:12px}
  .marks{gap:6px}.marks button{font-size:13px;padding:11px 9px}
  section{margin-top:32px}.grid,.pair{grid-template-columns:1fr;gap:10px}
  .sample,.take{padding:17px}
  .filters input,.filters select{width:49%;padding-inline:7px}
  .filters button{font-size:13px;padding:11px 9px}
  th,td,li{font-size:12px}
}
@media(max-width:385px){
  nav span{max-width:85px}
  .filters button{padding-inline:7px}
  .filters>div{gap:4px}
}
"""

SCRIPT = """
let current;
for(const audio of document.querySelectorAll('audio')){
  const player=audio.parentElement, article=player.closest('article');
  const play=player.querySelector('.play'), slider=player.querySelector('input');
  const elapsed=player.querySelector('.elapsed'), time=player.querySelector('.time');
  const title=audio.getAttribute('aria-label');
  const seconds=v=>v.toFixed(2).replace('.',',')+' s';
  let frame;
  function paint(){
    if(!Number.isFinite(audio.duration)) return;
    const value=audio.currentTime/audio.duration;
    elapsed.style.clipPath='inset(0 '+(100-100*value)+'% 0 0)';
    slider.value=Math.round(1000*value);
    slider.setAttribute('aria-valuetext',seconds(audio.currentTime)+' sur '+seconds(audio.duration));
    time.textContent=seconds(audio.paused ? audio.duration : audio.currentTime);
  }
  function follow(){
    paint();
    if(!audio.paused) frame=requestAnimationFrame(follow);
  }
  function stop(){
    cancelAnimationFrame(frame);
    player.classList.remove('playing');
    play.setAttribute('aria-label','Écouter '+title);
    paint();
  }
  function fallback(){
    player.classList.remove('ready');
    audio.controls=true;
  }
  function start(){
    if(current && current!==audio) current.pause();
    current=audio;
    audio.play().catch(err=>{if(err.name!=='AbortError') fallback()});
  }
  play.onclick=()=>audio.paused ? start() : audio.pause();
  audio.onplay=()=>{
    if(audio.paused)return;
    if(current && current!==audio) current.pause();
    current=audio;
    player.classList.add('playing');
    play.setAttribute('aria-label','Pause · '+title);
    cancelAnimationFrame(frame);
    follow();
  };
  audio.onerror=fallback;
  audio.onpause=audio.onended=stop;
  audio.onloadedmetadata=audio.onseeked=paint;
  slider.oninput=()=>{
    const fraction=Number(slider.value)/1000;
    audio.currentTime=fraction*Number(player.dataset.seconds);
    paint();
  };
  for(const marker of article.querySelectorAll('[data-ms]')){
    marker.onclick=()=>{
      audio.currentTime=Number(marker.dataset.ms)/1000;
      start();
    };
  }
  player.classList.add('ready');
}
let lang='';
const search=document.querySelector('[type=search]'), gender=document.querySelector('select');
const cards=[...document.querySelectorAll('.grid article')];
const filters=[...document.querySelectorAll('[data-filter]')];
function filter(){
  let count=0;
  for(const card of cards){
    const data=card.dataset;
    card.hidden=!!((lang && lang!==data.lang) || (gender.value && gender.value!==data.gender)
      || !data.name.toLowerCase().includes(search.value.trim().toLowerCase()));
    if(!card.hidden) count++;
    else card.querySelector('audio').pause();
  }
  document.querySelector('#count').textContent=count ?
    count+' extrait'+(count>1?'s':'') : 'Aucun extrait. Essaie un autre nom ou timbre.';
}
for(const button of filters) button.onclick=()=>{
  lang=button.dataset.filter;
  for(const b of filters) b.setAttribute('aria-pressed',String(b===button));
  filter();
};
search.oninput=gender.onchange=filter;
filter();
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, required=True)
    parser.add_argument("--calls", type=Path, help="Omit for a voice-only gallery.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".html" or args.output.is_symlink():
        parser.error("La destination doit être un fichier .html ordinaire.")
    args.output.write_text(build(args.catalogue, args.calls), encoding="utf-8")
    print(
        f"{args.output.name} · {len(ALL_VOICES)} extraits · {args.output.stat().st_size} octets"
    )


if __name__ == "__main__":
    main()
