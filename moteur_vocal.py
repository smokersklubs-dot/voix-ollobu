"""Moteur vocal complet de Bernard : écouter, comprendre, répondre, parler.

Comme un assistant vocal moderne, en pièces remplaçables :

    micro -> oreilles (Whisper) -> cerveau (modèle IA) -> voix (Piper,
    Kokoro ou service neuronal) -> haut-parleur

Ce module est le chef d'orchestre de la voix :
- découpage du texte en phrases, pour parler sans attendre la fin
- profils de voix : nom, langue, vitesse, ton, fournisseur
- cache audio : une phrase déjà dite n'est pas régénérée
- détection de parole simple, pour savoir quand Bernard parle
- interruption : Bernard peut couper la voix en parlant
- journal de latence : mesurer le temps de chaque étape

Fournisseurs, au choix, clés hors du code :
- local gratuit : Whisper (oreilles) + Piper ou Kokoro (voix), comme
  dans le dépôt grok-sklubs de Bernard
- service neuronal : voix très naturelle, clé VOIX_API_CLE

Voir GUIDE_MOTEUR_VOCAL.md pour tout le système, étape par étape.
"""
import hashlib
import json
import os
import re
import struct
import time
import wave
from datetime import datetime

DOSSIER = os.path.dirname(os.path.abspath(__file__))
DOSSIER_AUDIO = os.path.join(DOSSIER, "documents", "audio")
FICHIER_PROFILS = os.path.join(DOSSIER, "voix_profils.json")

PROFILS_DEFAUT = {
    "bernard": {
        "nom": "Voix de l'outil de Bernard",
        "langue": "fr-FR",
        "fournisseur": "piper",          # piper, kokoro ou neuronal
        "voix": "fr_FR-siwis-medium",
        "vitesse": 1.0,
        "ton": "chaud et clair",
    },
    "collaboratrice": {
        "nom": "Voix pour la Chine",
        "langue": "zh-CN",
        "fournisseur": "piper",
        "voix": "zh_CN-huayan-medium",
        "vitesse": 1.0,
        "ton": "clair et poli",
    },
}


def phrases_en_flux(fragments, interrompu=lambda: False):
    """Découpage incrémental. Une frontière occidentale attend son espace
    pour ne pas couper un nombre décimal entre deux fragments.
    """
    tampon = ""
    for fragment in fragments:
        if interrompu():
            return
        if not isinstance(fragment, str):
            raise TypeError("fragment vocal invalide")
        for caractere in fragment:
            if interrompu():
                return
            if caractere.isspace() and tampon.endswith((".", "!", "?", "…")):
                if tampon.strip():
                    yield tampon.strip()
                tampon = ""
            if not tampon and caractere.isspace():
                continue
            tampon += caractere
            if caractere in "。！？":
                yield tampon.strip()
                tampon = ""
            elif len(tampon) > 180:
                limite = tampon.rfind(",", 60, 180) + 1
                if not limite:
                    limite = tampon.rfind(" ", 0, 180) + 1
                # Mots très longs, URL et langues sans espaces.
                limite = limite or 180
                yield tampon[:limite].strip()
                tampon = tampon[limite:].lstrip()
    if tampon.strip() and not interrompu():
        yield tampon.strip()


def decouper_phrases(texte):
    return list(phrases_en_flux([texte]))


def charger_profils():
    if os.path.exists(FICHIER_PROFILS):
        with open(FICHIER_PROFILS, encoding="utf-8") as f:
            return json.load(f)
    return dict(PROFILS_DEFAUT)


def decrire_profils():
    lignes = ["Profils de voix de ton moteur :"]
    for cle, profil in charger_profils().items():
        lignes.append(
            f"- {cle} : {profil['nom']}, {profil['langue']}, "
            f"fournisseur {profil['fournisseur']}, voix {profil['voix']}, "
            f"vitesse {profil['vitesse']}, ton {profil['ton']}"
        )
    return "\n".join(lignes)


