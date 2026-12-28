"""Consentements Ollobu : accord clair, révocable, par client.

Quatre types, séparés : `voix` (cloner/améliorer sa voix), `dictee`
(traiter ses dictées), `appel` (parler au compagnon),
`apprentissage` (apprendre de ses corrections). Chaque accord garde la version du texte accepté et
son horodatage, chaque révocation aussi : l'historique complet
s'exporte pour le client.

Suppression complète : la voix du client est révoquée
(voix_client.py), ses consentements sont effacés, et la liste des
fichiers audio à supprimer est rendue. La suppression réelle des
fichiers n'a lieu que si un dossier autorisé est passé en
paramètre, et uniquement pour les chemins situés sous ce dossier
(lien symbolique pointant dehors = refusé). Jamais hors dossier.
"""
import copy
import json
import os
from datetime import datetime, timezone
from pathlib import Path

TYPES_CONSENTEMENT = ("voix", "dictee", "appel", "apprentissage")
_ALIAS_TYPES = {"voix": "voix", "dictee": "dictee",
                "dictée": "dictee", "appel": "appel",
                "apprentissage": "apprentissage"}


def _maintenant():
    return datetime.now(timezone.utc).isoformat()


def _type_normalise(type_consentement):
    type_consentement = _ALIAS_TYPES.get(
        str(type_consentement).strip().lower())
    if type_consentement is None:
        raise ValueError(
            f"Type de consentement inconnu : {type_consentement!r} "
            f"({', '.join(TYPES_CONSENTEMENT)})")
    return type_consentement


def _etat_vide():
    return {"accorde": False, "version_texte": None,
            "date_accord": None, "date_revocation": None,
            "historique": []}


class RegistreConsentements:
    """Un registre isolé par client : jamais de fuite entre clients."""

    def __init__(self, chemin="consentements.json"):
        self.chemin = chemin
        self.consentements = {}
        if os.path.exists(chemin):
            with open(chemin, encoding="utf-8") as f:
                self.consentements = json.load(f)

    def _sauver(self):
        # Écriture atomique : fichier temporaire puis remplacement.
        dossier = os.path.dirname(os.path.abspath(self.chemin))
        temporaire = os.path.join(dossier, ".consentements.tmp")
        with open(temporaire, "w", encoding="utf-8") as f:
            json.dump(self.consentements, f, ensure_ascii=False,
                      indent=2)
        os.replace(temporaire, self.chemin)

    def _entree(self, client, type_consentement):
        return (self.consentements.setdefault(client, {})
                .setdefault(type_consentement, _etat_vide()))

    def accorder(self, client, type_consentement, version_texte):
        """Enregistrer un accord, avec version du texte et date."""
        type_consentement = _type_normalise(type_consentement)
        if not str(version_texte).strip():
            raise ValueError("version_texte requise : on doit savoir "
                             "quel texte le client a accepté.")
        entree = self._entree(client, type_consentement)
        entree["accorde"] = True
        entree["version_texte"] = version_texte
        entree["date_accord"] = _maintenant()
        entree["date_revocation"] = None
        entree["historique"].append({
            "action": "accord", "version_texte": version_texte,
            "date": entree["date_accord"]})
        self._sauver()
        return copy.deepcopy(entree)

    def revoquer(self, client, type_consentement):
        """Révoquer un type. True si l'état final est « révoqué ».

        False si ce client n'a jamais rien accordé pour ce type.
        Les autres types ne sont pas touchés.
        """
        type_consentement = _type_normalise(type_consentement)
        entree = (self.consentements.get(client, {})
                  .get(type_consentement))
        if entree is None:
            return False
        if entree["accorde"]:
            entree["accorde"] = False
            entree["date_revocation"] = _maintenant()
            entree["historique"].append({
                "action": "revocation",
                "version_texte": entree["version_texte"],
                "date": entree["date_revocation"]})
            self._sauver()
        return True

    def etat(self, client, type_consentement=None):
        """État courant : un type précis, ou tous d'un coup."""
        if type_consentement is not None:
            type_consentement = _type_normalise(type_consentement)
            entree = (self.consentements.get(client, {})
                      .get(type_consentement))
            return copy.deepcopy(entree) if entree else _etat_vide()
        return {type_: self.etat(client, type_)
                for type_ in TYPES_CONSENTEMENT}

    def est_accorde(self, client, type_consentement):
        return self.etat(client, type_consentement)["accorde"]

    def exporter(self, client):
        """Export complet des consentements d'un client (dict JSON)."""
        return {"client": client, "exporte_le": _maintenant(),
                "consentements": self.etat(client)}

    def export_json(self, client):
        return json.dumps(self.exporter(client),
                          ensure_ascii=False, indent=2)

    # --- suppression complète ---------------------------------------------

    def supprimer_completement(self, client, voix_client=None,
                               dossier_autorise=None,
                               fichiers_audio=None):
        """Tout effacer pour un client, en cascade bornée.

        - voix révoquée dans `voix_client` si fourni, ses fichiers
          audio sont collectés avant révocation ;
        - consentements du client effacés du registre ;
        - fichiers audio : liste rendue dans tous les cas, mais
          suppression réelle seulement sous `dossier_autorise`
          (sans dossier, aucun fichier n'est touché).

        Rend un rapport : voix_revoquee, consentements_supprimes,
        fichiers_a_supprimer, fichiers_supprimes, fichiers_refuses
        (hors dossier), fichiers_introuvables.
        """
        chemins = []
        voix_revoquee = False
        if voix_client is not None:
            voix = getattr(voix_client, "voix", {}).get(client, {})
            for enregistrement in voix.get("enregistrements", []):
                audio = enregistrement.get("audio")
                if audio:
                    chemins.append(audio)
            voix_revoquee = bool(voix_client.revoquer(client))
        for chemin in fichiers_audio or []:
            if chemin:
                chemins.append(chemin)
        # Dédoublonner en gardant l'ordre.
        chemins = list(dict.fromkeys(chemins))

        consentements_supprimes = sorted(
            self.consentements.pop(client, {}).keys())
        self._sauver()

        supprimes, refuses, introuvables = [], [], []
        if dossier_autorise is not None:
            dossier = Path(dossier_autorise).resolve()
            for chemin in chemins:
                candidat = Path(chemin)
                if not candidat.is_absolute():
                    candidat = dossier / candidat
                # resolve() suit les liens : un lien vers dehors
                # ressort hors dossier et sera refusé.
                candidat = candidat.resolve()
                if candidat == dossier or \
                        dossier not in candidat.parents:
                    refuses.append(chemin)
                elif not candidat.is_file():
                    introuvables.append(chemin)
                else:
                    candidat.unlink()
                    supprimes.append(chemin)
        return {
            "client": client,
            "voix_revoquee": voix_revoquee,
            "consentements_supprimes": consentements_supprimes,
            "fichiers_a_supprimer": chemins,
            "fichiers_supprimes": supprimes,
            "fichiers_refuses": refuses,
            "fichiers_introuvables": introuvables,
        }

    # Même geste, nom de la demande côté client.
    demande_suppression_complete = supprimer_completement


# Autre nom courant pour la même classe.
Consentements = RegistreConsentements
