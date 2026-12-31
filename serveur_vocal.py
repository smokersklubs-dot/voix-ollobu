"""Serveur du moteur vocal Ollobu : brancher l'application dessus.

Lancement, secrets hors du code :
    VOIX_JETON=un-long-secret python3 serveur_vocal.py

Deux authentifications, en-tête X-Voix-Jeton toujours requis :
- jeton global VOIX_JETON : administration et essais de Bernard ;
- jeton client : en-tête X-Ollobu-Client = identifiant du client et
  X-Voix-Jeton = son jeton personnel (clients.py). Chaque client est
  isolé, son usage dictée/appel est compté et borné par son plan
  (comptes.py), ses consentements sont vérifiés (consentements.py).

Routes :
    GET  /sante        santé minimale, sans secret (supervision)
    GET  /etat         état du moteur
    GET  /usage        usage et restant du client authentifié
    POST /plan         {"texte": "..."} -> plan de parole
    POST /profils      profils de voix France et Chine
    POST /appel        {"texte": "..."} ou {"audio_base64": "..."}
    POST /dictee       {"texte": "..."} ou {"audio_base64": "..."}
    POST /consentement {"type": "dictee", "accord": true,
                        "version_texte": "2026-12-28"}

Audio : si WHISPER_URL est défini, l'audio est transcrit par Whisper
(API compatible OpenAI /v1/audio/transcriptions) ; sinon réponse 501
claire, jamais de fausse transcription.

Données (clients, comptes, consentements) dans VOIX_DONNEES
(défaut : dossier courant), jamais dans le code. Écoute par défaut
sur 127.0.0.1 : mettre derrière le reverse proxy HTTPS (voir
GUIDE_DEPLOIEMENT_CPU_HTTPS.md), ne jamais exposer ce port.
"""
import base64
import hashlib
import json
import os
import secrets
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

from moteur_vocal import MoteurVocal, decrire_profils

JETON = os.environ.get("VOIX_JETON", "")
PORT = int(os.environ.get("VOIX_PORT", "8770"))
HOTE = os.environ.get("VOIX_HOTE", "127.0.0.1")
DONNEES = os.environ.get("VOIX_DONNEES", ".")
WHISPER_URL = os.environ.get("WHISPER_URL", "").rstrip("/")
TAILLE_MAX = int(os.environ.get("VOIX_TAILLE_MAX", str(8 * 1024 * 1024)))
DEBIT_MAX = int(os.environ.get("VOIX_DEBIT_MAX", "120"))

_registres = {}
_debits = {}


def registres():
    if not _registres:
        from clients import RegistreClients
        from comptes import Comptes
        from consentements import RegistreConsentements
        os.makedirs(DONNEES, exist_ok=True)
        _registres["clients"] = RegistreClients(
            os.path.join(DONNEES, "clients.json"))
        _registres["comptes"] = Comptes(
            os.path.join(DONNEES, "comptes.json"))
        _registres["consentements"] = RegistreConsentements(
            os.path.join(DONNEES, "consentements.json"))
    return _registres


def transcrire_audio(audio_base64, langue=None):
    """Transcrire via Whisper si branché. Rend (texte, erreur)."""
    if not WHISPER_URL:
        return None, ("Oreilles Whisper non branchées sur ce serveur : "
                      "définir WHISPER_URL, ou envoyer le texte.")
    try:
        audio = base64.b64decode(audio_base64, validate=True)
    except Exception:
        return None, "Audio illisible (base64 invalide)."
    frontiere = "ollobu" + uuid.uuid4().hex
    morceaux = []
    if langue:
        morceaux.append(
            f'--{frontiere}\r\nContent-Disposition: form-data; '
            f'name="language"\r\n\r\n{langue}\r\n'.encode())
    morceaux.append(
        f'--{frontiere}\r\nContent-Disposition: form-data; '
        f'name="file"; filename="audio.webm"\r\n'
        f'Content-Type: application/octet-stream\r\n\r\n'.encode()
        + audio + b"\r\n")
    morceaux.append(f"--{frontiere}--\r\n".encode())
    requete = urllib.request.Request(
        WHISPER_URL + "/v1/audio/transcriptions",
        data=b"".join(morceaux), method="POST",
        headers={"Content-Type":
                 f"multipart/form-data; boundary={frontiere}"})
    try:
        with urllib.request.urlopen(requete, timeout=60) as reponse:
            donnees = json.loads(reponse.read().decode())
    except Exception as erreur:
        return None, f"Whisper injoignable : {type(erreur).__name__}."
    return donnees.get("text", ""), None


