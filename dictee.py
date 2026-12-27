"""Vocal vers texte : dicter, transcrire, et préparer pour le compagnon.

Bernard parle, le moteur écrit. Trois usages :
- dictée : une note, un message client, un cahier des charges parlé
- transcription : un enregistrement devient du texte propre
- appel avec le compagnon : chaque phrase dite devient du texte
  pour le cerveau, chaque réponse redevient de la voix

Oreilles, au choix, adresses hors du code :
- Voicebox local, dictée Whisper intégrée
- Whisper local direct, VOICE_STT_URL
"""
import json
import os
import re
import urllib.request
from datetime import datetime


def nettoyer_transcription(texte):
    """Nettoyer une transcription brute : espaces, ponctuation, majuscule."""
    texte = re.sub(r"\s+", " ", texte or "").strip()
    texte = re.sub(r"\s+([,.!?…])", r"\1", texte)
    if texte and texte[0].islower():
        texte = texte[0].upper() + texte[1:]
    if texte and texte[-1] not in ".!?…":
        texte += "."
    return texte


def transcrire_audio(chemin_audio):
    """Audio -> texte, via Whisper local ou Voicebox."""
    if os.getenv("VOICE_V4") == "1":
        # Même décodeur que l’appel, sans conversation ni écriture de note.
        from appel_vocal import transcrire_whisper
        texte, statut = transcrire_whisper(chemin_audio)
        return (nettoyer_transcription(texte) if texte is not None else None), statut
    url = os.environ.get("VOICE_STT_URL", "")
    if not url:
        from voicebox import adresse
        url = adresse()
    with open(chemin_audio, "rb") as f:
        audio = f.read()
    requete = urllib.request.Request(
        url.rstrip("/") + "/inference", data=audio,
        headers={"Content-Type": "audio/wav"}, method="POST")
    try:
        with urllib.request.urlopen(requete, timeout=120) as reponse:
            donnees = json.loads(reponse.read().decode())
        return nettoyer_transcription(donnees.get("text", "")), "ok"
    except Exception as erreur:
        return None, (
            f"Oreilles injoignables à {url} : {erreur}. "
            "Lance Voicebox ou Whisper en local, puis réessaie."
        )


def dictee_en_note(texte, dossier="documents"):
    """Transformer une dictée en note datée, prête à relire."""
    os.makedirs(dossier, exist_ok=True)
    date = datetime.now().strftime("%Y%m%d-%H%M%S")
    chemin = os.path.join(dossier, f"dictee-{date}.md")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(f"# Dictée du {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n")
        f.write(nettoyer_transcription(texte) + "\n")
    return chemin
