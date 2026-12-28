"""Local KittenTTS 2 profiles. No cloning, networking or runtime downloads.

Only metadata is needed by the front-end service. Inference runs inside the existing
serial TTS worker using the installed phonemizer and an explicit ONNX graph.
"""

import hashlib
import json
import os
import re
import unicodedata
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from . import world
from .device import speech_providers

REV = {
    "pico": "a5632deac7d92f6178db814d933eba746a97f2dc",
    "nano": "0843ae614780b04e4260c91b601e374c4b81250d",
    "mini": "8e89ae2a718ee4bb893c67d67657e520e6112faf",
}
VOCAB_V1 = (1313, "f96ba7baac25095152c28d9d23bca33685cd7411aad802f9fb1c9a3d2b06d046")
ASSETS = {
    "pico": {
        "kitten_tts_2_pico_fr.onnx": (
            7953526,
            "be95ec17285261d8bebdc2781ba3452539cd1e8aaa9b2122aec00d6b56a9aaf4",
        ),
        "voices_fr.npz": (
            2089952,
            "c5bc25dbe99e0e4823ff52a51edec5bfa06071790b048a928a020e3fbbd93e34",
        ),
        "vocab.json": VOCAB_V1,
    },
    "nano": {
        "kitten_tts_2_nano_fr.onnx": (
            17364795,
            "8fa2289b36fc15108801997a76df3c36c57cfc922c6b0276aa97e75299f904c6",
        ),
        "voices_fr.npz": (
            1567482,
            "0ea74dde2948acc3a5e7ebb664a2cbc0e7c6d021ffdaf3edbbb1707a35355c22",
        ),
        "vocab.json": VOCAB_V1,
    },
    "mini": {
        "kitten_tts_2_mini.onnx": (
            82711386,
            "fa821c1cdd8f7fbfdbd5d1cae0a767673871d62696b85af7db059a9bd26b42d2",
        ),
        "voices_fr.npz": (
            4179894,
            "df2f679a9b3b73b6b3cf14003a782804db1a22985f68f3912859598249dcd79e",
        ),
        "vocab.json": (
            1324,
            "b007200ac2a7973ac25c509f8346815076b9d9f33758cb0bfe4de99e2f58f851",
        ),
    },
}

# Distinct source rows, never interpolations or pitch-shifted aliases.
_NAMES = {
    "pico": (("Amélie", "Léa"), ("Théo", "Baptiste")),
    "nano": (("Juliette",), ("Gabriel", "Nicolas")),
    "mini": (
        ("Camille", "Chloé", "Manon"),
        ("Louis", "Antoine", "Julien", "Mathis", "Étienne"),
    ),
}
KITTEN_FR = {}
for pack, groups in _NAMES.items():
    for gender, names in zip(("female", "male"), groups, strict=True):
        for name in names:
            key = (
                unicodedata.normalize("NFD", name.lower())
                .encode("ascii", "ignore")
                .decode()
            )
            code = f"f{gender[0]}_{key}"
            KITTEN_FR[code] = {
                "id": code,
                "modelVoice": code,
                "name": f"{name} · {pack.capitalize()}",
                "provider": "kitten",
                "pack": pack,
                "lang": "fr",
                "locale": "fr-FR",
                "gender": gender,
                "kind": "native",
                "sources": [key],
                "license": "Apache-2.0",
            }


def enabled():
    selection = os.getenv("VOICE_KITTEN_FR", "0").strip().lower()
    if selection == "1":
        selection = "mini"
    return tuple(p for p in ASSETS if selection in (p, "all"))


def installed(base: Path):
    """Cheap inventory. The worker verifies checksums before decoding any bytes."""
    ready = set()
    for pack in enabled():
        try:
            root = base / "kitten-fr" / pack
            if all(
                (root / file).stat().st_size == size
                for file, (size, _) in ASSETS[pack].items()
            ):
                ready.add(pack)
        except OSError:
            pass
    return [dict(row) for row in KITTEN_FR.values() if row["pack"] in ready]


def checked_bytes(root, pack, name):
    size, digest = ASSETS[pack][name]
    with (root / name).open("rb") as f:
        blob = f.read(size + 1)
    if len(blob) != size or hashlib.sha256(blob).hexdigest() != digest:
        raise RuntimeError(f"Kitten {pack} · ressource invalide {name}")
    return blob


