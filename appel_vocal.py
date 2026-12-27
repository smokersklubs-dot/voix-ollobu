"""Boucle d'appel vocal complète : écouter, comprendre, répondre, parler.

    Bernard parle -> oreilles Whisper -> cerveau -> phrases -> voix
         ^                                                    |
         +--------- interruption : Bernard reparle -----------+

Avec --studio, lance la session V4 avec micro et traitement local.
Sans argument, la simulation ne traite que du texte. Les fonctions de fichier
peuvent utiliser les adaptateurs de cette même session avec VOICE_V4=1.
Les anciens chemins de test restent disponibles :
- simulation : sans micro, pour tester toute la boucle avec du texte
- local : Whisper et Piper/Kokoro chez Bernard, adresses hors du code
- neuronal : voix de service très naturelle, clé hors du code

Variables hors du code :
    VOICE_STT_URL   adresse des oreilles Whisper, ex http://localhost:8080
    VOICE_TTS_URL   adresse de la voix Piper/Kokoro, ex http://localhost:5000
    VOIX_API_CLE    clé du service vocal neuronal, jamais dans le code
"""
import json
import os
import time
import urllib.request
from datetime import datetime

from moteur_vocal import MoteurVocal, decouper_phrases

ETATS = ["en_attente", "ecoute", "reflechit", "parle", "interrompu", "termine"]


def cerveau_demo(texte):
    """Cerveau de démonstration, remplacé par le vrai modèle IA."""
    bas = texte.lower()
    if "bonjour" in bas:
        return "Bonjour Bernard. Que puis-je faire pour toi ?"
    if "commande" in bas:
        return ("Exemple de suivi de commande. "
                "Dis-moi le nom du client et je te donne l'étape.")
    if "chine" in bas:
        return ("Je peux préparer un brouillon en chinois. "
                "Aucun envoi dans cette simulation.")
    if "au revoir" in bas or "merci" in bas:
        return "Avec plaisir, Bernard. À bientôt."
    return f"J'ai bien entendu : {texte}. Je m'en occupe."


class AppelVocal:
    """Une session d'appel : tours de parole, états, latences, historique."""

    def __init__(self, profil="bernard", cerveau=None):
        self.moteur = MoteurVocal(profil)
        self.cerveau = cerveau or cerveau_demo
        self.etat = "en_attente"
        self.historique = []
        self.debut = None

    def demarrer(self):
        self.etat = "ecoute"
        self.debut = datetime.now().isoformat(timespec="seconds")
        return "Appel simulé démarré. Micro fermé."

    def terminer(self):
        self.etat = "termine"
        return f"Appel terminé dans la simulation. {len(self.historique)} tours de texte."

    def tour(self, texte_entendu):
        """Un tour complet : entendu -> réfléchi -> plan de parole."""
        debut = time.monotonic()
        self.etat = "reflechit"
        reponse = self.cerveau(texte_entendu)
        phrases = decouper_phrases(reponse)
        self.etat = "parle"
        tour = {
            "entendu": texte_entendu,
            "reponse": reponse,
            "phrases": phrases,
            "latence_secondes": round(time.monotonic() - debut, 3),
            "date": datetime.now().isoformat(timespec="seconds"),
        }
        self.historique.append(tour)
        self.etat = "ecoute"
        return tour

    def interrompre(self):
        self.etat = "interrompu"
        resultat = self.moteur.interrompre()
        self.etat = "ecoute"
        return resultat

    def resume(self):
        lignes = [f"Appel {self.etat}, démarré {self.debut or 'pas encore'}, "
                  f"{len(self.historique)} tours :"]
        for i, tour in enumerate(self.historique, 1):
            lignes.append(f"{i}. Bernard : {tour['entendu']}")
            lignes.append(f"   Bot : {tour['reponse']} "
                          f"({tour['latence_secondes']} s)")
        return "\n".join(lignes)


def transcrire_whisper(chemin_audio):
    """Oreilles : envoyer l'audio à Whisper local, recevoir le texte."""
    if os.getenv("VOICE_V4") == "1":
        from engine.compat import transcribe_file, PROVIDER_ERRORS
        try:
            return transcribe_file(chemin_audio), "ok"
        except PROVIDER_ERRORS:
            return None, "Vérifier le WAV mono PCM 16 kHz et la reconnaissance locale."
    url = os.environ.get("VOICE_STT_URL", "")
    if not url:
        return None, "Oreilles non branchées : définis VOICE_STT_URL."
    with open(chemin_audio, "rb") as f:
        audio = f.read()
    requete = urllib.request.Request(
        url.rstrip("/") + "/inference", data=audio,
        headers={"Content-Type": "audio/wav"}, method="POST")
    try:
        with urllib.request.urlopen(requete, timeout=60) as reponse:
            donnees = json.loads(reponse.read().decode())
        return donnees.get("text", "").strip(), "ok"
    except Exception as erreur:
        return None, f"Whisper injoignable : {erreur}"


def synthetiser_voix(texte, profil="bernard"):
    """Voix : Piper/Kokoro local d'abord, sinon service neuronal."""
    if os.getenv("VOICE_V4") == "1":
        from engine.compat import render_file, PROVIDER_ERRORS
        try:
            return render_file(texte, profil), "voix locale V4 · WAV"
        except PROVIDER_ERRORS:
            return None, "Vérifier le profil et la synthèse locale V4."
    url = os.environ.get("VOICE_TTS_URL", "")
    if url:
        corps = json.dumps({"text": texte}).encode()
        requete = urllib.request.Request(
            url.rstrip("/") + "/synthesize", data=corps,
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(requete, timeout=60) as reponse:
                return reponse.read(), "voix locale"
        except Exception as erreur:
            return None, f"Voix locale injoignable : {erreur}"
    if os.environ.get("VOIX_API_CLE"):
        return None, "Service neuronal prêt, branchement dans voix.py de l'outil."
    return None, "Voix non branchée : définis VOICE_TTS_URL ou VOIX_API_CLE."


def simulation():
    """Tester toute la boucle sans micro ni haut-parleur."""
    appel = AppelVocal()
    lignes = [appel.demarrer()]
    for phrase in ["Bonjour", "Où en est ma commande Dupont ?",
                   "Prépare un message pour la Chine", "Merci, au revoir"]:
        tour = appel.tour(phrase)
        lignes.append(f"Bernard : {tour['entendu']}")
        lignes.append(f"Bot : {tour['reponse']}")
    lignes.append(appel.interrompre())
    lignes.append(appel.terminer())
    return "\n".join(lignes)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Voix-Ollobu")
    parser.add_argument("--studio", action="store_true", help="Lancer le studio vocal local")
    if parser.parse_args().studio:
        from scripts.studio import main
        try:
            main()
        except KeyboardInterrupt:
            pass
    else:
        print("Simulation texte sans microphone ni envoi.")
        print(simulation())
