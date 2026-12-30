"""Private, offline French listening room. No user-supplied markup is copied."""

import argparse
import base64
import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path

import numpy as np

from engine.audio import pcm_info, wav
from engine.catalogue import ALIASES, ALL_VOICES, EXTRA_VOICES
from engine.prosody import render_intonation
from engine.kitten import KITTEN_FR
from engine.levels import balance, voice_gain
from scripts.calibrate_kitten_levels import HOLDOUT


class ReferenceAudio(HTMLParser):
    """Import just the two named MPEG streams of the optional V2 comparison."""

    def __init__(self):
        super().__init__()
        self.audio = {}

    def handle_starttag(self, tag, attrs):
        if tag != "audio":
            return
        fields = dict(attrs)
        label = fields.get("aria-label")
        if label not in ("Siwis", "Nacre"):
            return
        prefix = "data:audio/mpeg;base64,"
        src = fields.get("src") or ""
        if label in self.audio or not src.startswith(prefix) or len(src) > 2_000_000:
            raise ValueError("Extrait V2 invalide")
        blob = base64.b64decode(src[len(prefix) :], validate=True)
        if not (
            blob.startswith(b"ID3")
            or (len(blob) > 1 and blob[0] == 255 and blob[1] & 224 == 224)
        ):
            raise ValueError("MPEG attendu")
        self.audio[label] = src


def excerpt(folder, voice, key):
    tracks = {}
    for branch in ("raw", "balanced"):
        path = folder / f"{voice}-{key}-{branch}.wav"
        data = path.read_bytes()
        pcm, _ = pcm_info(data, 24000)
        if branch == "raw":
            expected = balance(pcm, voice_gain(voice))
            styled = render_intonation(
                pcm, HOLDOUT[key], "warm" if key == "pause" else "lively"
            )
            if len(styled) != len(pcm):
                raise ValueError("Durée différente")
            expressive = balance(styled, voice_gain(voice))
            tracks["expressive"] = "data:audio/wav;base64," + base64.b64encode(
                wav(expressive, 24000)
            ).decode("ascii")
        elif pcm != expected:
            raise ValueError(f"{path.name} ne correspond pas au réglage courant")
        tracks[branch] = "data:audio/wav;base64," + base64.b64encode(data).decode(
            "ascii"
        )
    samples = np.frombuffer(expected, dtype="<i2").astype(float)
    rms = [float(np.sqrt(np.mean(chunk**2))) for chunk in np.array_split(samples, 82)]
    scale = max(rms)
    if not scale:
        raise ValueError("Signal vide")
    return dict(
        tracks,
        duration=round(len(samples) / 24000, 2),
        bars=[round(85 * (x / scale) ** 0.65) + 4 for x in rms],
    )


def round_trips(folder):
    """Include only WAVs with known identifiers and matching measured hashes."""
    if not folder:
        return []
    report = json.loads((folder / "langues.json").read_text(encoding="utf-8"))
    labels = {
        ALIASES.get(k, k): v[0] for k, v in {**ALL_VOICES, **EXTRA_VOICES}.items()
    }
    labels.update({k: v["name"].split(" · ")[0] for k, v in KITTEN_FR.items()})
    rows = []
    for row in report["results"]:
        voice, lang = row["voice"], row["lang"]
        if "error" in row:
            continue
        label = labels[voice]
        recording = (folder / (voice + ".wav")).read_bytes()
        if hashlib.sha256(recording).hexdigest() != row["sha256"]:
            raise ValueError("Extrait différent du test")
        pcm_info(recording, 24000)
        rows.append(
            dict(
                id=voice,
                lang=lang,
                label=label,
                phrase=report["phrases"][lang],
                heard=row["heard"],
                exact=row["exact"],
                audio="data:audio/wav;base64,"
                + base64.b64encode(recording).decode("ascii"),
            )
        )
    return rows


def build(folder, output, reference=None, world=None):
    if output.suffix.lower() != ".html":
        raise ValueError("Fichier HTML attendu")
    clips = []
    for voice, profile in KITTEN_FR.items():
        clips.append(
            dict(
                id=voice,
                name=profile["name"].split(" · ")[0],
                pack=profile["pack"].capitalize(),
                gender=profile["gender"],
                samples={key: excerpt(folder, voice, key) for key in HOLDOUT},
            )
        )
    old = ReferenceAudio()
    if reference:
        old.feed(reference.read_text(encoding="utf-8"))
        old.close()
        if len(old.audio) != 2:
            raise ValueError("Extraits Siwis et Nacre introuvables dans la référence")
    payload = json.dumps(
        dict(
            clips=clips, phrases=HOLDOUT, reference=old.audio, world=round_trips(world)
        ),
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    source = Path(__file__).with_suffix(".html.in").read_text(encoding="utf-8")
    with output.open("x", encoding="utf-8") as file:
        file.write(source.replace("__VOICE_DATA__", payload))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--v2", type=Path)
    parser.add_argument("--world", type=Path)
    args = parser.parse_args()
    build(args.folder, args.output, args.v2, args.world)
