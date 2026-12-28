"""Opt-in languages and local TTS resources. Never fetch weights from the worker."""

import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path

MINI = "kitten-tts-2-mini"
SUPER = "supertonic-3"
REVISION = {
    MINI: ("KittenML", "8e89ae2a718ee4bb893c67d67657e520e6112faf"),
    SUPER: ("Supertone", "3cadd1ee6394adea1bd021217a0e650ede09a323"),
}
FILES = json.loads(
    Path(__file__).with_name("world-assets.json").read_text(encoding="utf-8")
)
BASE_LANGS = frozenset(("fr", "en", "zh"))
# Localized public test lines. Never read or pre-generate as conversation replies.
LANGS = {
    "fr": (
        "Français",
        "French",
        "Bonjour, votre commande est prête pour la livraison.",
    ),
    "en": ("Anglais", "English", "Good morning, your order is ready for delivery."),
    "zh": ("Mandarin", "Mandarin Chinese", "你好，你的订单已经准备好了。"),
    "de": (
        "Allemand",
        "German",
        "Guten Tag, Ihre Bestellung ist bereit für die Lieferung.",
    ),
    "es": ("Espagnol", "Spanish", "Buenos días, el pedido está listo para la entrega."),
    "it": ("Italien", "Italian", "Buongiorno, il tuo ordine è pronto per la consegna."),
    "pt": (
        "Portugais",
        "Portuguese",
        "Bom dia, o seu pedido está pronto para entrega.",
    ),
    "hi": ("Hindi", "Hindi", "नमस्ते, आपका सामान तैयार है।"),
    "ko": ("Coréen", "Korean", "안녕하세요, 주문하신 상품이 준비되었습니다."),
    "ja": (
        "Japonais",
        "Japanese",
        "こんにちは、ご注文の商品を発送する準備ができました。",
    ),
    "ar": ("Arabe", "Arabic", "مرحبًا، طلبك جاهز للتسليم."),
    "bg": ("Bulgare", "Bulgarian", "Здравейте, вашата поръчка е готова за доставка."),
    "cs": ("Tchèque", "Czech", "Dobrý den, vaše objednávka je připravena k doručení."),
    "da": ("Danois", "Danish", "Hej, din ordre er klar til levering."),
    "el": ("Grec", "Greek", "Γεια σας, η παραγγελία σας είναι έτοιμη για παράδοση."),
    "et": (
        "Estonien",
        "Estonian",
        "Tere, teie tellimus on kohaletoimetamiseks valmis.",
    ),
    "fi": ("Finnois", "Finnish", "Hei, tilauksesi on valmis toimitettavaksi."),
    "hr": ("Croate", "Croatian", "Dobar dan, vaša narudžba je spremna za dostavu."),
    "hu": ("Hongrois", "Hungarian", "Jó napot, a rendelése készen áll a szállításra."),
    "id": (
        "Indonésien",
        "Indonesian",
        "Selamat pagi, pesanan Anda siap untuk dikirim.",
    ),
    "lt": ("Lituanien", "Lithuanian", "Sveiki, jūsų užsakymas paruoštas pristatymui."),
    "lv": ("Letton", "Latvian", "Labdien, jūsu pasūtījums ir gatavs piegādei."),
    "nl": ("Néerlandais", "Dutch", "Goedendag, uw bestelling is klaar voor bezorging."),
    "pl": ("Polonais", "Polish", "Dzień dobry, zamówienie jest gotowe do wysyłki."),
    "ro": ("Roumain", "Romanian", "Bună ziua, comanda este pregătită pentru livrare."),
    "ru": ("Russe", "Russian", "Здравствуйте, ваш заказ готов к отправке."),
    "sk": (
        "Slovaque",
        "Slovak",
        "Dobrý deň, vaša objednávka je pripravená na doručenie.",
    ),
    "sl": (
        "Slovène",
        "Slovenian",
        "Dober dan, vaše naročilo je pripravljeno za dostavo.",
    ),
    "sv": ("Suédois", "Swedish", "Hej, din beställning är klar för leverans."),
    "tr": ("Turc", "Turkish", "Merhaba, siparişiniz teslimata hazır."),
    "uk": ("Ukrainien", "Ukrainian", "Вітаю, ваше замовлення готове до відправлення."),
    "vi": (
        "Vietnamien",
        "Vietnamese",
        "Xin chào, đơn hàng của bạn đã sẵn sàng để giao.",
    ),
}
# Published source rows, including names shared across languages. Never count
# a translated preset or a speaking style as a new person.
SHARED = ("eleanor martha serena iris grace edith diana", "otis vincent")
PAIRS = {
    "de": ("lena greta", "jonas felix"),
    "es": ("lucia carmen", "javier diego"),
    "it": ("giulia chiara", "marco luca"),
    "pt": ("beatriz camila", "rafael thiago"),
    "ru": ("anastasia natasha", "dmitri ivan"),
    "da": ("freja", "mads rasmus"),
    "fi": ("aino helmi", "eero juho ville"),
    "nl": ("sanne fenna", "daan bram joris"),
    "sv": ("astrid elsa", "oskar"),
    "tr": ("elif zeynep", ""),
}
# The first character remains compatible with the host for existing languages.
PREFIX = {"fr": "f", "en": "a", "es": "e", "it": "i", "pt": "p", "hi": "h", "ja": "j"}
STYLES = tuple(letter + str(i) for letter in "FM" for i in range(1, 6))
KIT = {}
TONIC = {}


