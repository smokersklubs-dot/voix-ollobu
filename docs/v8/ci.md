# Vérifier la PR #4 sur GitHub

Le [workflow Contrôles voix](../../.github/workflows/ci.yml) teste la branche `codex/voix-v6-13-22` à chaque envoi de commits. Il ne lance aucune publication. La branche de la PR est le seul déclencheur automatique. Un nouveau passage annule le contrôle précédent s’il tourne encore sur cette branche.

## Lire le résultat

1. Ouvrir [les contrôles de la PR #4](https://github.com/smokersklubs-dot/voix-ollobu/pull/4/checks). Vérifier que le commit affiché en haut de la PR correspond au commit testé.
2. Ouvrir le job **verify**. En cas d’échec, lire la première étape rouge. Une annulation ou une absence de contrôle laisse la qualification en suspens.
3. Corriger sur la même branche. Une exécution existante peut aussi être relancée depuis [GitHub Actions](https://github.com/smokersklubs-dot/voix-ollobu/actions). Le bouton de lancement manuel dépend de la [présence du workflow sur la branche par défaut](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch). Si ce bouton est disponible, sélectionner la branche de la PR #4. Le lancement automatique utilise [l’événement push](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#push).

Le job utilise un seul environnement Ubuntu 24.04 standard. Il est limité à douze minutes, avec Python 3.12 et Node 24. Les actions utilisées sont référencées par leur commit. Les permissions du dépôt sont en lecture seule et les identifiants de récupération du code ne sont pas conservés par Git.

## Couverture

| Étape | Preuve recherchée |
| --- | --- |
| Dépendances | Installation du studio avec les contraintes Linux et vérification des dépendances Python. |
| Moteur et API | Tests unitaires et d’intégration de la suite Python. Le test téléphonique qui exige `models/ggml-base.bin` se déclare ignoré si le modèle est absent. |
| Mesures publiées | Recalcul V7 et V8 sur les 16 paires. Le job échoue si les entrées ne correspondent pas ou si le bilan diffère du calcul. Le résumé affiche le verdict de latence séparément. |
| SDK et lecteur | Tests Node des événements, du traitement audio, des interruptions et de la reprise. |
| Docker | Validation des configurations Compose principale et CPU, construction de la cible `studio`, puis contrôle des modules et ressources dans le conteneur en lecture seule avec réseau désactivé. |
| Chromium | Un appel en boucle locale utilise un micro synthétique et une voix Flite. La transcription et la réponse sont simulées. Le test examine la progression, les délais affichés, l’interruption et trois largeurs d’écran. |
| HTTPS privé | Un second parcours associe deux contextes Chromium indépendants, vérifie les mesures du bilan, la dictée sans envoi et la révocation. Certificat et sons de test temporaires. |

L’installation télécharge les outils de développement et les dépendances publiques. Aucune clé d’IA, donnée client ou connexion à un fournisseur vocal n’est nécessaire. Le test Chromium génère un identifiant éphémère pour un service local en mémoire.

Ce contrôle ne certifie ni la cible de 800 ms, ni une image Docker contenant les modèles, ni un rendu acoustique sur appareil physique. Voir le [banc de conversation avec les modèles](qualification.md) et le [protocole iPhone et Android](mobile.md).
