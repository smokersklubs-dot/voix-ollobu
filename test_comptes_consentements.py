"""Tests comptes + consentements Ollobu.

Lancement : python3 test_comptes_consentements.py
Dossiers temporaires uniquement, aucun fichier réel touché.
"""
import csv
import io
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

from clients import RegistreClients
from comptes import PLANS, Comptes
from consentements import RegistreConsentements
from voix_client import VoixClient


def dossier():
    return tempfile.mkdtemp()


# --- clients.py : rotation, expiration, suspension, rétrocompatibilité ---

_chemin = os.path.join(dossier(), "clients.json")
_registre = RegistreClients(_chemin)
_id_a, _jeton_a = _registre.creer_client("Client A")
_id_b, _jeton_b = _registre.creer_client("Client B", langue="zh-CN")

# Isolation : le jeton de l'un ne passe pas chez l'autre.
assert _registre.authentifier(_id_a, _jeton_a)["nom"] == "Client A"
assert _registre.authentifier(_id_a, _jeton_b) is None
assert _registre.authentifier(_id_b, _jeton_a) is None

# Rotation : ancien jeton invalidé, nouveau accepté, autre client intact.
_nouveau = _registre.tourner_jeton(_id_a)
assert _nouveau and _nouveau != _jeton_a
assert _registre.authentifier(_id_a, _jeton_a) is None
assert _registre.authentifier(_id_a, _nouveau)["nom"] == "Client A"
assert _registre.authentifier(_id_b, _jeton_b)["nom"] == "Client B"
assert _registre.tourner_jeton("inconnu") is None

# Suspension distincte de la révocation : réversible.
assert _registre.suspendre(_id_a) is True
assert _registre.authentifier(_id_a, _nouveau) is None
assert _registre.statut(_id_a)["actif"] is True
assert _registre.statut(_id_a)["suspendu"] is True
assert _registre.reactiver(_id_a) is True
assert _registre.authentifier(_id_a, _nouveau) is not None

# Révocation définitive : réactivation et rotation refusées.
assert _registre.revoquer(_id_b) is True
assert _registre.authentifier(_id_b, _jeton_b) is None
assert _registre.reactiver(_id_b) is False
assert _registre.tourner_jeton(_id_b) is None

# Expiration : passée = refusé, future = accepté, retirable.
_passe = datetime.now(timezone.utc) - timedelta(days=1)
_futur = datetime.now(timezone.utc) + timedelta(days=30)
_id_exp, _jeton_exp = _registre.creer_client("Expiré",
                                             expiration=_passe)
assert _registre.authentifier(_id_exp, _jeton_exp) is None
assert _registre.definir_expiration(_id_exp, _futur) is True
assert _registre.authentifier(_id_exp, _jeton_exp) is not None
# Le paramètre `maintenant` permet de simuler le passage du temps.
assert _registre.authentifier(
    _id_exp, _jeton_exp,
    maintenant=_futur + timedelta(seconds=1)) is None
assert _registre.definir_expiration(_id_exp, None) is True
assert _registre.authentifier(
    _id_exp, _jeton_exp,
    maintenant=_futur + timedelta(days=365)) is not None
# Rotation avec nouvelle expiration passée : jeton mort-né.
_jeton_mort = _registre.tourner_jeton(_id_exp, expiration=_passe)
assert _registre.authentifier(_id_exp, _jeton_mort) is None

# Rétrocompatibilité : ancien clients.json sans les nouveaux champs.
_ancien_chemin = os.path.join(dossier(), "clients.json")
import hashlib
_ancien = {"ancien1": {
    "nom": "Ancien", "langue": "fr-FR",
    "jeton_empreinte": hashlib.sha256(b"jeton-ancien").hexdigest(),
    "profils_voix": [], "actif": True}}
with open(_ancien_chemin, "w", encoding="utf-8") as f:
    json.dump(_ancien, f)
_registre_ancien = RegistreClients(_ancien_chemin)
assert _registre_ancien.authentifier("ancien1", "jeton-ancien")
assert _registre_ancien.suspendre("ancien1") is True
assert _registre_ancien.authentifier("ancien1", "jeton-ancien") is None
assert _registre_ancien.reactiver("ancien1") is True
_jeton_tourne = _registre_ancien.tourner_jeton("ancien1")
assert _registre_ancien.authentifier("ancien1", "jeton-ancien") is None
assert _registre_ancien.authentifier("ancien1", _jeton_tourne)

# --- comptes.py : plans, quotas, usage, export, audit ---

_chemin_comptes = os.path.join(dossier(), "comptes.json")
_comptes = Comptes(_chemin_comptes)
assert set(PLANS) == {"gratuit", "pro", "equipe"}
_comptes.creer_compte("client-a")                 # gratuit par défaut
_comptes.creer_compte("client-b", plan="pro")
try:
    _comptes.creer_compte("client-x", plan="illimite")
    raise AssertionError("plan inconnu accepté")
