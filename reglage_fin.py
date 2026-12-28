"""Niveau 3 : réglage fin des modèles, par langue, en sécurité.

Préparer, pas improviser :
1. Collecter les phrases réelles validées, par langue, avec accord
2. Séparer entraînement et test, le test ne sert jamais à entraîner
3. Mesurer avant : taux d'erreur de transcription, satisfaction, latence
4. Régler finement le modèle de la langue, sur le serveur
5. Mesurer après, sur les mêmes phrases de test
6. Mettre en production seulement si c'est mieux, sinon retour arrière

Aucune phrase d'un client n'entraîne le modèle commun sans accord
clair et anonymisation. Les prix, marges et secrets sont exclus.
"""

import json
import os
import random


def taux_erreur_mots(reference, hypothese):
    """Taux d'erreur de mots entre texte attendu et texte entendu."""
    ref = reference.lower().split()
    hyp = hypothese.lower().split()
    if not ref:
        return 0.0 if not hyp else 1.0
    distances = list(range(len(hyp) + 1))
    for i, mot_ref in enumerate(ref, 1):
        precedent, distances[0] = distances[0], i
        for j, mot_hyp in enumerate(hyp, 1):
            courant = distances[j]
            distances[j] = min(
                distances[j] + 1,
                distances[j - 1] + 1,
                precedent + (0 if mot_ref == mot_hyp else 1),
            )
            precedent = courant
    return round(distances[len(hyp)] / len(ref), 3)


class JeuDePhrases:
    """Phrases réelles validées, par langue, prêtes pour le réglage fin."""

    def __init__(self, chemin="phrases_reglage.json"):
        self.chemin = chemin
        self.phrases = []
        if os.path.exists(chemin):
            with open(chemin, encoding="utf-8") as f:
                self.phrases = json.load(f)

    def _sauver(self):
        with open(self.chemin, "w", encoding="utf-8") as f:
            json.dump(self.phrases, f, ensure_ascii=False, indent=2)

    def ajouter(self, langue, texte, audio=None, accord=False, anonymise=True):
        if accord is not True or anonymise is not True:
            return (
                None,
                "Accord du client et anonymisation requis avant tout réglage fin.",
            )
        phrase = {
            "langue": langue,
            "texte": texte,
            "audio": audio,
            "accord": True,
            "anonymise": anonymise,
        }
        self.phrases.append(phrase)
        self._sauver()
        return phrase, "ok"

    def separer(self, langue, part_test=0.2, graine=42):
        phrases = [p for p in self.phrases if p["langue"] == langue]
        melange = list(phrases)
        random.Random(graine).shuffle(melange)
        nombre_test = max(1, int(len(melange) * part_test)) if melange else 0
        return melange[nombre_test:], melange[:nombre_test]

    def plan_langue(self, langue, minimum=200):
        entrainement, test = self.separer(langue)
        total = len(entrainement) + len(test)
        return {
            "langue": langue,
            "phrases": total,
            "entrainement": len(entrainement),
            "test": len(test),
            "minimum_conseille": minimum,
            "pret": total >= minimum,
            "manque": max(0, minimum - total),
        }


def decision_mise_en_production(avant, apres):
    """Mettre en production seulement si toutes les mesures s'améliorent
    ou restent égales, et au moins une s'améliore vraiment."""
    cles = ["taux_erreur", "latence"]
    pire = [c for c in cles if apres.get(c, 0) > avant.get(c, 0)]
    mieux = [c for c in cles if apres.get(c, 0) < avant.get(c, 0)]
    if pire:
        return False, f"Retour arrière : {', '.join(pire)} se dégrade."
    if not mieux:
        return False, "Aucun progrès mesuré, on garde le modèle actuel."
    return True, f"Progrès mesuré sur {', '.join(mieux)}, mise en production."
