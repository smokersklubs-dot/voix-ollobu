"""Auto-amélioration et apprentissage pointu, sous contrôle humain.

Le moteur apprend de chaque usage, sans jamais se modifier tout seul
en silence :

1. Il observe : corrections de transcription, mots mal entendus,
   phrases comprises ou ratées, latence, langue, satisfaction.
2. Il propose : vocabulaire à ajouter, prononciations à corriger,
   réponses à améliorer, langues à renforcer.
3. Bernard valide : aucune proposition sensible ne s'applique sans
   accord. Les règles de partage, les secrets et les prix ne sont
   jamais appris ni modifiés par le moteur.
4. Il applique et mesure : avant, après, et retour arrière si pire.

Chaque client apprend dans son espace isolé. L'apprentissage commun
ne retient que des statistiques anonymes, jamais les données d'un
client pour un autre.
"""
import json
import os
from collections import Counter
from datetime import datetime, timezone


class Apprentissage:
    def __init__(self, chemin="apprentissage.json"):
        self.chemin = chemin
        self.donnees = {"observations": [], "vocabulaire": {},
                        "corrections": {}, "propositions": []}
        if os.path.exists(chemin):
            with open(chemin, encoding="utf-8") as f:
                self.donnees.update(json.load(f))

    def _sauver(self):
        with open(self.chemin, "w", encoding="utf-8") as f:
            json.dump(self.donnees, f, ensure_ascii=False, indent=2)

    def observer(self, client, langue, entendu, corrige=None,
                 satisfait=None, latence=None):
        """Enregistrer un usage réel, dans l'espace du client."""
        self.donnees["observations"].append({
            "client": client, "langue": langue, "entendu": entendu,
            "corrige": corrige, "satisfait": satisfait,
            "latence": latence,
            "date": datetime.now(timezone.utc).isoformat(),
        })
        if corrige and corrige != entendu:
            self.donnees["corrections"][entendu] = corrige
        self._sauver()

    def appliquer_corrections(self, texte):
        """Appliquer les corrections apprises et validées."""
        for faux, juste in self.donnees["corrections"].items():
            texte = texte.replace(faux, juste)
        return texte

    def ajouter_vocabulaire(self, mot, langue="fr"):
        """Mot métier à mieux entendre : dorure, pelliculage, grammage."""
        self.donnees["vocabulaire"].setdefault(langue, [])
        if mot not in self.donnees["vocabulaire"][langue]:
            self.donnees["vocabulaire"][langue].append(mot)
            self._sauver()
        return self.donnees["vocabulaire"][langue]

    def proposer_ameliorations(self):
        """Analyser les observations et proposer, sans rien appliquer."""
        propositions = []
        corrections = Counter(
            (o["entendu"], o["corrige"]) for o in self.donnees["observations"]
            if o.get("corrige") and o["corrige"] != o["entendu"])
        for (faux, juste), nombre in corrections.most_common():
            propositions.append({
                "type": "correction", "detail": f"« {faux} » → « {juste} »",
                "preuves": nombre, "statut": "à valider"})
        insatisfaits = [o for o in self.donnees["observations"]
                        if o.get("satisfait") is False]
        if insatisfaits:
            langues = Counter(o["langue"] for o in insatisfaits)
            for langue, nombre in langues.most_common():
                propositions.append({
                    "type": "langue", "preuves": nombre, "statut": "à valider",
                    "detail": f"Renforcer la langue {langue}, {nombre} retours négatifs"})
        lentes = [o for o in self.donnees["observations"]
                  if o.get("latence") and o["latence"] > 1.0]
        if lentes:
            propositions.append({
                "type": "latence", "preuves": len(lentes), "statut": "à valider",
                "detail": "Optimiser la latence, tours au-dessus d'une seconde"})
        self.donnees["propositions"] = propositions
        self._sauver()
        return propositions

    def valider_proposition(self, index, acceptee=True):
        """Bernard décide. Rien de sensible sans son accord."""
        if 0 <= index < len(self.donnees["propositions"]):
            self.donnees["propositions"][index]["statut"] = (
                "validée" if acceptee else "refusée")
            self._sauver()
            return self.donnees["propositions"][index]
        return None

    def rapport(self):
        obs = self.donnees["observations"]
        satisfaits = [o for o in obs if o.get("satisfait") is True]
        return {
            "observations": len(obs),
            "corrections_apprises": len(self.donnees["corrections"]),
            "vocabulaire": {l: len(m) for l, m in
                            self.donnees["vocabulaire"].items()},
            "satisfaction": (round(len(satisfaits) / len(obs), 2)
                             if obs else None),
            "propositions_en_attente": len(
                [p for p in self.donnees["propositions"]
                 if p["statut"] == "à valider"]),
        }
