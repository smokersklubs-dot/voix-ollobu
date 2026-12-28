"""Comptes Ollobu : plans, quotas mensuels, usage, audit.

Chaque client (voir clients.py) a un compte avec un plan. Le plan
donne des quotas mensuels de dictée et d'appel, en minutes et en
requêtes. Avant chaque usage on vérifie le quota, après on
enregistre l'usage réel. L'export facturation produit du JSON ou
du CSV en mémoire, prêt à brancher sur un vrai paiement plus tard :
ici, aucun paiement réel, aucun appel payant.

Les prix des plans sont des valeurs de départ à valider par
Bernard, pas des tarifs publiés.

Journal d'audit : création, changement de plan, rotation,
révocation, dépassement de quota. Un jeton n'est jamais journalisé
en clair : toute clé évoquant un secret est masquée d'office, et
il ne faut de toute façon jamais passer de jeton ici.
"""
import csv
import io
import json
import math
import os
from datetime import date, datetime, timezone

PLANS = {
    "gratuit": {
        "nom": "Gratuit", "prix_mensuel_eur": 0,
        "quotas": {"dictee_minutes": 30, "dictee_requetes": 100,
                   "appel_minutes": 15, "appel_requetes": 50},
    },
    "pro": {
        "nom": "Pro", "prix_mensuel_eur": 29,
        "quotas": {"dictee_minutes": 600, "dictee_requetes": 2000,
                   "appel_minutes": 300, "appel_requetes": 1000},
    },
    "equipe": {
        "nom": "Équipe", "prix_mensuel_eur": 99,
        "quotas": {"dictee_minutes": 3000, "dictee_requetes": 10000,
                   "appel_minutes": 1500, "appel_requetes": 5000},
    },
}

TYPES_USAGE = ("dictee", "appel")
_ALIAS_TYPES = {"dictée": "dictee", "dictee": "dictee",
                "appel": "appel", "appels": "appel",
                "dictées": "dictee"}

# Toute clé contenant un de ces mots est masquée dans l'audit.
_MOTS_SECRETS = ("jeton", "token", "secret", "mot_de_passe",
                 "password", "cle_api", "api_key", "empreinte")


def _maintenant():
    return datetime.now(timezone.utc)


def _mois_normalise(mois):
    """Rendre « AAAA-MM » depuis None, une date ou un texte."""
    if mois is None:
        return _maintenant().strftime("%Y-%m")
    if isinstance(mois, (datetime, date)):
        return mois.strftime("%Y-%m")
    texte = str(mois).strip()
    try:
        datetime.strptime(texte, "%Y-%m")
    except ValueError:
        raise ValueError(f"Mois illisible : {mois!r} "
                         "(format attendu AAAA-MM)") from None
    return texte


def _type_normalise(type_usage):
    type_usage = _ALIAS_TYPES.get(str(type_usage).strip().lower())
    if type_usage is None:
        raise ValueError(f"Type d'usage inconnu : {type_usage!r} "
                         "(dictee ou appel)")
    return type_usage


def _quantite_valide(valeur, nom):
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise ValueError(f"{nom} doit être un nombre : {valeur!r}")
    if not math.isfinite(valeur) or valeur <= 0:
        raise ValueError(f"{nom} doit être positif : {valeur!r}")
    return valeur


def _masquer(valeur, cle=""):
    """Copie profonde où toute valeur sous une clé secrète est masquée."""
    if any(mot in cle.lower() for mot in _MOTS_SECRETS):
        return "[masqué]"
    if isinstance(valeur, dict):
        return {k: _masquer(v, str(k)) for k, v in valeur.items()}
    if isinstance(valeur, (list, tuple)):
        return [_masquer(v, cle) for v in valeur]
    return valeur


def _usage_vide():
    return {"dictee_minutes": 0, "dictee_requetes": 0,
            "appel_minutes": 0, "appel_requetes": 0}


