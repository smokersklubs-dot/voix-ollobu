"""Multi-clients : chaque client a son espace, isolé des autres.

Le moteur vocal ne tourne pas sur l'ordinateur de Bernard. Il tourne
sur un serveur, interne au produit, et sert tous les clients. Chaque
client a son compte, son jeton, ses profils de voix, sa mémoire et
ses dictées, séparés des autres. Un client ne voit jamais les
données d'un autre.
"""
import hashlib
import json
import os
import secrets


class RegistreClients:
    def __init__(self, chemin="clients.json"):
        self.chemin = chemin
        self.clients = {}
        if os.path.exists(chemin):
            with open(chemin, encoding="utf-8") as f:
                self.clients = json.load(f)

    def _sauver(self):
        with open(self.chemin, "w", encoding="utf-8") as f:
            json.dump(self.clients, f, ensure_ascii=False, indent=2)

    @staticmethod
    def _empreinte(jeton):
        return hashlib.sha256(jeton.encode()).hexdigest()

    def creer_client(self, nom, langue="fr-FR"):
        """Créer un client, rendre son jeton une seule fois."""
        identifiant = secrets.token_hex(6)
        jeton = secrets.token_urlsafe(32)
        self.clients[identifiant] = {
            "nom": nom, "langue": langue,
            "jeton_empreinte": self._empreinte(jeton),
            "profils_voix": [], "actif": True,
        }
        self._sauver()
        return identifiant, jeton

    def authentifier(self, identifiant, jeton):
        client = self.clients.get(identifiant)
        if not client or not client["actif"]:
            return None
        if secrets.compare_digest(client["jeton_empreinte"],
                                  self._empreinte(jeton or "")):
            return client
        return None

    def revoquer(self, identifiant):
        if identifiant in self.clients:
            self.clients[identifiant]["actif"] = False
            self._sauver()
            return True
        return False
