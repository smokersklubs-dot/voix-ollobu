# OL-00 / OL-04 — Fiabiliser le verdict de latence

Base inspectée : f377533f380cb22f50240a08d1ea93b169260b62. Branche indépendante de la PR #6.

Le diagnostic natif `latence.py` refuse les entrées invalides et ne déclare plus son budget respecté lorsqu'un maillon a enregistré des échecs, même s'il reste des mesures favorables. Il identifie explicitement les estimations de maillons, distinctes d'une réponse correcte et audible de bout en bout. La propriété `qualification_conversation` reste fausse pour ce harnais, y compris si ses mesures séparées sont bonnes. Aucun changement au moteur vocal ou aux poids.

Exécuté localement (Python 3.12.16) : `python3 test_latence_phrases.py` réussi (assertions historiques, 15 langues, simulation) ; `python3 -m unittest -v test_qualification_latence.py` : 4/4 réussis, aucun ignoré (doubles de test locaux). La première exécution a détecté une mention de rapport manquante, corrigée et revalidée. Pas d'inférence, aucun gain de latence revendiqué. La campagne indépendante réelle de 150 tours, cible 143/150 sous 800 ms utiles, reste à exécuter. Aucune dépense, fusion ni déploiement.
