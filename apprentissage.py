"""Façade locale de la même boucle que le studio. L'ancien JSON n'est jamais importé."""

import math
import re
import sqlite3
from pathlib import Path

from engine.glossary import TERMS
from engine.learning import LANGS, MODES, Learning, Snapshot


class Apprentissage:
    """Tests hors ligne dans un périmètre explicite. Pour un client, utiliser l'API authentifiée."""

    def __init__(
        self,
        chemin=":memory:",
        *,
        client,
        compagnon="demo",
        mode="dictation",
        langue="fr",
    ):
        if not all(
            re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", x) for x in (client, compagnon)
        ):
            raise ValueError("Identifiant invalide")
        if mode not in MODES or langue not in LANGS:
            raise ValueError("Mode ou langue invalide")
        if chemin != ":memory:" and Path(chemin).suffix != ".db":
            raise ValueError(
                "Utiliser une nouvelle base .db dédiée aux tests, sans importer le JSON partagé."
            )
        self.client, self.langue, self.mode = client, langue, mode
        self.db = sqlite3.connect(":memory:")
        try:
            self.carnet = Learning(self.db, str(chemin)).scope(client, compagnon)
        except Exception:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def activer(self):
        return self.carnet.update({"action": "enable"})

    def effacer(self):
        return self.carnet.update({"action": "erase"})

    def observer(
        self, client, langue, entendu, corrige=None, satisfait=None, latence=None
    ):
        instance = self.carnet.snapshot()
        if not instance or (client, langue) != (self.client, self.langue):
            raise PermissionError("Consentement, langue ou compte incorrect")
        if satisfait is not None and type(satisfait) is not bool:
            raise ValueError("Avis invalide")
        if latence is not None and (
            type(latence) not in (int, float)
            or not math.isfinite(latence)
            or not 0 <= latence <= 120
        ):
            raise ValueError("Délai invalide")
        if not isinstance(entendu, str) or not 0 < len(entendu) <= 1500:
            raise ValueError("Transcription attendue")
        avis = {}
        if corrige is not None and corrige != entendu:
            # La correction doit être exactement l'une des réécritures du catalogue.
            for code in self.carnet.transform(instance, entendu, langue, self.mode)[2]:
                test = Snapshot(
                    instance.revision, instance.active | {(langue, self.mode, code)}
                )
                if (
                    self.carnet.transform(test, entendu, langue, self.mode)[0]
                    == corrige
                ):
                    avis["correction"] = code
                    break
            else:
                raise ValueError("Correction hors catalogue")
        if satisfait is not None:
            avis["satisfied"] = satisfait
        _, oid = self.carnet.observe(
            instance,
            entendu,
            langue,
            self.mode,
            None if latence is None else round(latence * 1000, 1),
        )
        if avis:
            self.carnet.update({"action": "feedback", "id": oid, **avis})
        return oid

    def verifier_portee(self, client, langue, mode, compagnon):
        if (client, langue, mode, compagnon) != (
            self.client,
            self.langue,
            self.mode,
            self.carnet.key[1],
        ):
            raise PermissionError("Carnet hors du périmètre demandé")

    def traiter(
        self, texte, *, client, langue, mode, compagnon, corrige=None, satisfait=None
    ):
        """Les simulateurs ne constituent pas une mesure de temps de rendu."""
        self.verifier_portee(client, langue, mode, compagnon)
        if self.carnet.snapshot() is None:
            return texte
        resultat = self.appliquer_corrections(texte)
        self.observer(client, langue, texte, corrige=corrige, satisfait=satisfait)
        return resultat

    def appliquer_corrections(self, texte):
        return self.carnet.transform(
            self.carnet.snapshot(), texte, self.langue, self.mode
        )[0]

    def ajouter_vocabulaire(self, mot, langue=None):
        """Vérifie l'éligibilité d'un terme. Seul un essai du pack peut l'activer."""
        if (langue or self.langue) != self.langue or mot not in TERMS[self.langue]:
            raise ValueError("Terme hors catalogue")
        return list(TERMS[self.langue])

    def proposer_ameliorations(self):
        return self.rapport()["proposals"]

    def valider_proposition(self, identifiant, acceptee=True):
        if type(acceptee) is not bool:
            raise ValueError("Décision explicite requise")
        return self.decider(identifiant, "accept" if acceptee else "reject")

    def decider(self, identifiant, action):
        if action not in ("accept", "reject", "apply", "keep", "rollback"):
            raise ValueError("Décision invalide")
        decision = self.carnet.update({"action": action, "id": identifiant})
        return next(p for p in decision["proposals"] if p["id"] == identifiant)

    def rapport(self):
        return self.carnet.report()
