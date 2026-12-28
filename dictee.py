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


def transcrire_audio(
    chemin_audio,
    langue="auto",
    vocabulaire_client=None,
    *,
    apprentissage=None,
    client="bernard",
    compagnon="demo",
):
    """Brouillon uniquement. Le service existant choisit le lexique par identifiant."""
    if vocabulaire_client:
        return None, "Sélectionner un pack validé. Le texte libre est refusé."
    if apprentissage is not None:
        apprentissage.verifier_portee(client, langue, "dictation", compagnon)
    if os.getenv("VOICE_V4") == "1":
        if apprentissage is None and langue == "auto":
            from appel_vocal import transcrire_whisper

            texte, statut = transcrire_whisper(chemin_audio)
            return (
                nettoyer_transcription(texte) if texte is not None else None
            ), statut
        from engine.compat import transcribe_file, PROVIDER_ERRORS

        carnet = apprentissage.carnet if apprentissage is not None else None
        snap = carnet.snapshot() if carnet else None
        opts = carnet.glossary(snap, langue, "dictation") if carnet else {}
        try:
            texte = nettoyer_transcription(
                transcribe_file(chemin_audio, langue, **opts)
            )
        except PROVIDER_ERRORS:
            return None, "Vérifier le WAV mono PCM 16 kHz et la reconnaissance locale."
        if carnet and snap and snap.revision == carnet.revision():
            texte = apprentissage.appliquer_corrections(texte)
        return texte, "ok"
    url = os.environ.get("VOICE_STT_URL", "")
    if not url:
        from voicebox import adresse

        url = adresse()
    with open(chemin_audio, "rb") as f:
        audio = f.read()
    requete = urllib.request.Request(
        url.rstrip("/") + "/inference",
        data=audio,
        headers={"Content-Type": "audio/wav"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(requete, timeout=120) as reponse:
            donnees = json.loads(reponse.read().decode())
        return nettoyer_transcription(donnees.get("text", "")), "ok"
    except Exception as erreur:
        return None, (
            f"Oreilles injoignables à {url} : {erreur}. "
            "Lance Voicebox ou Whisper en local, puis réessaie."
        )


def dictee_en_note(
    texte,
    dossier="documents",
    client="bernard",
    langue="fr",
    apprentissage=None,
    compagnon="demo",
):
    """Transformer une dictée en note datée, prête à relire.

    L'apprentissage observe la dictée et applique les corrections
    déjà apprises et validées, par exemple Dupont pour du pont.
    """
    brut = nettoyer_transcription(texte)
    propre = brut
    if apprentissage is not None:
        propre = apprentissage.traiter(
            brut, client=client, langue=langue, mode="dictation", compagnon=compagnon
        )
    os.makedirs(dossier, exist_ok=True)
    date = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    chemin = os.path.join(dossier, f"dictee-{date}.md")
    with open(chemin, "x", encoding="utf-8") as f:
        f.write(f"# Dictée du {datetime.now().strftime('%d/%m/%Y %H:%M')}\n\n")
        f.write(propre + "\n")
    return chemin
