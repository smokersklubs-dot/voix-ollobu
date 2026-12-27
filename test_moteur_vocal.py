"""Tests du moteur vocal Ollobu. Lancement : python3 test_moteur_vocal.py"""
from moteur_vocal import MoteurVocal, decouper_phrases, decrire_profils

assert decouper_phrases("Bonjour Bernard. Ta commande avance bien !") == [
    "Bonjour Bernard.", "Ta commande avance bien !"]
assert "fr_FR-siwis-medium" in decrire_profils()
assert "zh-CN" in decrire_profils()
assert "Plan vocal" in MoteurVocal().decrire_plan("Bonjour Bernard. On y va.")
assert "interrompue" in MoteurVocal().interrompre()
assert "Moteur vocal" in MoteurVocal().etat()

from appel_vocal import AppelVocal, simulation
appel = AppelVocal()
assert "démarré" in appel.demarrer()
tour = appel.tour("Bonjour")
assert "Bonjour Bernard" in tour["reponse"] and tour["phrases"]
assert appel.etat == "ecoute"
assert "interrompue" in appel.interrompre()
assert "terminé" in appel.terminer()
assert "Appel terminé" in simulation()

from voicebox import adresse, etat_voicebox
assert adresse().startswith("http")
assert "Voicebox" in etat_voicebox()

from dictee import nettoyer_transcription
assert nettoyer_transcription("  bonjour   bernard ") == "Bonjour bernard."
from compagnon import AppelCompagnon, simulation_compagnon
appel_c = AppelCompagnon()
appel_c.demarrer()
tour_c = appel_c.dire("bonjour compagnon")
assert tour_c["phrases_a_dire"] and "Bonjour" in tour_c["reponse"]
assert "Compagnon" in simulation_compagnon()

from clients import RegistreClients
import tempfile, os as _os
_chemin = _os.path.join(tempfile.mkdtemp(), "clients.json")
_registre = RegistreClients(_chemin)
_id_a, _jeton_a = _registre.creer_client("Client A")
_id_b, _jeton_b = _registre.creer_client("Client B", langue="zh-CN")
assert _registre.authentifier(_id_a, _jeton_a)["nom"] == "Client A"
assert _registre.authentifier(_id_a, _jeton_b) is None
_registre.revoquer(_id_b)
assert _registre.authentifier(_id_b, _jeton_b) is None

from langues import profil_langue, normaliser_langue, langues_pretes
assert profil_langue("fr-FR")["pret"] is True
assert profil_langue("zh")["locale"] == "zh-CN"
assert normaliser_langue("xx") == "fr"
assert "fr" in langues_pretes() and "zh" in langues_pretes()
from qualite import rapport_qualite, verifier_phrases
assert "fr" in verifier_phrases()["phrases_presentes"]
assert "Rapport qualité" in rapport_qualite()

from apprentissage import Apprentissage
_chemin_app = _os.path.join(tempfile.mkdtemp(), "apprentissage.json")
_app = Apprentissage(_chemin_app)
_app.observer("client-a", "fr", "commande du pont", corrige="commande Dupont",
              satisfait=True, latence=0.6)
_app.observer("client-a", "fr", "commande du pont", corrige="commande Dupont",
              satisfait=False, latence=1.4)
assert _app.appliquer_corrections("commande du pont") == "commande Dupont"
assert "dorure" in _app.ajouter_vocabulaire("dorure")
_props = _app.proposer_ameliorations()
assert _props and all(p["statut"] == "à valider" for p in _props)
assert _app.valider_proposition(0)["statut"] == "validée"
assert _app.rapport()["observations"] == 2

from dictee import dictee_en_note
_app2 = Apprentissage(_os.path.join(tempfile.mkdtemp(), "app2.json"))
_app2.observer("bernard", "fr", "Commande du pont.",
               corrige="Commande Dupont.")
_appel2 = AppelCompagnon(apprentissage=_app2)
_appel2.demarrer()
_tour2 = _appel2.dire("commande du pont")
assert "Dupont" in _tour2["entendu"]
assert _app2.rapport()["observations"] >= 2
_note = dictee_en_note("commande du pont",
                       dossier=tempfile.mkdtemp(), apprentissage=_app2)
assert "Dupont" in open(_note, encoding="utf-8").read()

from vocabulaire import (consigne_oreilles, prononciations_voix,
                         preparer_texte_voix, decrire_vocabulaire)
assert "dorure" in consigne_oreilles("fr")
assert "烫金" in consigne_oreilles("zh")
assert "motclient" in consigne_oreilles("fr", ["motclient"])
assert prononciations_voix("fr")["Dupont"] == "du-pon"
assert "o-lo-bu" in preparer_texte_voix("Bienvenue chez Ollobu")
assert "fr" in decrire_vocabulaire() and "zh" in decrire_vocabulaire()

print("Tous les tests du moteur vocal passent.")
