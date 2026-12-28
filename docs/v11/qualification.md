# V11 · Délai de conversation locale

**Le seuil de 800 ms reste ouvert.** Sur les 16 lectures confirmées, deux réponses commencent sous 800 ms, dont une seule générée par Qwen. La médiane de Qwen diminue de 65 ms, mais celle de la série complète augmente de 145,5 ms. Le P90 se dégrade de 180 ms. Le contrôle strict renvoie le code 2.

Au premier tour, « Paris » arrive en 670 ms. Au quatrième, Qwen attribue à tort *Les Misérables* à Émile Zola. Au septième, « bébé chat » est transcrit « Baby Cha » et entraîne une demande de précision. Le démarrage sonore et l’exactitude de la réponse exigent deux contrôles distincts. Sur les deux derniers tours, le texte reconnu ou produit diffère de la référence. La confusion entre « plat typique » et « platypique » persiste.

[Relevé V11](conversation.json) · [Bilan calculé](bilan.json)

| Série | Lectures confirmées | Médiane | P90 | Départs sous 800 ms |
| --- | ---: | ---: | ---: | ---: |
| Référence consolidée | 16 | 920,5 ms | 1 750 ms | 3 |
| Dont Qwen | 12 | 1 105,5 ms | 1 750 ms | 1 |
| V11 | 16 | 1 066 ms | 1 930 ms | 2 |
| Dont Qwen | 12 | 1 040,5 ms | 1 930 ms | 1 |
| Dont calcul local | 1 | 1 071 ms | 1 071 ms | 0 |
| Dont données linguistiques | 1 | 670 ms | 670 ms | 1 |
| Dont demande de précision | 2 | 1 234,5 ms | 1 300 ms | 0 |

Sur les réponses produites par Qwen, les médianes des trois intervalles sont de 393 ms jusqu’à la transcription, 418,5 ms entre la transcription et le premier fragment de réponse, puis 237 ms jusqu’au son rendu. Sur l’ensemble des lectures, le seuil est déjà atteint 4 fois lors de la transcription finale, 5 autres fois avant le premier fragment, et 5 autres fois avant le premier son.

## D’où viennent les délais ?

Le [banc Chromium](../../tests/browser_free.py) injecte la voix synthétique de Siwis en temps réel. Les seize tours comprennent douze demandes isolées puis quatre interventions dans un même appel. Deux voix KittenTTS Pico utilisent le même lecteur que le studio. Les empreintes WAV, l’ordre, les paramètres de calcul et la version de Chromium doivent correspondre à la [référence précédente](../consolidation/conversation.json).

La mesure part de la dernière notification du micro dont le niveau RMS atteint 0,008. Elle s’arrête à la première notification de sortie à 0,015 ou davantage, avec confirmation de fin de lecture requise. Elle inclut donc la pause de fin de parole. Le navigateur mesure le rendu logiciel. Le premier mot utile et le délai acoustique au haut-parleur restent à qualifier. Les mêmes formulations ont servi au développement. Seule une nouvelle campagne indépendante peut qualifier des conversations spontanées.

Le [comparateur V11](../../scripts/score_v11.py) calcule pour chaque tour les trois intervalles successifs entre la fin de parole, la transcription finale, la première proposition et le début du rendu. Il utilise uniquement l’horloge du navigateur. Les médianes de ces intervalles ne s’additionnent pas. Les échecs restent dans le nombre de tentatives. Une clarification ne satisfait jamais le critère de réponse en moins de 800 ms. Le rapport signale les tours pour lesquels le texte ou sa source ont changé afin de les écouter et de les relire.

## Réglages d’essai et retour au profil précédent

La médiane globale et le P90 sont en recul. Les changements restent donc **désactivés par défaut**. Le relevé a été obtenu avec les trois modifications actives, avant d’ajouter les interrupteurs. Le fichier brut est conservé tel quel. Les futurs relevés enregistreront aussi les trois options dans `optimizations`.

| Variable | Valeur par défaut | Essai V11 | Effet expérimental |
| --- | --- | --- | --- |
| `VOICE_WARM_PREFIXES` | `stock` | `1` | Préparer les trois instructions système au démarrage |
| `VOICE_QWEN_MMAP` | `1` | `0` | Charger le modèle en mémoire sans fichier mappé |
| `VOICE_V11_ENDPOINT` | `0` | `1` | Modifier les aperçus et anticiper la fin de certains tours |

Pour isoler l’effet d’un réglage, ne changer qu’une ligne puis redémarrer les processus moteur et modèles. Pour revenir au profil précédent, retirer les trois variables et redémarrer. Les futurs essais doivent alterner les profils sur une machine réservée en suivant la mémoire disponible et la charge CPU. La première priorité côté génération est le temps entre transcription et premier fragment. Il est passé de 356 à 418,5 ms de médiane sur les tours Qwen. Côté reconnaissance, les quatre transcriptions qui atteignent déjà la limite laissent trop peu de temps aux étapes suivantes.

## Modifications et limites

