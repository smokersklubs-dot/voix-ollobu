"""Tests du moteur vocal Ollobu. Lancement : python3 test_moteur_vocal.py"""

from moteur_vocal import MoteurVocal, decouper_phrases, decrire_profils

assert decouper_phrases("Bonjour Bernard. Ta commande avance bien !") == [
    "Bonjour Bernard.",
    "Ta commande avance bien !",
]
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

with Apprentissage(client="client-a") as _app:
    _app.activer()
    for _vote in (True, False, None):
        _app.observer(
            "client-a",
            "fr",
            "commande du pont",
            corrige="commande Dupont",
            satisfait=_vote,
            latence=0.6,
        )
    assert _app.appliquer_corrections("commande du pont") == "commande du pont"
    assert "dorure" in _app.ajouter_vocabulaire("dorure")
    _props = _app.proposer_ameliorations()
    assert _props and all(p["status"] == "pending" for p in _props)
    _pid = next(p["id"] for p in _props if p["kind"] == "correction")
    assert _app.valider_proposition(_pid)["status"] == "accepted"
    assert _app.appliquer_corrections("commande du pont") == "commande du pont"
    _app.decider(_pid, "apply")
    assert _app.appliquer_corrections("commande du pont") == "commande Dupont"
    _app.decider(_pid, "rollback")
    assert _app.appliquer_corrections("commande du pont") == "commande du pont"
    assert _app.rapport()["monthly"][0]["turns"] == 3

from dictee import dictee_en_note
from pathlib import Path as _Path

with tempfile.TemporaryDirectory() as _dossier:
    with Apprentissage(client="bernard", mode="call") as _app2:
        _appel2 = AppelCompagnon(apprentissage=_app2)
        _appel2.demarrer()
        assert _appel2.dire("commande du pont")["entendu"] == "Commande du pont."
        assert _app2.rapport()["recent"] == []
        _app2.activer()
        for _ in range(3):
            _tour2 = _appel2.dire("commande du pont", corrige="Commande Dupont.")
            assert _tour2["entendu"] == "Commande du pont."
        _pid2 = next(
            p["id"] for p in _app2.proposer_ameliorations() if p["kind"] == "correction"
        )
        _app2.valider_proposition(_pid2)
        _app2.decider(_pid2, "apply")
        assert "Dupont" in _appel2.dire("commande du pont")["entendu"]
        assert _app2.rapport()["monthly"][0]["turns"] == 4
    with Apprentissage(client="bernard", mode="dictation") as _app3:
        _app3.activer()
        for _ in range(3):
            _app3.observer(
                "bernard", "fr", "Commande du pont.", corrige="Commande Dupont."
            )
        _pid3 = next(
            p["id"] for p in _app3.proposer_ameliorations() if p["kind"] == "correction"
        )
        _app3.valider_proposition(_pid3)
        _app3.decider(_pid3, "apply")
        _note = dictee_en_note(
            "commande du pont", dossier=_dossier, apprentissage=_app3
        )
        assert "Dupont" in _Path(_note).read_text(encoding="utf-8")

from vocabulaire import (
    consigne_oreilles,
    prononciations_voix,
    preparer_texte_voix,
    decrire_vocabulaire,
)

assert "dorure" in consigne_oreilles("fr")
assert "烫金" in consigne_oreilles("zh")
assert "motclient" in consigne_oreilles("fr", ["motclient"])
assert prononciations_voix("fr")["Dupont"] == "du-pon"
assert "o-lo-bu" in preparer_texte_voix("Bienvenue chez Ollobu")
assert "fr" in decrire_vocabulaire() and "zh" in decrire_vocabulaire()

from reglage_fin import JeuDePhrases, taux_erreur_mots, decision_mise_en_production

assert taux_erreur_mots("commande dupont prête", "commande dupont prête") == 0.0
assert taux_erreur_mots("commande dupont prête", "commande du pont prête") > 0
_jeu = JeuDePhrases(_os.path.join(tempfile.mkdtemp(), "phrases.json"))
_phrase, _etat = _jeu.ajouter("fr", "Cinq cents boîtes avec dorure.")
assert _phrase is None and "Accord" in _etat
for _i in range(10):
    _jeu.ajouter("fr", f"Phrase packaging numéro {_i}.", accord=True)
_entrainement, _test = _jeu.separer("fr")
assert len(_entrainement) + len(_test) == 10 and _test
_plan = _jeu.plan_langue("fr")
assert _plan["phrases"] == 10 and _plan["pret"] is False
_ok, _raison = decision_mise_en_production(
    {"taux_erreur": 0.12, "latence": 0.9}, {"taux_erreur": 0.05, "latence": 0.8}
)
assert _ok is True
_ok2, _ = decision_mise_en_production(
    {"taux_erreur": 0.05, "latence": 0.8}, {"taux_erreur": 0.09, "latence": 0.7}
)
assert _ok2 is False

from voix_client import VoixClient, TEXTES_ENREGISTREMENT

_voix = VoixClient(_os.path.join(tempfile.mkdtemp(), "voix.json"))
_creation, _etat_v = _voix.creer("client-a")
assert _creation is None and "Accord" in _etat_v
_voix.creer("client-a", langue="fr", accord_ecrit=True)
for _i, _texte in enumerate(TEXTES_ENREGISTREMENT["fr"][:3]):
    _voix.ajouter_enregistrement("client-a", f"audio-{_i}.wav", _texte)
assert _voix.plan("client-a")["dossier_renseigne"] is True
assert _voix.plan("client-a")["pret_a_cloner"] is False
_v1, _r1 = _voix.nouvelle_version("client-a", 0.72, validation=True)
_v2, _r2 = _voix.nouvelle_version("client-a", 0.65, validation=True)
assert _voix.plan("client-a")["version_active"]["numero"] == 1
_v3, _r3 = _voix.nouvelle_version("client-a", 0.81, validation=True)
assert _voix.plan("client-a")["version_active"]["numero"] == 3
_voix.nouvelle_version("client-a", 0.95)
assert _voix.plan("client-a")["version_active"]["numero"] == 3
assert _voix.revoquer("client-a") is True
assert _voix.plan("client-a") is None

from cerveau_local import adresse_modele, nom_modele, etat_cerveau, FICHE_POSTE

assert adresse_modele().startswith("http")
assert nom_modele()
assert "Cerveau local" in etat_cerveau()
assert "marge" in FICHE_POSTE and "accord" in FICHE_POSTE

from compagnon import cerveau_compagnon

_reponse_cerveau = cerveau_compagnon("bonjour compagnon")
assert _reponse_cerveau and "Bonjour" in _reponse_cerveau

print("Tous les tests du moteur vocal passent.")