def chemin_cache(texte, profil):
    empreinte = hashlib.sha256(
        f"{profil['fournisseur']}|{profil['voix']}|{profil['vitesse']}|{texte}".encode()
    ).hexdigest()[:16]
    return os.path.join(DOSSIER_AUDIO, f"cache-{empreinte}.mp3")


def energie_audio(chemin_wav):
    """Énergie moyenne d'un .wav : sert à détecter si quelqu'un parle."""
    with wave.open(chemin_wav, "rb") as fichier:
        largeur = fichier.getsampwidth()
        brut = fichier.readframes(fichier.getnframes())
    if largeur != 2 or not brut:
        return 0.0
    echantillons = struct.unpack(f"<{len(brut) // 2}h", brut)
    return sum(abs(e) for e in echantillons) / len(echantillons) / 32768


def quelqu_un_parle(chemin_wav, seuil=0.02):
    return energie_audio(chemin_wav) > seuil


class MoteurVocal:
    """La boucle vocale : écouter, réfléchir, parler, être interrompu."""

    def __init__(self, profil="bernard"):
        self.profil = charger_profils().get(profil, PROFILS_DEFAUT["bernard"])
        self.parle = False
        self.interrompu = False
        self.journal = []

    def _mesurer(self, etape, debut):
        self.journal.append({
            "etape": etape,
            "secondes": round(time.time() - debut, 3),
            "date": datetime.now().isoformat(timespec="seconds"),
        })

    def _etape(self, phrase):
        cache = chemin_cache(phrase, self.profil)
        return {"phrase": phrase, "cache": cache, "deja_generee": os.path.exists(cache)}

    def preparer_reponse_vocale(self, texte):
        debut = time.time()
        plan = [self._etape(p) for p in decouper_phrases(texte)]
        self._mesurer("preparation", debut)
        return plan

    def reponse_en_flux(self, texte, historique=None):
        """Émet les segments prêts à synthétiser, sans enregistrer le contenu."""
        from cerveau_local import reflechir_flux
        self.interrompu = False
        debut = time.monotonic()
        flux = reflechir_flux(texte, historique)
        try:
            for i, phrase in enumerate(phrases_en_flux(flux, lambda: self.interrompu)):
                if self.interrompu:
                    return
                if i == 0:
                    self.journal.append({"etape": "premier_segment_texte",
                                         "secondes": round(time.monotonic()-debut, 4),
                                         "date": datetime.now().isoformat(timespec="seconds")})
                yield self._etape(phrase)
                if self.interrompu:
                    return
        finally:
            flux.close()

    def decrire_plan(self, texte):
        plan = self.preparer_reponse_vocale(texte)
        lignes = [f"Plan vocal, voix {self.profil['voix']} "
                  f"({self.profil['fournisseur']}) :"]
        for i, etape in enumerate(plan, 1):
            etat = "déjà en cache" if etape["deja_generee"] else "à générer"
            lignes.append(f"{i}. [{etat}] {etape['phrase']}")
        return "\n".join(lignes)

    def interrompre(self):
        """Bernard parle pendant que le bot parle : on s'arrête net."""
        self.interrompu = True
        self.parle = False
        return "Voix interrompue. Je t'écoute, Bernard."

    def etat(self):
        env = {
            "VOIX_API_CLE": bool(os.environ.get("VOIX_API_CLE")),
            "VOICE_TTS_URL": os.environ.get("VOICE_TTS_URL", ""),
            "VOICE_STT_URL": os.environ.get("VOICE_STT_URL", ""),
        }
        lignes = [
            f"Moteur vocal : profil {self.profil['nom']}",
            f"- Voix : {self.profil['voix']} via {self.profil['fournisseur']}",
            f"- Service neuronal : {'clé présente' if env['VOIX_API_CLE'] else 'pas de clé'}",
            f"- Voix locale Piper/Kokoro : {env['VOICE_TTS_URL'] or 'adresse non définie'}",
            f"- Oreilles Whisper : {env['VOICE_STT_URL'] or 'adresse non définie'}",
            f"- Phrases en cache : {len(os.listdir(DOSSIER_AUDIO)) if os.path.isdir(DOSSIER_AUDIO) else 0}",
        ]
        return "\n".join(lignes)