class Gestionnaire(BaseHTTPRequestHandler):
    def _identite(self):
        jeton = self.headers.get("X-Voix-Jeton", "")
        identifiant = self.headers.get("X-Ollobu-Client", "")
        if identifiant:
            client = registres()["clients"].authentifier(identifiant, jeton)
            return ("client", identifiant) if client else (None, None)
        if JETON and secrets.compare_digest(jeton, JETON):
            return "admin", None
        return None, None

    def _debit_ok(self, cle):
        maintenant = time.time()
        fenetre = [t for t in _debits.get(cle, []) if maintenant - t < 60]
        fenetre.append(maintenant)
        _debits[cle] = fenetre
        return len(fenetre) <= DEBIT_MAX

    def _repondre(self, code, objet):
        corps = json.dumps(objet, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def _garde(self):
        role, client = self._identite()
        if not role:
            self._repondre(401, {"erreur": "jeton refusé"})
            return None
        if not self._debit_ok(client or self.client_address[0]):
            self._repondre(429, {"erreur": "trop de demandes, "
                                           "réessaie dans une minute"})
            return None
        return role, client

    def _texte_de(self, donnees):
        if donnees.get("texte"):
            return donnees["texte"], None
        if donnees.get("audio_base64"):
            return transcrire_audio(donnees["audio_base64"],
                                    donnees.get("langue"))
        return "", None

    def _usage_client(self, client, type_usage, minutes):
        if not client:
            return None
        comptes = registres()["comptes"]
        if comptes.compte(client) is None:
            comptes.creer_compte(client)
        resultat = comptes.enregistrer_usage(
            client, type_usage, quantite=max(minutes, 0.01))
        return None if resultat["autorise"] else resultat["raison"]

    def do_GET(self):
        if self.path == "/sante":
            return self._repondre(200, {"ok": True, "service": "voix-ollobu"})
        garde = self._garde()
        if not garde:
            return
        role, client = garde
        if self.path == "/etat":
            return self._repondre(200, {"etat": MoteurVocal().etat()})
        if self.path == "/usage":
            if not client:
                return self._repondre(
                    400, {"erreur": "usage réservé aux clients "
                                    "(en-tête X-Ollobu-Client)"})
            comptes = registres()["comptes"]
            if comptes.compte(client) is None:
                comptes.creer_compte(client)
            return self._repondre(200, {
                "usage": comptes.usage(client),
                "restant": comptes.restant(client)})
        return self._repondre(404, {"erreur": "adresse inconnue"})

    def do_POST(self):
        garde = self._garde()
        if not garde:
            return
        role, client = garde
        longueur = int(self.headers.get("Content-Length", 0))
        if longueur > TAILLE_MAX:
            return self._repondre(413, {"erreur": "demande trop grande"})
        try:
            donnees = json.loads(self.rfile.read(longueur).decode() or "{}")
        except json.JSONDecodeError:
            return self._repondre(400, {"erreur": "JSON invalide"})

        if self.path == "/plan":
            moteur = MoteurVocal(donnees.get("profil", "bernard"))
            return self._repondre(
                200, {"plan": moteur.decrire_plan(donnees.get("texte", ""))})
        if self.path == "/profils":
            return self._repondre(200, {"profils": decrire_profils()})

        if self.path == "/consentement":
            if not client:
                return self._repondre(
                    400, {"erreur": "consentement réservé aux clients"})
            registre = registres()["consentements"]
            try:
                if donnees.get("accord"):
                    etat = registre.accorder(
                        client, donnees.get("type", ""),
                        donnees.get("version_texte", ""))
                else:
                    etat = registre.revoquer(client, donnees.get("type", ""))
            except (ValueError, KeyError) as erreur:
                return self._repondre(400, {"erreur": str(erreur)})
            return self._repondre(200, {"consentement": etat})

        if self.path in ("/appel", "/dictee"):
            type_usage = "appel" if self.path == "/appel" else "dictee"
            if client and not registres()["consentements"].est_accorde(
                    client, type_usage):
                return self._repondre(403, {
                    "erreur": f"consentement {type_usage} requis : "
                              "POST /consentement d'abord"})
            texte, erreur = self._texte_de(donnees)
            if erreur:
                code = 501 if "non branchées" in erreur else 400
                return self._repondre(code, {"erreur": erreur})
            minutes = float(donnees.get("duree_minutes", 1) or 1)
            refus = self._usage_client(client, type_usage, minutes)
            if refus:
                return self._repondre(429, {"erreur": refus})
            if self.path == "/appel":
                from compagnon import AppelCompagnon
                from apprentissage import Apprentissage
                # Never load the historical shared correction file for an authenticated caller.
                # Preserve it untouched for a separate, explicitly authorized migration.
                espace = "client:" + client if client else "administrateur"
                cle = hashlib.sha256(espace.encode("utf-8")).hexdigest()
                dossier = os.path.join(DONNEES, "apprentissages")
                os.makedirs(dossier, mode=0o700, exist_ok=True)
                apprentissage = Apprentissage(os.path.join(dossier, cle + ".json"))
                appel = AppelCompagnon(client=client or "administrateur",
                                       apprentissage=apprentissage)
                appel.demarrer()
                return self._repondre(200, appel.dire(texte))
            from dictee import dictee_en_note, nettoyer_transcription
            return self._repondre(200, {
                "texte": nettoyer_transcription(texte),
                "note": dictee_en_note(texte),
            })
        return self._repondre(404, {"erreur": "adresse inconnue"})

    def log_message(self, *args):
        pass


def creer_serveur(hote=None, port=None):
    return HTTPServer((hote or HOTE, PORT if port is None else port),
                      Gestionnaire)


if __name__ == "__main__":
    if not JETON:
        raise SystemExit(
            "Définis d'abord VOIX_JETON, un long secret hors du code.")
    print(f"Moteur vocal Ollobu sur {HOTE}:{PORT}. Ctrl+C pour arrêter.")
    creer_serveur().serve_forever()
