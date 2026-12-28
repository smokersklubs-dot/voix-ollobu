"""Multi-clients : chaque client a son espace, isolé des autres.

Le moteur vocal ne tourne pas sur l'ordinateur de Bernard. Il tourne
sur un serveur, interne au produit, et sert tous les clients. Chaque
client a son compte, son jeton, ses profils de voix, sa mémoire et
ses dictées, séparés des autres. Un client ne voit jamais les
données d'un autre.

Cycle de vie du jeton :
- rotation : un nouveau jeton remplace l'ancien, invalidé aussitôt ;
- expiration optionnelle : après la date, le jeton ne passe plus ;
- suspension : blocage temporaire, réversible, distinct de la
  révocation définitive (`actif` à False).

Rétrocompatible : un ancien clients.json sans les champs
`suspendu` / `jeton_expiration` se lit avec les valeurs par défaut
(non suspendu, pas d'expiration).
"""
import hashlib
import json
import os
import secrets
from datetime import datetime, timezone

# Sentinelle : « ne pas toucher à l'expiration actuelle » lors d'une
# rotation, à distinguer de None qui veut dire « pas d'expiration ».
_INCHANGE = object()


def _normaliser_expiration(expiration):
    """Rendre une date d'expiration en texte ISO UTC, ou None.

    Accepte None, un datetime ou un texte ISO (avec ou sans fuseau ;
    sans fuseau, on suppose UTC). Lève ValueError si illisible.
    """
    if expiration is None:
        return None
    if isinstance(expiration, str):
        texte = expiration.strip()
        if not texte:
            return None
        try:
            expiration = datetime.fromisoformat(
                texte.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(
                f"Expiration illisible : {expiration!r}") from None
    if not isinstance(expiration, datetime):
        raise ValueError(f"Expiration illisible : {expiration!r}")
    if expiration.tzinfo is None:
        expiration = expiration.replace(tzinfo=timezone.utc)
    return expiration.astimezone(timezone.utc).isoformat()


def _lire_expiration(texte):
    """Relire une expiration stockée ; None si absente ou illisible."""
    if not texte:
        return None
    try:
        return datetime.fromisoformat(str(texte).replace("Z", "+00:00"))
    except ValueError:
        return None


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

    def creer_client(self, nom, langue="fr-FR", expiration=None):
        """Créer un client, rendre son jeton une seule fois.

        `expiration` optionnelle (datetime ou texte ISO) : passé
        cette date, le jeton ne sera plus accepté.
        """
        expiration = _normaliser_expiration(expiration)
        identifiant = secrets.token_hex(6)
        jeton = secrets.token_urlsafe(32)
        self.clients[identifiant] = {
            "nom": nom, "langue": langue,
            "jeton_empreinte": self._empreinte(jeton),
            "profils_voix": [], "actif": True,
            "suspendu": False, "jeton_expiration": expiration,
        }
        self._sauver()
        return identifiant, jeton

    def authentifier(self, identifiant, jeton, maintenant=None):
        """Rendre le client si le jeton est bon, sinon None.

        Refuse un client révoqué, suspendu, ou dont le jeton a expiré.
        `maintenant` (datetime ou texte ISO) sert surtout aux tests.
        """
        client = self.clients.get(identifiant)
        if not client or not client.get("actif", True):
            return None
        if client.get("suspendu", False):
            return None
        expiration = _lire_expiration(client.get("jeton_expiration"))
        if expiration is not None:
            if maintenant is None:
                instant = datetime.now(timezone.utc)
            else:
                instant = _lire_expiration(
                    _normaliser_expiration(maintenant))
            if instant >= expiration:
                return None
        empreinte = client.get("jeton_empreinte") or ""
        if secrets.compare_digest(empreinte,
                                  self._empreinte(jeton or "")):
            return client
        return None

    def tourner_jeton(self, identifiant, expiration=_INCHANGE):
        """Rotation : nouveau jeton, l'ancien est invalidé aussitôt.

        Rend le nouveau jeton (une seule fois), ou None si le client
        est inconnu ou révoqué. Sans `expiration`, l'expiration
        actuelle est conservée ; `expiration=None` la retire ;
        une date la remplace. La suspension éventuelle reste.
        """
        client = self.clients.get(identifiant)
        if not client or not client.get("actif", True):
            return None
        if expiration is not _INCHANGE:
            client["jeton_expiration"] = _normaliser_expiration(
                expiration)
        jeton = secrets.token_urlsafe(32)
        client["jeton_empreinte"] = self._empreinte(jeton)
        client.setdefault("suspendu", False)
        client.setdefault("jeton_expiration", None)
        self._sauver()
        return jeton

    # Même geste, autre nom courant.
    renouveler_jeton = tourner_jeton

    def definir_expiration(self, identifiant, expiration):
        """Poser ou retirer (None) l'expiration du jeton."""
        client = self.clients.get(identifiant)
        if not client:
            return False
        client["jeton_expiration"] = _normaliser_expiration(expiration)
        self._sauver()
        return True

    def suspendre(self, identifiant):
        """Blocage temporaire et réversible (≠ révocation)."""
        client = self.clients.get(identifiant)
        if not client or not client.get("actif", True):
            return False
        client["suspendu"] = True
        self._sauver()
        return True

    def reactiver(self, identifiant):
        """Lever une suspension. Ne ressuscite pas un révoqué."""
        client = self.clients.get(identifiant)
        if not client or not client.get("actif", True):
            return False
        client["suspendu"] = False
        self._sauver()
        return True

    def revoquer(self, identifiant):
        """Révocation définitive : le jeton ne passera plus jamais."""
        if identifiant in self.clients:
            self.clients[identifiant]["actif"] = False
            self._sauver()
            return True
        return False

    def statut(self, identifiant):
        """État public du client, sans empreinte de jeton."""
        client = self.clients.get(identifiant)
        if not client:
            return None
        return {
            "identifiant": identifiant,
            "nom": client.get("nom"),
            "langue": client.get("langue"),
            "actif": client.get("actif", True),
            "suspendu": client.get("suspendu", False),
            "jeton_expiration": client.get("jeton_expiration"),
        }