except ValueError:
    pass

# Usage normal + isolation entre clients et entre mois.
_r = _comptes.enregistrer_usage("client-a", "dictee", 10,
                                mois="2026-12")
assert _r["autorise"] is True
assert _comptes.usage("client-a", "2026-12")["dictee_minutes"] == 10
assert _comptes.usage("client-b", "2026-12")["dictee_minutes"] == 0
assert _comptes.usage("client-a", "2026-11")["dictee_minutes"] == 0
assert _comptes.restant("client-a", "2026-12")["dictee_minutes"] == 20

# Quota minutes dépassé : refusé, rien compté, dépassement journalisé.
assert _comptes.verifier_quota("client-a", "dictee", 20,
                               mois="2026-12")["autorise"] is True
_r = _comptes.enregistrer_usage("client-a", "dictee", 20.1,
                                mois="2026-12")
assert _r["autorise"] is False and "Quota" in _r["raison"]
assert _comptes.usage("client-a", "2026-12")["dictee_minutes"] == 10
# Exactement au quota : accepté. Puis plus rien ne passe.
assert _comptes.enregistrer_usage(
    "client-a", "dictee", 20, mois="2026-12")["autorise"] is True
assert _comptes.enregistrer_usage(
    "client-a", "dictee", 0.1, mois="2026-12")["autorise"] is False
# L'appel a son propre quota, intact malgré la dictée pleine.
assert _comptes.enregistrer_usage(
    "client-a", "appel", 5, mois="2026-12")["autorise"] is True

# Quota requêtes : 50 appels gratuits max, même en minutes courtes.
_comptes.creer_compte("client-c")
_r = _comptes.enregistrer_usage("client-c", "appel", 1,
                                mois="2026-12", requetes=50)
assert _r["autorise"] is True
assert _comptes.enregistrer_usage(
    "client-c", "appel", 0.1, mois="2026-12")["autorise"] is False

# Compte inconnu et quantités invalides refusés proprement.
assert _comptes.enregistrer_usage(
    "personne", "dictee", 1)["autorise"] is False
for _mauvaise in (0, -1, float("nan"), "beaucoup"):
    try:
        _comptes.enregistrer_usage("client-a", "dictee", _mauvaise)
        raise AssertionError(f"quantité acceptée : {_mauvaise!r}")
    except ValueError:
        pass

# Changement de plan : quotas relevés aussitôt.
_comptes.changer_plan("client-a", "pro")
assert _comptes.quotas("client-a")["dictee_minutes"] == 600
assert _comptes.enregistrer_usage(
    "client-a", "dictee", 100, mois="2026-12")["autorise"] is True

# Export facturation JSON et CSV, en mémoire, isolé par client.
_export = json.loads(_comptes.export_facturation(
    "client-a", mois="2026-12", format="json"))
assert len(_export["lignes"]) == 1
_ligne = _export["lignes"][0]
assert _ligne["client"] == "client-a" and _ligne["plan"] == "pro"
assert _ligne["usage"]["dictee_minutes"] == 130
_csv = _comptes.export_facturation(mois="2026-12", format="csv")
_lignes_csv = list(csv.DictReader(io.StringIO(_csv)))
assert {l["client"] for l in _lignes_csv} == {
    "client-a", "client-b", "client-c"}
assert float([l for l in _lignes_csv
              if l["client"] == "client-a"][0]["dictee_minutes"]) == 130
try:
    _comptes.export_facturation(format="pdf")
    raise AssertionError("format inconnu accepté")
except ValueError:
    pass

# Journal d'audit : création, rotation, révocation, dépassement,
# et jamais de jeton en clair, même passé par erreur.
_comptes.noter_rotation("client-a")
_comptes.noter_revocation("client-b")
_comptes.journaliser_evenement(
    "client-a", "test_secret", {"jeton": "JETON-SECRET-123",
                                "detail": "ok"})
_journal = _comptes.journal_audit()
_evenements = {(e["client"], e["evenement"]) for e in _journal}
assert ("client-a", "creation_compte") in _evenements
assert ("client-a", "rotation_jeton") in _evenements
assert ("client-b", "revocation") in _evenements
assert ("client-a", "depassement_quota") in _evenements
assert "JETON-SECRET-123" not in json.dumps(_journal)
with open(_chemin_comptes, encoding="utf-8") as f:
    assert "JETON-SECRET-123" not in f.read()
# Journal filtré par client : pas de fuite.
assert all(e["client"] == "client-b"
           for e in _comptes.journal_audit("client-b"))

# Persistance : relire le fichier retrouve comptes et usage.
_relu = Comptes(_chemin_comptes)
assert _relu.usage("client-a", "2026-12")["dictee_minutes"] == 130

# --- consentements.py : accord, révocation, export, isolation ---

