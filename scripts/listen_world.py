"""Private offline sampler of verified synthetic recordings. No network or microphone."""

import argparse
import base64
import hashlib
import json
import subprocess
import sys
from array import array
from pathlib import Path

from engine import catalogue, world
from engine.audio import pcm_info
from engine.kitten import KITTEN_FR


def profiles():
    rows = {**KITTEN_FR, **world.PROFILES}
    for key in catalogue.ALL_VOICES:
        row = catalogue.profile(key)
        rows[row["modelVoice"]] = {**row, "provider": "kokoro"}
    for key, (name, lang, gender) in catalogue.EXTRA_VOICES.items():
        rows[key] = {
            "name": name,
            "lang": lang,
            "gender": gender,
            "kind": "native",
            "license": "Apache-2.0",
            "provider": "kokoro",
        }
    return rows


def encode(pcm):
    # Feed raw samples only. No file path or caller-supplied metadata enters the MP3.
    result = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "s16le",
            "-ar",
            "24000",
            "-ac",
            "1",
            "-i",
            "pipe:0",
            "-map_metadata",
            "-1",
            "-threads",
            "1",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-ac",
            "1",
            "-write_xing",
            "0",
            "-id3v2_version",
            "0",
            "-write_id3v1",
            "0",
            "-f",
            "mp3",
            "pipe:1",
        ],
        input=pcm,
        capture_output=True,
        check=True,
        timeout=30,
    )
    if not result.stdout.startswith(b"\xff"):
        raise ValueError("MP3 invalide")
    return "data:audio/mpeg;base64," + base64.b64encode(result.stdout).decode("ascii")


def levels(pcm):
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    bars = []
    for i in range(84):
        part = samples[i * len(samples) // 84 : (i + 1) * len(samples) // 84]
        bars.append((sum(x * x for x in part) / len(part)) ** 0.5)
    peak = max(bars)
    if peak <= 0:
        raise ValueError("Signal vide")
    return [4 + round(92 * (v / peak) ** 0.7) for v in bars]


def load_inputs(base, runs):
    catalog = profiles()
    expected = {
        "creations": set(world.MIXES),
        "kitten": set(world.KIT),
        "base": catalog.keys() - world.PROFILES.keys(),
    }
    identifiers = set()
    for pack, folder in (
        ("creations", runs / "creations"),
        ("base", base),
        ("kitten", runs / "kitten"),
        ("super", runs / "super"),
    ):
        path = folder / ("langues.json" if pack == "base" else "measurements.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        if pack == "base":
            records = data["results"]
            if any(
                data["phrases"][r["lang"]] != world.LANGS[r["lang"]][2] for r in records
            ):
                raise ValueError("Phrase inattendue")
        else:
            records = data["records"]
            if (
                data["pack"] != pack
                or data["expected"] != len(records)
                or data["received"] != len(records)
            ):
                raise ValueError("Série incomplète")
        if pack == "super":
            if {r["lang"] for r in records} != world.LANGS.keys() - {"zh"} or len(
                records
            ) != len(world.LANGS) - 1:
                raise ValueError("Langues Supertonic incomplètes")
        elif {r["voice"] for r in records} != expected[pack]:
            raise ValueError("Profils incomplets")
        for record in records:
            key = record["voice"]
            row = catalog[key]
            if (
                key in identifiers
                or "error" in record
                or (pack == "super" and key not in world.TONIC)
                or row["lang"] != record["lang"]
                or row["kind"] != record["kind"]
                or record.get("license", row["license"]) != row["license"]
            ):
                raise ValueError("Extrait inattendu")
            identifiers.add(key)
            source = (folder / (key + ".wav")).read_bytes()
            if hashlib.sha256(source).hexdigest() != record["sha256"]:
                raise ValueError(f"{key} · empreinte incorrecte")
            pcm, _ = pcm_info(source, 24000)
            if abs(len(pcm) / 48 - record["durationMs"]) > 1:
                raise ValueError(f"{key} · durée incohérente")
            yield {
                "id": key,
                "name": row["name"].split(" · ")[0],
                "lang": row["lang"],
                "gender": row["gender"],
                "kind": row["kind"],
                "provider": row["provider"],
                "license": row["license"],
                "duration": len(pcm) / 48000,
                "bars": levels(pcm),
                "src": encode(pcm),
            }


def build(base, runs, output):
    if output.suffix.lower() != ".html" or output.exists():
        raise ValueError("Choisir un nouveau fichier HTML")
    clips = list(load_inputs(base, runs))
    if {r["lang"] for r in clips} != world.LANGS.keys():
        raise ValueError("Certaines langues manquent")
    data = json.dumps(
        {"clips": clips, "languages": world.LANGS},
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    source = Path(__file__).with_suffix(".html.in").read_text(encoding="utf-8")
    if source.count("__WORLD__") != 1:
        raise ValueError("Modèle de page invalide")
    with output.open("x", encoding="utf-8") as file:
        file.write(source.replace("__WORLD__", data))
    print(
        len(clips),
        "extraits ·",
        len(world.LANGS),
        "langues ·",
        output.stat().st_size,
        "octets",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "base", type=Path, help="Dossier contenant langues.json et les WAV"
    )
    cli.add_argument(
        "runs", type=Path, help="Dossier contenant creations, kitten et super"
    )
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    build(args.base, args.runs, args.output)
