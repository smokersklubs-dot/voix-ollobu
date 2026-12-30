"""Tests d'intégration du serveur vocal Ollobu.

Lancement : python3 test_serveur_ollobu.py
Serveur réel sur port local éphémère, données temporaires,
faux Whisper local. Aucun réseau extérieur, aucune clé réelle.
"""
import base64
import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ["VOIX_JETON"] = "jeton-admin-test"
os.environ["VOIX_DONNEES"] = tempfile.mkdtemp()


class FauxWhisper(BaseHTTPRequestHandler):
    def do_POST(self):
        longueur = int(self.headers.get("Content-Length", 0))
        self.rfile.read(longueur)
        corps = json.dumps({"text": "bonjour ollobu"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):
        pass


faux = HTTPServer(("127.0.0.1", 0), FauxWhisper)
threading.Thread(target=faux.serve_forever, daemon=True).start()
os.environ["WHISPER_URL"] = f"http://127.0.0.1:{faux.server_address[1]}"

import serveur_vocal
serveur_vocal.WHISPER_URL = os.environ["WHISPER_URL"]
serveur = serveur_vocal.creer_serveur("127.0.0.1", 0)
threading.Thread(target=serveur.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{serveur.server_address[1]}"


def appel(methode, chemin, corps=None, entetes=None):
    requete = urllib.request.Request(
        BASE + chemin, method=methode,
        data=json.dumps(corps).encode() if corps is not None else None,
        headers={"Content-Type": "application/json", **(entetes or {})})
    try:
        with urllib.request.urlopen(requete, timeout=10) as reponse:
            return reponse.status, json.loads(reponse.read().decode())
    except urllib.error.HTTPError as erreur:
        return erreur.code, json.loads(erreur.read().decode())


ADMIN = {"X-Voix-Jeton": "jeton-admin-test"}

# Santé publique minimale, reste protégé
code, corps = appel("GET", "/sante")
assert code == 200 and corps["ok"] is True
code, _ = appel("GET", "/etat")
assert code == 401
code, corps = appel("GET", "/etat", entetes=ADMIN)
assert code == 200 and "Moteur vocal" in corps["etat"]

# Admin : dictée texte sans quota
code, corps = appel("POST", "/dictee", {"texte": "bonjour bernard"},
                    ADMIN)
assert code == 200 and corps["texte"] == "Bonjour bernard."

# Client : créé dans le registre, jeton personnel
registres = serveur_vocal.registres()
identifiant, jeton = registres["clients"].creer_client("Cliente Test")
CLIENT = {"X-Ollobu-Client": identifiant, "X-Voix-Jeton": jeton}
MAUVAIS = {"X-Ollobu-Client": identifiant, "X-Voix-Jeton": "faux"}
code, _ = appel("POST", "/dictee", {"texte": "salut"}, MAUVAIS)
assert code == 401

# Sans consentement dictée : refusé 403, rien compté
code, corps = appel("POST", "/dictee", {"texte": "salut"}, CLIENT)
assert code == 403 and "consentement" in corps["erreur"]

# Consentement puis dictée audio via faux Whisper, usage compté
code, _ = appel("POST", "/consentement",
                {"type": "dictee", "accord": True,
                 "version_texte": "2026-12-28"}, CLIENT)
assert code == 200
audio = base64.b64encode(b"faux-audio").decode()
code, corps = appel("POST", "/dictee",
                    {"audio_base64": audio, "duree_minutes": 2}, CLIENT)
assert code == 200 and corps["texte"] == "Bonjour ollobu.", corps
code, corps = appel("GET", "/usage", entetes=CLIENT)
assert code == 200 and corps["usage"]["dictee_minutes"] == 2
assert corps["usage"]["dictee_requetes"] == 1

# Appel sans consentement appel : refusé ; avec : répond
code, _ = appel("POST", "/appel", {"texte": "bonjour"}, CLIENT)
assert code == 403
appel("POST", "/consentement",
      {"type": "appel", "accord": True, "version_texte": "2026-12-28"},
      CLIENT)
code, corps = appel("POST", "/appel", {"texte": "bonjour"}, CLIENT)
assert code == 200 and corps.get("reponse"), corps

# Révocation du consentement : dictée de nouveau refusée
appel("POST", "/consentement", {"type": "dictee", "accord": False},
      CLIENT)
code, _ = appel("POST", "/dictee", {"texte": "salut"}, CLIENT)
assert code == 403

# Quota : plan gratuit dictée 30 min, demande énorme refusée 429
appel("POST", "/consentement",
      {"type": "dictee", "accord": True, "version_texte": "2026-12-28"},
      CLIENT)
code, corps = appel("POST", "/dictee",
                    {"texte": "salut", "duree_minutes": 999}, CLIENT)
assert code == 429 and "Quota" in corps["erreur"]

# Isolation : un autre client ne voit pas l'usage du premier
autre_id, autre_jeton = registres["clients"].creer_client("Autre")
AUTRE = {"X-Ollobu-Client": autre_id, "X-Voix-Jeton": autre_jeton}
code, corps = appel("GET", "/usage", entetes=AUTRE)
assert code == 200 and corps["usage"]["dictee_minutes"] == 0

serveur.shutdown()
serveur.server_close()
faux.shutdown()
faux.server_close()
print("Tous les tests serveur Ollobu passent "
      "(auth client, consentements, quotas, audio Whisper simulé).")
