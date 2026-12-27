"""Brancher Voicebox comme voix de ton moteur Ollobu.

Voicebox (github.com/jamiepine/voicebox, MIT) est un studio vocal
open source qui tourne en local : clonage de voix, 9 moteurs de voix
dont Kokoro et Qwen3-TTS, dictée Whisper, 23 langues, et une API
compatible OpenAI. Tout reste sur ta machine.

Ton moteur Ollobu garde le chef d'orchestre, les profils France/Chine,
la boucle d'appel et l'interruption. Voicebox devient la voix, et
éventuellement les oreilles, en local et gratuitement.

Variables hors du code :
    VOICEBOX_URL    adresse locale, ex http://localhost:17493
    VOICEBOX_VOIX   nom du profil de voix créé dans Voicebox

Ne clone que ta propre voix, ou une voix avec accord clair.
"""
import json
import os
import urllib.request

URL_DEFAUT = "http://localhost:17493"


def adresse():
    return os.environ.get("VOICEBOX_URL", URL_DEFAUT).rstrip("/")


def etat_voicebox():
    voix = os.environ.get("VOICEBOX_VOIX", "")
    return (
        f"Voicebox : {adresse()}\n"
        f"- Profil de voix : {voix or 'à définir avec VOICEBOX_VOIX'}\n"
        "- Local et gratuit, clonage de ta propre voix possible\n"
        "- API compatible OpenAI : POST /v1/audio/speech"
    )


def parler_voicebox(texte, voix=None, langue="fr"):
    """Texte -> audio via Voicebox local, API compatible OpenAI.

    Les prononciations du vocabulaire packaging guident la voix,
    niveau 2 de l'apprentissage.
    """
    from vocabulaire import preparer_texte_voix, prononciations_voix
    corps = json.dumps({
        "model": "voicebox",
        "voice": voix or os.environ.get("VOICEBOX_VOIX", "default"),
        "input": preparer_texte_voix(texte, langue),
        "response_format": "mp3",
        "pronunciations": prononciations_voix(langue),
    }).encode()
    requete = urllib.request.Request(
        adresse() + "/v1/audio/speech", data=corps,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(requete, timeout=120) as reponse:
            return reponse.read(), "voicebox local"
    except Exception as erreur:
        return None, (
            f"Voicebox injoignable à {adresse()} : {erreur}. "
            "Lance l'application Voicebox ou son Docker, puis réessaie."
        )


def modeles_voicebox():
    requete = urllib.request.Request(adresse() + "/v1/models", method="GET")
    try:
        with urllib.request.urlopen(requete, timeout=15) as reponse:
            return json.loads(reponse.read().decode()), "ok"
    except Exception as erreur:
        return None, f"Voicebox injoignable : {erreur}"