class Comptes:
    """Plans, quotas et usage, un compte isolé par client."""

    def __init__(self, chemin="comptes.json"):
        self.chemin = chemin
        self.donnees = {"comptes": {}, "journal_audit": []}
        if os.path.exists(chemin):
            with open(chemin, encoding="utf-8") as f:
                charge = json.load(f)
            if isinstance(charge, dict):
                self.donnees["comptes"] = charge.get("comptes", {})
                self.donnees["journal_audit"] = charge.get(
                    "journal_audit", [])

    def _sauver(self):
        # Écriture atomique : fichier temporaire puis remplacement.
        dossier = os.path.dirname(os.path.abspath(self.chemin))
        temporaire = os.path.join(dossier, ".comptes.tmp")
        with open(temporaire, "w", encoding="utf-8") as f:
            json.dump(self.donnees, f, ensure_ascii=False, indent=2)
        os.replace(temporaire, self.chemin)

    # --- comptes et plans -------------------------------------------------

    def creer_compte(self, client, plan="gratuit"):
        """Créer le compte du client (sans effet s'il existe déjà)."""
        if plan not in PLANS:
            raise ValueError(f"Plan inconnu : {plan!r} "
                             f"({', '.join(PLANS)})")
        if client in self.donnees["comptes"]:
            return self.compte(client)
        self.donnees["comptes"][client] = {
            "plan": plan, "cree_le": _maintenant().isoformat(),
            "usage": {},
        }
        self._journaliser(client, "creation_compte", {"plan": plan})
        self._sauver()
        return self.compte(client)

    def compte(self, client):
        compte = self.donnees["comptes"].get(client)
        if compte is None:
            return None
        return {"client": client, "plan": compte["plan"],
                "cree_le": compte.get("cree_le"),
                "quotas": dict(PLANS[compte["plan"]]["quotas"])}

    def changer_plan(self, client, plan):
        if plan not in PLANS:
            raise ValueError(f"Plan inconnu : {plan!r}")
        compte = self.donnees["comptes"].get(client)
        if compte is None:
            return None
        ancien = compte["plan"]
        compte["plan"] = plan
        self._journaliser(client, "changement_plan",
                          {"ancien_plan": ancien, "plan": plan})
        self._sauver()
        return self.compte(client)

    def quotas(self, client):
        compte = self.donnees["comptes"].get(client)
        if compte is None:
            return None
        return dict(PLANS[compte["plan"]]["quotas"])

    # --- usage et quotas --------------------------------------------------

    def usage(self, client, mois=None):
        """Usage du mois (zéros si rien), isolé par client et mois."""
        mois = _mois_normalise(mois)
        compte = self.donnees["comptes"].get(client)
        if compte is None:
            return None
        usage = _usage_vide()
        usage.update(compte.get("usage", {}).get(mois, {}))
        return usage

    def restant(self, client, mois=None):
        quotas = self.quotas(client)
        if quotas is None:
            return None
        usage = self.usage(client, mois)
        return {cle: round(max(0, quotas[cle] - usage[cle]), 6)
                for cle in quotas}

    def _verifier(self, client, type_usage, quantite, mois, requetes):
        """Le contrôle seul, sans journaliser. Rend un dict complet."""
        compte = self.donnees["comptes"].get(client)
        if compte is None:
            return {"autorise": False, "client": client, "mois": mois,
                    "type_usage": type_usage, "quantite": quantite,
                    "raison": "Compte inconnu : créer le compte "
                              "avant tout usage."}
        quotas = PLANS[compte["plan"]]["quotas"]
        usage = self.usage(client, mois)
        cle_minutes = f"{type_usage}_minutes"
        cle_requetes = f"{type_usage}_requetes"
        autorise = (
            usage[cle_minutes] + quantite <= quotas[cle_minutes]
            and usage[cle_requetes] + requetes
            <= quotas[cle_requetes])
        raison = "Quota suffisant." if autorise else (
            f"Quota {type_usage} du plan {compte['plan']} dépassé "
            f"pour {mois} : {usage[cle_minutes]}/{quotas[cle_minutes]}"
            f" minutes, {usage[cle_requetes]}/"
            f"{quotas[cle_requetes]} requêtes.")
        return {"autorise": autorise, "client": client, "mois": mois,
                "type_usage": type_usage, "quantite": quantite,
                "requetes": requetes, "raison": raison,
                "usage": usage, "quotas": dict(quotas),
                "restant": self.restant(client, mois)}

    def verifier_quota(self, client, type_usage, quantite=1,
                       mois=None, requetes=1):
        """Vérifier avant usage : dict avec `autorise` et `raison`.

        `quantite` est en minutes. Un refus est journalisé comme
        dépassement.
        """
        type_usage = _type_normalise(type_usage)
        quantite = _quantite_valide(quantite, "quantite")
        requetes = _quantite_valide(requetes, "requetes")
        resultat = self._verifier(client, type_usage, quantite,
                                  _mois_normalise(mois), requetes)
        if not resultat["autorise"] and "usage" in resultat:
            self._journaliser(client, "depassement_quota", {
                "type_usage": type_usage, "quantite": quantite,
                "mois": resultat["mois"]})
            self._sauver()
        return resultat

    def autorise(self, client, type_usage, quantite=1, mois=None):
        """Version courte booléenne de verifier_quota (sans audit)."""
        return self._verifier(
            client, _type_normalise(type_usage),
            _quantite_valide(quantite, "quantite"),
            _mois_normalise(mois), 1)["autorise"]

    def enregistrer_usage(self, client, type_usage, quantite=1,
                          mois=None, requetes=1):
        """Enregistrer l'usage réel, refusé si le quota dépasserait.

        En cas de refus, rien n'est compté et le dépassement est
        journalisé. Rend le même dict que verifier_quota, avec
        l'usage à jour si accepté.
        """
        type_usage = _type_normalise(type_usage)
        quantite = _quantite_valide(quantite, "quantite")
        requetes = _quantite_valide(requetes, "requetes")
        mois = _mois_normalise(mois)
        resultat = self._verifier(client, type_usage, quantite,
                                  mois, requetes)
        if not resultat["autorise"]:
            if "usage" in resultat:
                self._journaliser(client, "depassement_quota", {
                    "type_usage": type_usage, "quantite": quantite,
                    "mois": mois})
                self._sauver()
            return resultat
        compte = self.donnees["comptes"][client]
        usage_mois = compte.setdefault("usage", {}).setdefault(
            mois, _usage_vide())
        for cle in _usage_vide():
            usage_mois.setdefault(cle, 0)
        cle_minutes = f"{type_usage}_minutes"
        cle_requetes = f"{type_usage}_requetes"
        usage_mois[cle_minutes] = round(
            usage_mois[cle_minutes] + quantite, 6)
        usage_mois[cle_requetes] += requetes
        self._sauver()
        resultat["usage"] = self.usage(client, mois)
        resultat["restant"] = self.restant(client, mois)
        resultat["raison"] = "Usage enregistré."
        return resultat

    # --- export facturation (aucun paiement réel) -------------------------

    def _ligne_facturation(self, client, mois):
        compte = self.donnees["comptes"][client]
        plan = PLANS[compte["plan"]]
        return {"client": client, "mois": mois,
                "plan": compte["plan"],
                "prix_mensuel_eur": plan["prix_mensuel_eur"],
                "usage": self.usage(client, mois),
                "quotas": dict(plan["quotas"])}

    def export_facturation(self, client=None, mois=None,
                           format="json"):
        """Export prêt pour facturation, en mémoire (texte rendu).

        Un client précis ou tous. Aucun paiement n'est déclenché.
        """
        mois = _mois_normalise(mois)
        if client is not None:
            if client not in self.donnees["comptes"]:
                raise ValueError(f"Compte inconnu : {client!r}")
            clients = [client]
        else:
            clients = sorted(self.donnees["comptes"])
        lignes = [self._ligne_facturation(c, mois) for c in clients]
        if format == "json":
            return json.dumps(
                {"genere_le": _maintenant().isoformat(),
                 "mois": mois, "lignes": lignes,
                 "paiement": "aucun : export seulement, "
                             "à brancher sur un prestataire"},
                ensure_ascii=False, indent=2)
        if format == "csv":
            sortie = io.StringIO()
            colonnes = ["client", "mois", "plan", "prix_mensuel_eur",
                        "dictee_minutes", "dictee_requetes",
                        "appel_minutes", "appel_requetes"]
            auteur = csv.DictWriter(sortie, fieldnames=colonnes,
                                    lineterminator="\n")
            auteur.writeheader()
            for ligne in lignes:
                auteur.writerow({
                    "client": ligne["client"], "mois": mois,
                    "plan": ligne["plan"],
                    "prix_mensuel_eur": ligne["prix_mensuel_eur"],
                    **ligne["usage"]})
            return sortie.getvalue()
        raise ValueError(f"Format inconnu : {format!r} (json ou csv)")

    exporter_facturation = export_facturation

    # --- journal d'audit --------------------------------------------------

    def _journaliser(self, client, evenement, details=None):
        self.donnees["journal_audit"].append({
            "date": _maintenant().isoformat(),
            "client": client, "evenement": evenement,
            "details": _masquer(details or {}),
        })

    def journaliser_evenement(self, client, evenement, details=None):
        """Noter un événement compte (rotation, révocation, …).

        Ne jamais passer de jeton : les clés secrètes sont masquées,
        mais un secret sous un nom innocent resterait lisible.
        """
        self._journaliser(client, evenement, details)
        self._sauver()

    def noter_rotation(self, client):
        self.journaliser_evenement(client, "rotation_jeton")

    def noter_revocation(self, client):
        self.journaliser_evenement(client, "revocation")

    def journal_audit(self, client=None):
        """Copie du journal, pour un client ou en entier."""
        entrees = self.donnees["journal_audit"]
        if client is not None:
            entrees = [e for e in entrees if e["client"] == client]
        return json.loads(json.dumps(entrees))


# Autre nom courant pour la même classe.
GestionComptes = Comptes
