# VOIX-13 à VOIX-22 · Qualification du 28 décembre 2026

**Décision de recette** — Le suivi de commande et les missions internes sont testables dans le studio. La cible de 800 ms est atteinte pour le début du statut sur ce banc local. Elle reste ouverte pour la conversation généraliste et sur téléphone. Aucune validation de production ni comparaison chronométrée sur le matériel des concurrents.

## Délai de réponse

Linux x86-64, CPU partagé, Chromium 158.0.8127.0, modèles chauds, quatre fils Whisper et trois pour la synthèse. Le SDK reçoit un WAV Siwis injecté en temps réel dans le graphe audio. Il transmet en WebSocket au serveur, reçoit du vrai PCM Kitten Pico et le joue dans AudioWorklet. Les deux comptes de démonstration ont la même référence de commande. Amélie annonce « Prête » et Théo « Expédiée ». Le premier mot porte toute la réponse. Aucune formule d’attente n’entre dans la mesure.

Les 16 paires alternent l’ordre des profils, avec le même WAV d’entrée par série. La référence conserve la détection et le décodage usuels du service, avec la même correction des bords silencieux et les mêmes mots de statut préchargés. Le profil rapide vérifie une intention de lecture fermée et peut réduire l’attente de silence. Cette comparaison ne mesure pas un remplacement de Qwen par une réponse précalculée. La source métier décide du statut des deux côtés.

| Depuis la dernière trame d’entrée active | Référence | Lecture rapide |
|---|---:|---:|
| Transcription finale, médiane | 739 ms | 381 ms |
| Réponse textuelle, médiane | 740 ms | 381,5 ms |
| Premier signal logiciel, médiane | 750 ms | 390 ms |
| Premier bloc vocal actif, médiane | 830 ms | **468 ms** |
| Étendue observée du premier bloc actif | 760–1 001 ms | 440–590 ms |
| Réponses justes démarrées sous 800 ms | 6/16 | **16/16** |
| Dernier bloc actif, médiane | 1 290 ms | 905 ms |
| Dernier bloc actif sous 800 ms | 0/16 | 8/16 |
| Vidage confirmé, médiane | 1 521 ms | 1 141 ms |

Le chronomètre du navigateur part du dernier événement micro de niveau RMS ≥ 0,008 et va jusqu’au premier événement de sortie ≥ 0,015. Ce seuil est plus exigeant que le tout premier échantillon non nul. Il mesure le rendu logiciel à la granularité des événements, avec latence de notification. Une oreille, le convertisseur, le haut-parleur et la sortie Bluetooth ne sont pas instrumentés. La fin du mot « Expédiée » est plus tardive que son début. Il ne faut pas lire 468 ms comme la durée d’une réponse complète.

[Mesures agrégées](v6/bilan.json) · [6 paires sur statut configuré](v6/status.json) · [6 paires avec consultation SQLite](v6/status-sql.json) · [4 paires sur une seconde formulation avec SQLite](v6/status-long.json)

Dans les quatre essais rapides sur « Quel est le statut de ma commande ? », la transcription brute contient « Quelle » au lieu de « Quel ». La consultation reste correcte. Les deux orthographes sont acceptées pour cette lecture. La dictée et le carnet de corrections gardent leur fonctionnement initial. Le nombre de formulations, de locuteurs et d’ordinateurs est trop faible pour estimer un taux d’erreur général ou une garantie de service.

Un [contrôle final indépendant](v6/controle-final.json) après la reprise des tests de mission a donné 451 et 470 ms en lecture rapide, contre 810 et 831 ms en référence. Ces deux paires sont exclues du bilan initial.

## Conversation ouverte

[Qwen3 0,6B Q8 habituel](v6/dialogue.json) et [profil court facultatif](v6/dialogue-court.json). Les quatre essais par profil incluent les deux voix et deux questions synthétiques. Le modèle a bien produit Paris et 48 dans chaque série. Les chiffres ci-dessous mesurent le **début du son**, qui peut précéder l’information dans une phrase longue.

| Question | Habituel, Amélie puis Théo | Profil court, Amélie puis Théo |
|---|---|---|
| Capitale de la France | 1 801 / 1 650 ms | 1 210 / 1 110 ms |
| Six fois huit | 1 880 / 1 850 ms | 1 680 / 1 850 ms |

Le profil `VOICE_QUICK_FACTS=1` est réservé au dialogue local sans service métier. Il reconnaît certaines questions françaises brèves. Il conserve la consigne du modèle et retire une répétition exacte du sujet si la réponse est un nom propre ou un résultat numérique isolé. Le calcul du dialogue démarre après validation du tour. Les essais de consignes imposant une réponse en un mot ont produit des erreurs et ont été écartés. Les deux séries sont de petites exécutions distinctes, sans garantie de gain statistique. Le modèle reste susceptible d’erreurs. Ne pas s’en servir pour engager un prix ou une commande.