- Avec `VOICE_LOW_LATENCY=1` et `VOICE_V11_ENDPOINT=1`, le moteur français local laisse la priorité à l’analyse de fin de parole. Les deux premiers aperçus passent à 2,6 et 3,9 secondes et cèdent la place à un décodage de fin de tour en cours. Un tour d’au moins 55 trames vocales avec un brouillon autorisé ou une réponse locale prête peut se fermer à 380 ms de silence au lieu de 420 ms. Une consonne tardive annule cette avance. Les tours incertains, pauses d’hésitation, appels métier et dictées gardent leurs propres protections.
- Avec `MODEL_WARMUP=1`, `VOICE_WARM_PREFIXES=1` et le mode rapide, le processus Qwen conserve trois préfixes système français publics en mémoire dès le démarrage. Aucun mot provenant du micro ou d’un client ne fournit d’entrée à ce cache. Le processus retire la séquence précédente avant de restaurer un préfixe. Si la copie est incomplète il efface le cache et recalcule normalement. `VOICE_WARM_PREFIXES=0` désactive aussi la réutilisation de préfixes système entre requêtes. Le démarrage de Qwen utilise seulement la salutation fixe « Bonjour. ».
- Avec `VOICE_QWEN_MMAP=0`, le mode CPU rapide charge directement les poids du petit modèle Qwen en mémoire afin de réduire le risque de relire des pages du fichier pendant une réponse. Prévoir environ 610 Mio pour ces poids, en plus de Whisper, du synthétiseur, des contextes et du système. La mémoire n’est pas verrouillée. Pour rétablir le chargement par fichier mappé, choisir `VOICE_QWEN_MMAP=1`. Le profil GPU et le mode normal conservent leur politique initiale.
- Aucun préchargement de réponse, ni de voix générée à partir d’une demande. Le client ne reçoit toujours aucune réponse anticipée. Le texte définitif, le numéro du tour et la langue restent contrôlés avant la synthèse.

Deux essais intermédiaires ont motivé les corrections. Le premier a enregistré 1 714 ms de médiane et un P90 de 4 140 ms sur les seize tours pendant une forte pression mémoire. Le second a obtenu douze rendus confirmés sur seize. L’onglet Chromium s’est arrêté pendant l’appel de quatre tours, alors que d’autres essais se déroulaient sur le poste. La version retenue évite la réinitialisation de la totalité du tampon de 4 096 positions à chaque changement de préfixe et conserve le délai minimal précédent pour démarrer la transcription privée. Les conditions de charge variant, une comparaison de ces essais ne permet pas d’attribuer un gain précis à chaque modification.

## Reproduire

Reprendre les [prérequis et le corpus V8](../v8/qualification.md), avec le même Chromium, les modèles locaux et les fichiers Siwis d’origine. Les tests Python de V11 couvrent aussi le format des instructions des langues supplémentaires avec un serveur local de test, sans évaluer la qualité linguistique de Qwen dans ces langues.

```sh
python -W error -m unittest -v tests.test_v11_latency tests.test_refinement tests.test_dialogue tests.test_anticipation tests.test_fast_read tests.test_inference tests.test_local_answers tests.test_score_v8
export WHISPER_THREADS=6 VOICE_LLM_THREADS=6 MODEL_THREADS=3
export VOICE_LOW_LATENCY=1 VOICE_LOCAL_TOOLS=1 VOICE_QUICK_FACTS=0
export VOICE_WARM_PREFIXES=1 VOICE_QWEN_MMAP=0 VOICE_V11_ENDPOINT=1
DIALOGUE_REPORT=/tmp/v11.json python -m tests.browser_free "$STIMULI"
python -m scripts.score_v11 docs/consolidation/conversation.json /tmp/v11.json --require-800
```

La dernière commande renvoie le code 2 au moindre échec, délai d’au moins 800 ms ou besoin de clarification. Une réussite ne certifierait toujours pas la qualité du contenu.

## Contre-essais et réglages retenus

Les valeurs ci-dessous viennent de la même liste de 16 questions sous Chromium 158, avec les mêmes empreintes audio et nombres de fils. Chaque série inclut 12 tours générés par Qwen. La charge du poste a varié. Aucune différence entre deux passes ne suffit à démontrer un gain de performance reproductible. Les trois réglages expérimentaux sont désactivés dans la configuration livrée.

| Réglage | Médiane des 16 | P90 | Départs sous 800 ms | Médiane Qwen | Qwen sous 800 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Référence](../consolidation/conversation.json) | 920,5 ms | 1 750 ms | 3 | 1 105,5 ms | 1/12 |
| [Essai combiné](conversation.json) | 1 066 ms | 1 930 ms | 2 | 1 040,5 ms | 1/12 |
| [Fin de tour seule](fin-de-tour.json) | 1 070,5 ms | 2 300 ms | 2 | 1 235 ms | 1/12 |
| [Sans transcription provisoire](sans-partiels.json) | 997 ms | 1 980 ms | 3 | 1 176,5 ms | 2/12 |

[Bilan de la fin de tour seule](bilan-fin-de-tour.json) · [Bilan sans résultats provisoires](bilan-sans-partiels.json). En conservant les réglages CPU du protocole, repartir de `VOICE_WARM_PREFIXES=stock VOICE_QWEN_MMAP=1 VOICE_V11_ENDPOINT=0 VOICE_PARTIALS=1`. Pour le premier contre-essai, passer uniquement `VOICE_V11_ENDPOINT` à 1. Pour le second, revenir aux valeurs de départ et passer uniquement `VOICE_PARTIALS` à 0. Le modèle garde notamment une erreur sur l’auteur des Misérables. Le premier son peut correspondre à un contenu erroné.

### Lecture métier à vocabulaire contrôlé

Sur [deux paires de consultations](commande.json), la question synthétique « Où est ma commande ? » produit un statut de test attendu dans les quatre cas. La lecture courte donne 590 et 510 ms, contre 1 100 et 1 259 ms en parcours normal. Ce test utilise une intention connue, des données fictives et un cache préchauffé. Les quatre consultations restent en dehors des 16 questions de conversation. Elles ne démontrent aucune performance générale.

```sh
MISSION_TEST=1 STATUS_PAIRS=2 STATUS_REPORT=/tmp/commande.json python -m tests.browser_status
```