def _entry(code, name, lang, gender, provider, source):
    return {
        "id": code,
        "modelVoice": code,
        "name": name,
        "lang": lang,
        "locale": "pt-BR" if lang == "pt" and provider == "kitten" else lang,
        "gender": gender,
        "provider": provider,
        "sources": [source],
        "license": "Apache-2.0" if provider == "kitten" else "OpenRAIL-M",
        "kind": "native" if provider == "kitten" else "preset",
        "experimental": True,
    }


def _populate():
    for lang, groups in PAIRS.items():
        for number, gender in enumerate(("female", "male")):
            names = groups[number].split()
            if lang in {"de", "es", "it", "pt", "ru"}:
                names += SHARED[number].split()
            for name in names:
                code = f"{PREFIX.get(lang, 'k')}{gender[0]}_kit_{lang}_{name}"
                KIT[code] = _entry(
                    code, name.capitalize(), lang, gender, "kitten", name
                )
    for lang in sorted(LANGS.keys() - {"zh"}):
        for style in STYLES:
            gender = "female" if style[0] == "F" else "male"
            code = f"{PREFIX.get(lang, 's')}{gender[0]}_st_{lang}_{style.lower()}"
            TONIC[code] = _entry(
                code, "Studio " + style, lang, gender, "supertonic", style
            )


_populate()
# Original synthetic recipes. Weights apply to style vectors from the same
# licensed model, never to user audio. Mix rows have their own distinct IDs.
MIXES = {}
for uid, name, gender, sources, weights in [
    ("ff_seve", "Sève", "female", ["chloe", "manon"], [64, 36]),
    ("fm_silex", "Silex", "male", ["louis", "julien"], [69, 31]),
]:
    MIXES[uid] = {
        **_entry(uid, name, "fr", gender, "kitten", sources[0]),
        "sources": sources,
        "weights": weights,
        "locale": "fr-FR",
        "kind": "mix",
        "pack": "mini",
    }

PROFILES = {**KIT, **TONIC, **MIXES}


def languages():
    value = os.getenv("VOICE_WORLD", "").strip()
    if value == "all":
        return set(LANGS)
    return {s.strip() for s in value.split(",")}.intersection(LANGS)


def supports(code):
    return code in BASE_LANGS or code in languages()


def can_call(lang, state, host):
    if lang == "auto" or lang in BASE_LANGS:
        return True
    return (
        lang in languages()
        and not getattr(state, "workspace", None)
        and (host is not None or getattr(state.providers, "llm", None) == "local")
    )


def active(key):
    row = PROFILES[key]
    if row["lang"] not in languages():
        return False
    if key in MIXES:
        return os.getenv("VOICE_CREATIONS") == "1"
    if key in KIT:
        return os.getenv("VOICE_WORLD_KITTEN") == "1"
    return os.getenv("VOICE_SUPERTONIC") == "1"


def root(base):
    return Path(os.getenv("VOICE_WORLD_DIR") or Path(base) / "world")


def check_file(folder, pack, file):
    length, digest = FILES[pack][file]
    p = folder / pack / file
    if p.stat().st_size == length:
        with p.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == digest:
                return p
    raise ValueError(f"Fichier vocal non conforme · {pack}/{file}")


def installed(base):
    if not languages():
        return []
    folder = root(base)

    def present(path, size):
        try:
            return path.is_file() and path.stat().st_size == size
        except OSError:
            return False

    available = set()
    if os.getenv("VOICE_WORLD_KITTEN") == "1" or os.getenv("VOICE_CREATIONS") == "1":
        from .kitten import ASSETS

        if all(
            present(base / "kitten-fr" / "mini" / file, meta[0])
            for file, meta in ASSETS["mini"].items()
        ):
            available = {"fr"} | {
                lang
                for lang in PAIRS
                if present(
                    folder / MINI / f"voices_{lang}.npz",
                    FILES[MINI][f"voices_{lang}.npz"][0],
                )
            }
    super_ok = os.getenv("VOICE_SUPERTONIC") == "1" and all(
        present(folder / SUPER / file, meta[0]) for file, meta in FILES[SUPER].items()
    )
    return [
        dict(row)
        for code, row in PROFILES.items()
        if active(code)
        and (row["lang"] in available if code in KIT or code in MIXES else super_ok)
    ]