Le [profil CPU historique](../docker-compose.cpu.yml) ajouté sur la branche principale choisit Qwen3 8B et suggère un repli 4B. Ces poids ne sont pas ceux des mesures. Les ports de ce fichier ont été limités au poste local. Ne pas lancer deux chaînes vocales. Pour comparer le cerveau seul, si le modèle est déjà installé et autorisé, démarrer uniquement le service `cerveau` de ce fichier. Définir `VOICE_LLM_URL=http://127.0.0.1:11434` et `VOICE_MODEL=qwen3:8b` pour le lanceur Python du studio. Le simulateur historique distinct emploie `MODELE_LOCAL_URL` et `MODELE_LOCAL_NOM`. Aucun essai 8B, 4B ou de capacité pour des dizaines de clients n’est revendiqué.

## Couverture et réserves

| Chantier | Vérification réalisée | Réserve principale |
|---|---|---|
| 13 · Réactivité | 32 tours appariés et 8 tours Qwen, détails ci-dessus | Généraliste et appareils au-dessus du seuil ou non mesurés |
| 14 · Interruption | [Pause en 52 ms](v6/duplex.json) avec confirmation retardée de 320 ms. Aucun texte tardif rendu sous garde. [Écho et double parole](v6/echo.json) | Signal injecté, reconnaissance et dialogue doublés sur ce banc de retard |
| 15 · Voix | Intégrité des trois packs, [15 profils français](kitten-fr.md). Amélie et Théo distincts sur les parcours chronométrés | Évaluation de préférence et de diction sur plus de locuteurs |
| 16 · Émotion | [16 WAV comparés](v6/emotions.md), intonation, souffle optionnel et pauses. Pause d’Amélie après « Je comprends » de 176 à 382 ms | Réconfort subtil. Pas d’étude humaine en aveugle |
| 17 · Continuité | Accord, reprise par référence pendant 24 h, redémarrage, expiration, retrait et absence d’écriture sur lecture incomplète | La reprise ne rejoue ni audio ni historique privé |
| 18 · Compagnons | [Rendu et interruption](v6/rendu-compagnons.json). Retour de la bouche au repos, regard et expression pilotés par le rendu | Mouvement par énergie sur Kitten sans alignement phonétique mesuré. Personnages de l’application à vérifier sur appareil |
| 19 · Missions | [Parcours vocal](../tests/browser_mission.py) avec Whisper, Amélie et deux tours. Proposition, validation par clic, tâche SQLite ouverte puis clôturée, oubli vérifié | Aucune action externe dans Ollobu ni envoi client |
| 20 · Mobile | [Profils émulés iPhone 13 et Pixel 7](v6/mobile.json). Cinq confirmations de capture chacun, dont quatre reprises | Aucun téléphone physique. Safari, Bluetooth, verrouillage et arrière-plan natif à [qualifier](device-check.md) |
| 21 · Téléphonie | [Pont Asterisk](telephonie-v6.md) testé sur sockets locales. Flite et Whisper réels sur un tour. Huit tests réussis | Standard et AMI simulés. Aucun opérateur, numéro public, reçu acoustique ou appel facturé |
| 22 · SDK et entreprises | [API, SDK, quotas, rôles](v6/entreprises.md). Quatre comptes, deux organisations, refus, concurrence, effacement et changement de rôle | Gestion commerciale, droits de redistribution, authentification finale et charge à qualifier |

## Reproduire les essais

Avec Python 3.12, Node 24, les [dépendances et modèles du studio](../README.md), Playwright et Chromium installés localement, exécuter les commandes depuis la racine du dépôt. Utiliser un répertoire temporaire privé pour les nouvelles preuves.

```sh
export CHROMIUM_PATH=/chemin/vers/chromium
export OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python -W error test_moteur_vocal.py
python -W error -m unittest discover -v
node --test tests/sdk*.mjs
python -S -m scripts.kitten_fr --check --pack all
python -m scripts.score_latency --require-all docs/v6/status*.json
out=$(mktemp -d)
MISSION_TEST=1 STATUS_REPORT="$out/court.json" python -m tests.browser_status
STATUS_PAIRS=4 STATUS_QUESTION="Quel est le statut de ma commande ?" STATUS_REPORT="$out/long.json" python -m tests.browser_status
python -m scripts.score_latency --require-all "$out/court.json" "$out/long.json"
DIALOGUE_REPORT="$out/dialogue.json" python -m tests.browser_dialogue
VOICE_QUICK_FACTS=1 DIALOGUE_REPORT="$out/dialogue-court.json" python -m tests.browser_dialogue
for name in browser_mobile browser_echo browser_duplex_delay browser_call_trace browser_companion browser_studio_local browser_learning
do
  python -m tests.$name
done
MODEL_THREADS=1 python -m tests.browser_expression
VOICE_LEARN_REAL=1 python -m tests.browser_learning
python -m tests.browser_learning_call
python -m scripts.learning_demo
```

**Exécution locale** — 178 tests Python et 99 tests Node réussis sur le dernier passage, en plus du script historique. Le banc de missions utilise un flux synthétique injecté dans Web Audio. Les autres tests de permissions et de redémarrage combinent doubles contrôlés, WebSockets réels et SQLite. Les contrôles de configuration Compose passent sur les deux fichiers. Aucun moteur Docker ni appareil USB audio disponible sur cet hôte. Aucun déploiement, fusion ni appel d’API payante. Les contrôles GitHub restent manuels.

La commande `node tests/device-matrix.mjs --require-mobile` renvoie 2 sans rapport matériel. Cette absence est bloquante pour la réception sur téléphones. Le diagnostic local autonome de microphone ne valide pas cette matrice.