_chemin_consent = os.path.join(dossier(), "consentements.json")
_consent = RegistreConsentements(_chemin_consent)
assert _consent.est_accorde("client-a", "voix") is False
_etat = _consent.accorder("client-a", "voix", "v2026-12")
assert _etat["accorde"] is True
assert _etat["version_texte"] == "v2026-12"
assert _etat["date_accord"]  # horodatage présent
_consent.accorder("client-a", "dictee", "v2026-12")
_consent.accorder("client-b", "voix", "v2026-12")
# Isolation : l'accord de A ne vaut pas pour B ni pour un autre type.
assert _consent.est_accorde("client-a", "apprentissage") is False
assert _consent.est_accorde("client-b", "dictee") is False
try:
    _consent.accorder("client-a", "publicite", "v1")
    raise AssertionError("type inconnu accepté")
except ValueError:
    pass
try:
    _consent.accorder("client-a", "voix", "  ")
    raise AssertionError("version vide acceptée")
except ValueError:
    pass

# Révocation d'un type : les autres restent, historique conservé.
assert _consent.revoquer("client-a", "voix") is True
assert _consent.est_accorde("client-a", "voix") is False
assert _consent.est_accorde("client-a", "dictee") is True
assert _consent.revoquer("client-a", "apprentissage") is False
# Ré-accord après révocation : nouvelle version, historique complet.
_consent.accorder("client-a", "voix", "v2027-01")
_export_c = _consent.exporter("client-a")
assert _export_c["client"] == "client-a"
_voix_export = _export_c["consentements"]["voix"]
assert _voix_export["version_texte"] == "v2027-01"
assert [h["action"] for h in _voix_export["historique"]] == [
    "accord", "revocation", "accord"]
assert json.loads(_consent.export_json("client-b"))[
    "consentements"]["voix"]["accorde"] is True

# --- suppression complète en cascade, bornée au dossier autorisé ---

_base = dossier()
_dossier_audio = os.path.join(_base, "audios")
os.makedirs(_dossier_audio)
_dedans = os.path.join(_dossier_audio, "client-a-1.wav")
_dehors = os.path.join(_base, "hors-dossier.wav")
for _chemin_audio in (_dedans, _dehors):
    with open(_chemin_audio, "wb") as f:
        f.write(b"faux audio")
# Lien symbolique dans le dossier mais pointant dehors : refusé.
_lien = os.path.join(_dossier_audio, "lien.wav")
try:
    os.symlink(_dehors, _lien)
    _a_lien = True
except OSError:
    _a_lien = False

_voix = VoixClient(os.path.join(_base, "voix.json"))
_voix.creer("client-a", langue="fr", accord_ecrit=True)
_voix.ajouter_enregistrement("client-a", _dedans, "Bonjour.")
_voix.ajouter_enregistrement("client-a", _dehors, "Dehors.")
if _a_lien:
    _voix.ajouter_enregistrement("client-a", _lien, "Lien.")
_voix.ajouter_enregistrement(
    "client-a", os.path.join(_dossier_audio, "absent.wav"), "Absent.")
_voix.creer("client-b", langue="fr", accord_ecrit=True)

_rapport = _consent.supprimer_completement(
    "client-a", voix_client=_voix, dossier_autorise=_dossier_audio)
assert _rapport["voix_revoquee"] is True
assert _voix.plan("client-a") is None
assert _voix.plan("client-b") is not None  # autre client intact
assert set(_rapport["consentements_supprimes"]) == {"voix", "dictee"}
assert _consent.est_accorde("client-a", "dictee") is False
assert _consent.est_accorde("client-b", "voix") is True
assert _dedans in _rapport["fichiers_a_supprimer"]
assert _rapport["fichiers_supprimes"] == [_dedans]
assert not os.path.exists(_dedans)
# Hors dossier : jamais touché, mais listé et refusé.
assert _dehors in _rapport["fichiers_refuses"]
assert os.path.exists(_dehors)
if _a_lien:
    assert _lien in _rapport["fichiers_refuses"]
    assert os.path.exists(_dehors)
assert len(_rapport["fichiers_introuvables"]) == 1

# Sans dossier autorisé : aucun fichier touché, liste rendue.
_dans_sans_dossier = os.path.join(_dossier_audio, "client-b-1.wav")
with open(_dans_sans_dossier, "wb") as f:
    f.write(b"faux audio")
_voix.ajouter_enregistrement("client-b", _dans_sans_dossier, "Salut.")
_rapport_b = _consent.demande_suppression_complete(
    "client-b", voix_client=_voix)  # pas de dossier_autorise
assert _rapport_b["voix_revoquee"] is True
assert _rapport_b["fichiers_a_supprimer"] == [_dans_sans_dossier]
assert _rapport_b["fichiers_supprimes"] == []
assert os.path.exists(_dans_sans_dossier)

print("Tous les tests comptes + consentements passent.")