@lru_cache(maxsize=3)
def _load(base, pack, threads, device):
    # The cache contains model constants only. Neither request text nor sound.
    import espeakng_loader
    import numpy as np
    import onnxruntime as rt
    from phonemizer.backend import EspeakBackend
    from phonemizer.backend.espeak.wrapper import EspeakWrapper

    root = base / "kitten-fr" / pack
    vocab = json.loads(checked_bytes(root, pack, "vocab.json"))
    with np.load(
        BytesIO(checked_bytes(root, pack, "voices_fr.npz")), allow_pickle=False
    ) as archive:
        styles = {key: archive[key] for key in archive.files}
    if set(styles) != {
        v["sources"][0] for v in KITTEN_FR.values() if v["pack"] == pack
    }:
        raise RuntimeError("Profils Kitten incomplets")
    if any(
        v.shape != (510, 256) or v.dtype != np.float32 or not np.isfinite(v).all()
        for v in styles.values()
    ):
        raise RuntimeError("Profils Kitten invalides")
    graph = next(k for k in ASSETS[pack] if k.endswith(".onnx"))
    rt.disable_telemetry_events()
    opt = rt.SessionOptions()
    opt.intra_op_num_threads = threads
    opt.inter_op_num_threads = 1
    opt.add_session_config_entry("session.intra_op.allow_spinning", "0")
    providers = speech_providers(rt, opt)
    session = rt.InferenceSession(
        checked_bytes(root, pack, graph), sess_options=opt, providers=providers
    )
    if session.get_providers()[0] != providers[0]:
        raise RuntimeError("Fournisseur Kitten indisponible")
    session.disable_fallback()
    EspeakWrapper.set_library(espeakng_loader.get_library_path())
    EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
    phones = EspeakBackend(
        language="fr-fr",
        preserve_punctuation=True,
        with_stress=True,
        language_switch="remove-flags",
    )
    return session, vocab, styles, phones


def _groups(ipa, vocab):
    """Bound ONNX sequence lengths even when a short input expands to many sounds."""
    import numpy as np

    ipa = " ".join(ipa.split())
    if not ipa or len(ipa) > 2800 or not any(c.isalpha() and c in vocab for c in ipa):
        raise ValueError("Transcription phonétique invalide")
    while ipa:
        n = len(ipa) if len(ipa) <= 180 else ipa.rfind(" ", 0, 181)
        if n <= 0:
            raise ValueError("Mot trop long")
        ids = [vocab[c] for c in ipa[:n] if c in vocab]
        if not ids:
            raise ValueError("Phonèmes absents")
        # KittenTTS 2 ONNX interface, 0 boundaries and 10 end-of-phrase.
        yield np.asarray([[0, *ids, 10, 0]], dtype=np.int64)
        ipa = ipa[n:].lstrip()


def _nano_start(samples, first_frames):
    """Nano and multilingual Mini can voice the start marker. Cut only in a corroborated quiet valley."""
    import numpy as np

    # The graph predicts 25 ms per frame. Keep the final 50 ms of its start
    # marker and never remove audio on a prediction alone.
    if first_frames < 16 or first_frames * 600 >= len(samples):
        return 0
    prefix = samples[: first_frames * 600].reshape(-1, 600)
    power = np.mean(prefix**2, axis=1)
    for i in range(first_frames - 3, first_frames - 11, -1):
        if np.max(power[i - 2 : i + 1]) < 1e-5 and np.max(power[: i - 2]) > 1e-4:
            return (i - 1) * 600
    return 0


