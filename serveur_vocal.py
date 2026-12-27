"""Serveur du moteur vocal Ollobu : brancher l'outil de Bernard dessus.

Lancement, jeton hors du code :
    VOIX_JETON=un-long-secret python3 serveur_vocal.py

Routes, toutes protégées par l'en-tête X-Voix-Jeton :
    GET  /etat    état du moteur, oreilles et voix
    POST /plan    {"texte": "..."} -> plan de parole phrase par phrase
    POST /profils profils de voix France et Chine
    POST /appel   {"texte": "..."} -> tour d'appel avec le compagnon
    POST /dictee  {"texte": "..."} -> transcription nettoyée en note

Pour un usage réel sur internet, mettre ce serveur derrière HTTPS.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from moteur_vocal import MoteurVocal, decrire_profils

JETON = os.environ.get("VOIX_JETON", "")
PORT = int(os.environ.get("VOIX_PORT", "8770"))


class Gestionnaire(BaseHTTPRequestHandler):
    def _autorise(self):
        return bool(JETON) and self.headers.get("X-Voix-Jeton") == JETON

    def _repondre(self, code, objet):
        corps = json.dumps(objet, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        if not self._autorise():
            return self._repondre(401, {"erreur": "jeton refusé"})
        if self.path == "/etat":
            return self._repondre(200, {"etat": MoteurVocal().etat()})
        return self._repondre(404, {"erreur": "adresse inconnue"})

    def do_POST(self):
        if not self._autorise():
            return self._repondre(401, {"erreur": "jeton refusé"})
        longueur = int(self.headers.get("Content-Length", 0))
        try:
            donnees = json.loads(self.rfile.read(longueur).decode() or "{}")
        except json.JSONDecodeError:
            return self._repondre(400, {"erreur": "JSON invalide"})
        if self.path == "/plan":
            moteur = MoteurVocal(donnees.get("profil", "bernard"))
            return self._repondre(200, {"plan": moteur.decrire_plan(donnees.get("texte", ""))})
        if self.path == "/profils":
            return self._repondre(200, {"profils": decrire_profils()})
        if self.path == "/appel":
            from compagnon import AppelCompagnon
            appel = AppelCompagnon()
            appel.demarrer()
            return self._repondre(200, appel.dire(donnees.get("texte", "")))
        if self.path == "/dictee":
            from dictee import dictee_en_note, nettoyer_transcription
            texte = donnees.get("texte", "")
            return self._repondre(200, {
                "texte": nettoyer_transcription(texte),
                "note": dictee_en_note(texte),
            })
        return self._repondre(404, {"erreur": "adresse inconnue"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if not JETON:
        raise SystemExit("Définis d'abord VOIX_JETON, un long secret hors du code.")
    print(f"Moteur vocal Ollobu sur le port {PORT}. Ctrl+C pour arrêter.")
    HTTPServer(("0.0.0.0", PORT), Gestionnaire).serve_forever()