def preflight(base):
    """Stop configured workers before serving a partial or corrupt optional pack."""
    requested = {key for key in PROFILES if active(key)}
    if not requested:
        return
    if requested != {row["id"] for row in installed(base)}:
        raise RuntimeError(
            "Pack multilingue incomplet. Vérifiez le dossier des modèles et les packs activés."
        )
    folder = root(base)
    if requested.intersection(TONIC):
        for file in FILES[SUPER]:
            check_file(folder, SUPER, file)
    if requested.intersection(KIT) or requested.intersection(MIXES):
        from .kitten import ASSETS, checked_bytes

        for file in ASSETS["mini"]:
            checked_bytes(base / "kitten-fr" / "mini", "mini", file)
        for lang in {KIT[key]["lang"] for key in requested.intersection(KIT)}:
            check_file(folder, MINI, f"voices_{lang}.npz")


@lru_cache(maxsize=10)
def kit_bank(folder, lang):
    import espeakng_loader
    import numpy as np
    from phonemizer.backend import EspeakBackend
    from phonemizer.backend.espeak.wrapper import EspeakWrapper

    path = check_file(folder, MINI, f"voices_{lang}.npz")
    with np.load(path, allow_pickle=False) as archive:
        bank = {k: archive[k] for k in archive.files}
    expected = {row["sources"][0] for row in KIT.values() if row["lang"] == lang}
    if set(bank) != expected or any(
        v.shape != (510, 256) or v.dtype != np.float32 or not np.isfinite(v).all()
        for v in bank.values()
    ):
        raise ValueError("Banque de voix incomplète")
    EspeakWrapper.set_library(espeakng_loader.get_library_path())
    EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
    phones = EspeakBackend(
        language="pt-br" if lang == "pt" else lang,
        preserve_punctuation=True,
        with_stress=True,
        language_switch="remove-flags",
    )
    return bank, phones


@lru_cache(maxsize=1)
def _load_super(folder, threads):
    import onnxruntime as rt

    from .device import policy

    if policy()["tts"] != "cpu":
        raise RuntimeError("Supertonic est réservé au profil CPU testé")
    for file in FILES[SUPER]:
        check_file(folder, SUPER, file)
    from supertonic import TTS

    rt.disable_telemetry_events()
    model = TTS(
        model=SUPER,
        model_dir=folder / SUPER,
        auto_download=False,
        intra_op_num_threads=threads,
        inter_op_num_threads=1,
    )
    if model.sample_rate != 44100:
        raise ValueError("Fréquence Supertonic inattendue")
    return model


@lru_cache(maxsize=1)
def _filter():
    # 80 fractional delays for 44.1 -> 24 kHz. Windowed low pass at 11 kHz.
    import numpy as np

    dx = np.arange(-39, 41)[None, :] - np.arange(80)[:, None] / 80
    kernel = np.sinc(dx * 22000 / 44100) * np.kaiser(80, 7.5)
    return (kernel / kernel.sum(axis=1, keepdims=True)).astype(np.float32)


def downsample(signal):
    import numpy as np

    taps = _filter()
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(signal, (39, 40)), 80)
    out = np.empty((len(signal) * 80 + 146) // 147, dtype=np.float32)
    for start in range(0, len(out), 4096):
        end = min(start + 4096, len(out))
        pos = np.arange(start, end) * 147
        out[start:end] = np.einsum("ij,ij->i", windows[pos // 80], taps[pos % 80])
    return out


def tonic_audio(base, text, voice, speed, threads):
    import numpy as np

    if not active(voice) or not 0.7 <= speed <= 2:
        raise ValueError("Voix ou débit Supertonic indisponible")
    profile = TONIC[voice]
    text = " ".join(text.translate(str.maketrans("<>[]", "    ")).split())
    if not text or len(text) > 1000:
        raise ValueError("Texte invalide")
    tts = _load_super(root(base), threads)
    style = tts.get_voice_style(profile["sources"][0])
    audio, _ = tts.synthesize(
        text=text, voice_style=style, lang=profile["lang"], speed=speed, total_steps=5
    )
    x = np.asarray(audio).reshape(-1)
    if not x.size or x.size > 7_350_000 or not np.isfinite(x).all():
        raise ValueError("Signal Supertonic invalide")
    pcm = downsample(x)
    if np.max(np.abs(pcm)) < 0.0001:
        raise ValueError("Silence Supertonic")
    return np.rint(np.clip(pcm, -0.98, 0.98) * 32767).astype("<i2").tobytes()
