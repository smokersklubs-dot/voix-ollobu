"""Generate and validate the installed Kokoro catalogue over local HTTP."""

import argparse
import asyncio
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import aiohttp
import numpy as np

from engine.audio import pcm_info, wav
from engine.catalogue import ALL_VOICES, BASE_VOICES, profile as metadata
from engine.isolate import offline
from engine.local import local_url
from engine.prosody import contextual_rate, intent
from engine.tts import synthesize, voices
from scripts.models import FILES, verify

TEXT = {
    "fr": "Bonjour, comment se passe ta journée ?",
    "en": "Hello, how is your day going?",
    "zh": "你好，你今天过得怎么样？",
}


def check_vectors(path):
    """Verify provenance before opening the numeric pack in an offline thread."""
    offline()
    _, size, digest = FILES["voices-v1.0.bin"]
    verify(path, size, digest)
    fingerprints = set()
    with np.load(path, allow_pickle=False) as bank:
        for voice in BASE_VOICES:
            vector = bank[voice]
            if vector.shape != (510, 1, 256) or not np.isfinite(vector).all():
                raise ValueError(f"Vecteur invalide pour {voice}")
            fingerprints.add(hashlib.sha256(vector.tobytes()).digest())
    if len(fingerprints) != len(BASE_VOICES):
        raise ValueError("Vecteurs vocaux identiques")
    return len(fingerprints)


def verify_catalogue(folder, pack):
    with ThreadPoolExecutor(1, initializer=offline) as pool:
        count = pool.submit(check_vectors, pack).result()
    rows = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if len(rows) != len(ALL_VOICES) or {r["id"] for r in rows} != set(ALL_VOICES):
        raise ValueError("Catalogue incomplet")
    hashes = set()
    for row in rows:
        voice = row["id"]
        name = voice + ".wav"
        path = folder / name
        if row["file"] != name or path.is_symlink() or path.stat().st_size > 500000:
            raise ValueError("Fichier audio invalide")
        raw = path.read_bytes()
        canonical, stats = measure([raw])
        expected = {**metadata(voice), **stats, "text": TEXT[row["lang"]]}
        if (
            canonical != raw
            or any(row[k] != v for k, v in expected.items())
            or stats["sha256"] in hashes
        ):
            raise ValueError(f"Contrôle négatif pour {voice}")
        hashes.add(stats["sha256"])
    return {"distinctVectors": count, "distinctWav": len(hashes)}


def measure(parts):
    raw = b"".join(pcm_info(p, 24000)[0] for p in parts)
    x = np.frombuffer(raw, dtype="<i2").astype(np.float64)
    voiced = np.flatnonzero(np.abs(x) >= 104)
    if len(x) < 7200 or len(x) > 240000 or not voiced.size:
        raise ValueError("Échantillon vide ou durée anormale")
    rms = float(np.sqrt(np.mean(x**2)))
    peak = float(np.abs(x).max())
    if rms < 120 or peak >= 32767:
        raise ValueError("Niveau vocal insuffisant ou saturé")
    sound = wav(raw, 24000)
    return sound, {
        "durationMs": round(len(x) / 24, 1),
        "firstSignalMs": round(int(voiced[0]) / 24, 1),
        "trailingQuietMs": round((len(x) - 1 - int(voiced[-1])) / 24, 1),
        "rateHz": 24000,
        "peakDbfs": round(float(20 * np.log10(peak / 32768)), 2),
        "rmsDbfs": round(float(20 * np.log10(rms / 32768)), 2),
        "samplesAtLimit": 0,
        "sha256": hashlib.sha256(sound).hexdigest(),
    }


async def run(folder):
    base = local_url(os.environ["VOICE_KOKORO_URL"])
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4)) as session:
        async with session.get(base + "/v1/audio/voices", allow_redirects=False) as r:
            if r.status != 200:
                raise RuntimeError("Catalogue absent")
            actual = {v["id"] for v in (await r.json())["voices"]}
    catalogue = [v for v in voices() if v["provider"] == "kokoro" and v["available"]]
    if {v["id"] for v in catalogue} != set(ALL_VOICES) or {
        v["modelVoice"] for v in catalogue
    } != actual:
        raise RuntimeError(
            "Le serveur et le studio doivent exposer tous les profils approuvés"
        )
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = []
    hashes = set()
    for profile in catalogue:
        voice = profile["id"]
        text = TEXT[profile["lang"]]
        t0 = perf_counter()
        parts = []
        async for w in synthesize(text, voice):
            if not parts:
                first = perf_counter()
            parts.append(w)
        elapsed = perf_counter() - t0
        data, stats = measure(parts)
        if stats["sha256"] in hashes:
            raise RuntimeError(f"Doublon WAV inattendu pour {voice}")
        hashes.add(stats["sha256"])
        name = voice + ".wav"
        (folder / name).write_bytes(data)
        report.append(
            {
                **profile,
                **stats,
                "title": profile["name"],
                "file": name,
                "text": text,
                "style": "neutral",
                "intent": intent(text),
                "speed": contextual_rate(text, 1.0, "neutral"),
                "firstWavMs": round(1000 * (first - t0), 1),
                "totalMs": round(1000 * elapsed, 1),
                "rtf": round(elapsed * 1000 / stats["durationMs"], 4),
            }
        )
        print(voice, stats["durationMs"], stats["peakDbfs"], flush=True)
    (folder / "manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Relire les WAV, le manifeste et les vecteurs hors ligne",
    )
    parser.add_argument(
        "--pack",
        type=Path,
        default=Path(os.getenv("MODEL_DIR", "models")) / "voices-v1.0.bin",
    )
    args = parser.parse_args()
    if args.check:
        print(json.dumps(verify_catalogue(args.out, args.pack)))
    else:
        asyncio.run(run(args.out))