def _start_frames(pack, voice, times, ids, samples):
    # A quiet gap alone might be an intentional pause inside the sentence.
    # Require a full, consistent graph alignment before considering a trim.
    if (pack != "nano" and voice not in world.KIT) or times is None:
        return 0
    if (
        times.shape != ids.shape
        or times.dtype.kind not in "iu"
        or len(times) < 4
        or ids[0] != 0
        or (times <= 0).any()
        or (times > len(samples) // 600).any()
        or int(times.sum()) * 600 != len(samples)
    ):
        return 0
    return int(times[0])


def _pcm(samples, nano_frames=0, *, with_crop=False, quick=False):
    """Retain a quiet margin around speech. Never infer lip positions from it."""
    import numpy as np

    if (
        samples.ndim != 1
        or not 1 <= samples.size <= 4_000_000
        or not np.isfinite(samples).all()
    ):
        raise ValueError("Signal Kitten invalide")
    shift = _nano_start(samples, nano_frames) if nano_frames else 0
    samples = samples[shift:]
    # Keep 50 ms before and 95 ms after energy above -58 dBFS. The model's
    # durations are predictions, so use the waveform itself to protect consonants.
    active = np.flatnonzero(np.abs(samples) > 0.00125)
    if not active.size:
        raise ValueError("Signal Kitten silencieux")
    # Isolated spikes at the tensor boundaries can precede a word by 300 ms
    # or follow it by half a second. Only discard a remote, low-level edge
    # when sustained speech is present. Keep the original quiet margins.
    first, last = active[0], active[-1]
    chunks = samples[: samples.size // 120 * 120].reshape(-1, 120)
    voiced = np.flatnonzero(np.mean(chunks * chunks, axis=1) > 0.000001)
    if voiced.size >= 4:
        start, stop = 120 * voiced[0], 120 * (voiced[-1] + 1)
        if start - first > 2880 and np.max(np.abs(samples[:start])) < 0.012:
            first = start
        if last - stop > 2880 and np.max(np.abs(samples[stop:])) < 0.012:
            last = stop
    offset = int(max(0, first - 1200))
    if quick and first == active[0] and first >= 1200:
        # Keep at least 20 ms of attack. Never cut into a low consonant,
        # a detected boundary spike or the tail of the preceding segment.
        proposed = offset + 720
        if np.max(np.abs(samples[offset:proposed])) < 0.0002:
            offset = proposed
    speech = samples[offset : last + 2281]
    scale = min(1.0, 0.96 / np.max(np.abs(speech)))
    data = (speech * (scale * 32767)).astype("<i2").tobytes()
    return (data, shift + offset) if with_crop else data


def speak(base, text, voice, speed, threads):
    import numpy as np

    extended = voice in world.KIT or voice in world.MIXES
    profile = world.PROFILES[voice] if extended else KITTEN_FR[voice]
    pack = "mini" if extended else profile["pack"]
    if (extended and not world.active(voice)) or (
        not extended and pack not in enabled()
    ):
        raise ValueError("Voix Kitten désactivée")
    if not 0.25 <= speed <= 4 or len(text) > 1600:
        raise ValueError("Réglage Kitten invalide")
    session, vocab, bank, phones = _load(
        base, pack, threads, os.getenv("VOICE_DEVICE", "cpu")
    )
    if voice in world.KIT:
        bank, phones = world.kit_bank(world.root(base), profile["lang"])
    text = re.sub(r"[<>\[\]\x00-\x1f]+", " ", text)
    ipa = " ".join(phones.phonemize([text], strip=True))
    style = bank[profile["sources"][0]]
    if voice in world.MIXES:
        left, right = profile["weights"]
        style = (left * style + right * bank[profile["sources"][1]]) / 100
    from .alignment import PredictedAudio, predict

    symbols = {index: c for c, index in vocab.items()}
    alignment = []
    pcm = bytearray()
    quick = (
        pack == "pico"
        and os.getenv("VOICE_LOW_LATENCY") == "1"
        and os.getenv("VOICE_V17_PICO") == "1"
    )
    for ids in _groups(ipa, vocab):
        feed = {
            "input_ids": ids,
            "style": style[ids.size - 1 : ids.size],
            "speed": np.asarray([speed], dtype=np.float32),
        }
        outputs = session.run(["waveform", "durations"], feed)
        samples = outputs[0]
        times = outputs[1] if len(outputs) == 2 else None
        first = _start_frames(pack, voice, times, ids[0], samples)
        data, crop = _pcm(samples, first, with_crop=True, quick=quick and not pcm)
        start = len(pcm) // 2
        for a, b, phone in predict(ids[0], times, symbols, len(samples), data, crop):
            alignment.append((start + a, start + b, phone))
        pcm.extend(data)
        if len(pcm) > 8_000_000:
            raise ValueError("Signal Kitten trop long")
    result = PredictedAudio(pcm)
    result.alignment = tuple(alignment)
    return result
