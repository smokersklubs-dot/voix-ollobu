# V21 · Conversation, intonation et qualification

Banc du 29 décembre 2026. **Profil expérimental désactivé par défaut.** Le critère de sortie porte sur le premier son d’une réponse utile et sur la justesse de la première proposition. La validation acoustique du matériel reste ouverte.

## Résultat de la dernière passe

| Profil | Lectures confirmées | Justes | Utiles sous 800 ms | Médiane | P95 |
|---|---:|---:|---:|---:|---:|
| Témoin · ensemble | 24/25 | 17/25 | 4/25 | 1 105 ms | 2 580 ms |
| V21 · ensemble | 25/25 | 21/25 | 4/25 | 1 061 ms | 2 062 ms |
| Témoin · Qwen seul | 18/19 | 13/19 | 1/19 | 1 212 ms | 3 061 ms |
| V21 · Qwen seul | 19/19 | 17/19 | 1/19 | 1 290 ms | 3 191 ms |

[Mesures et avis](mesures/) · [Bilan calculé](mesures/bilan.json) · [Dix questions métier](terrain-final.json) · [Profils mobiles](mobile-reprises.json) · [Intonation et contexte](emotions.md)

**4 réponses utiles sur 25 passent sous 800 ms, soit 16 %.** Il en faut au moins 24 sur 25, dont 19 sur 19 pour le modèle seul. Il faut aussi confirmer l’intégralité des lectures des deux profils. Le dernier tour du témoin n’a pas fini sa lecture dans le délai. Il reste dans le dénominateur, sans entrer dans les centiles. Les 19 parcours Qwen sont conservés. Sur les 17 paires utiles des deux côtés, la V21 a été plus rapide 10 fois et plus lente 7 fois. L’écart médian est de −60 ms.

### Où les 21 dépassements apparaissent

| Premier événement arrivé à 800 ms ou après | Tours V21 | Délai moyen de l’étape sur les 25 tours |
|---|---:|---:|
| Transcription finale, silence de fin de parole inclus | 5 | 589,6 ms |
| Première proposition, après réception du texte | 7 | 506,5 ms |
| Premier son rendu, après réception de la proposition | 9 | 268,7 ms |

Chaque tour est compté une seule fois, à la première étape où son budget de 800 ms est épuisé. Les durées sont des écarts entre événements du navigateur. Les calculs peuvent se chevaucher côté serveur. Les trois moyennes portent sur l’ensemble de la série. Même avec une génération de texte et un rendu audio instantanés après la transcription, les cinq premiers dépassements empêcheraient de tenir 95 % sur cette passe.

Les quatre réponses rapides viennent d’une traduction, d’une addition et de deux demandes de langue officielle. Le modèle a bien répondu sur Victor Hugo et sur la photosynthèse. La consigne « Cite une couleur chaude » a été transcrite comme une affirmation et a reçu une réponse incohérente. La reconnaissance de « plat typique » en un seul mot reste comptée comme erreur, malgré une suggestion italienne pertinente. Les questions sur le bébé du chat et le code-barres ont entraîné des demandes de précision. Des réponses jugées justes restent maladroites à l’oral.

### Corrections de dialogue

Une correction de pays, une relance par pronom ou une nouvelle traduction se fondent sur le dernier échange entendu. Une demande de précision interrompt la reprise du sujet. Le moteur peut préparer une réponse pendant une pause, puis annuler cette préparation si la voix reprend. Pour une relance très brève, seule une référence publique à un pays compatible avec la question précédente peut réutiliser la transcription courte. Les autres passent par la lecture ordinaire. Une relance garde la marge de silence prévue pour ne pas couper la personne qui parle.

Le nettoyage des marques d’emphase s’applique à la prose du modèle local en français neutre. Il préserve notamment la dictée, les traductions, le code et les demandes de calcul reconnues. Les signaux explicites d’inquiétude ou de découragement peuvent infléchir une voix expressive. Les préférences et la voix neutre choisies ne changent pas après l’appel.

### Comment interpréter le résultat

- Entrées françaises synthétisées une fois avec Kokoro Siwis. Mêmes WAV par paire, contrôlés par empreinte. Appels par WebSocket avec le SDK et Chromium 149, Whisper base et seconde lecture small quantifiée si nécessaire, Qwen3 1,7B Q4_K_M et Kitten Pico. Amélie et Théo alternent selon l’appel. Poste Linux partagé AMD EPYC 9V74, neuf processeurs logiques visibles, six fils par modèle de transcription ou de dialogue, trois pour la synthèse. Le mode auto a signalé `cuda_unavailable`, zéro couche chargée sur le GPU.
- Horloge unique du SDK, du dernier niveau d’entrée ≥ 0,008 au premier niveau de sortie ≥ 0,015. Il faut une fin de lecture confirmée. Ces instants sont ceux du graphe Web Audio. Un haut-parleur, la latence Bluetooth et l’instant du premier mot informatif ne sont pas mesurés. Les médianes et P95 incluent les rendus erronés.
- Seuil strictement inférieur à 800 ms. Le dénominateur inclut les erreurs, clarifications, délais dépassés et lectures incomplètes. Le modèle seul doit aussi atteindre 95 %. Le contrôle refuse de qualifier une série qui perd des parcours Qwen au profit d’un outil. Aucun cache de réponse aux questions du banc. Les outils de calcul et de langues publiques CLDR sont identiques dans les deux profils.
- Le jugement utilise la grille [V18](../../scripts/score_v18.py). Les cas fermés sont comparés aux réponses attendues. Un avis antérieur exige la même empreinte du son, du contexte et des sorties. Les autres avis portent sur les textes relus par l’assistant, sans jury humain. Une réponse juste dont le début est trop vague reçoit `late`. Une demande de précision ne rapporte aucun point. L’intonation s’évalue à part.
- Les 25 occasions regroupent 16 tours de référence et neuf complémentaires, dont des relances. Elles ne constituent pas une estimation de la performance chez les clients. La charge du CPU et le découpage des trames varient. Un écart observé une seule fois ne prouve pas une accélération durable.

## Essais conservés

Les trois premiers candidats partagent le même témoin. Les deux derniers sont appariés à un second témoin de 25 tours, exécuté sur la version de départ avec le correctif d’import du banc. Ces deux campagnes ont repris les mêmes WAV. Les mesures d’une ligne à l’autre ne sont pas indépendantes. Les fichiers d’origine sont conservés pour permettre le recalcul.

| Passage | Justes | Utiles sous 800 ms | Médiane | P95 |
|---|---:|---:|---:|---:|
| [Première consigne](initial/bilan.json) | 18/25 | 5/25 | 1 260 ms | 2 111 ms |
| [Consigne simplifiée](intermediaire/bilan.json) | 19/25 | 4/25 | 1 163 ms | 2 461 ms |
| [Préchauffage](prechauffage/bilan.json) | 20/25 | 4/25 | 1 170 ms | 2 510 ms |
| [Reprises et première proposition](reprises/bilan.json) | 19/25 | 3/25 | 1 140 ms | 2 149 ms |
| [Relances courtes et dialogue](mesures/bilan.json) | 21/25 | 4/25 | 1 061 ms | 2 062 ms |

La première consigne ajoutait parfois une justification à une demande de slogan et une répétition à une définition. L’itération suivante demande une phrase courte. Les questions d’attribution gardent leur instruction spécialisée. Le troisième passage précharge la consigne publique au démarrage. Il inclut aussi les garde-fous du banc métier ci-dessous. La transcription de certaines phrases varie d’un passage à l’autre.

## Essais métier et relances

Le [troisième essai](terrain-reprises.json) et le [quatrième essai](terrain-dialogue.json) confirment chacun dix lectures. Avec le quatrième réglage, la demande sur la commande explique en 979 ms que le suivi est inaccessible. La relance sur la Grèce donne Athènes, puis le grec en 700 ms. Le modèle suggère à tort un casque pour protéger une bouteille et répète un mot dans la recette. Ces essais sont distincts du score chronométré. Aucun suivi de commande n’a été interrogé.

Cette consigne courte a été retirée pour les conseils pratiques. Le [cinquième essai](terrain-final.json) a confirmé les dix lectures après ce retrait. La réponse propose un emballage adapté, mais manque encore de précisions. La relance sur la langue retrouve le grec en 750 ms. La recette reste maladroite. Ce retrait ne concerne aucune des 25 questions du comparatif.

### Historique des deux premières passes

Les [dix questions supplémentaires](../../scripts/field_v21.py) ont été fixées après le premier comparatif. Le second passage reprend les dix mêmes WAV. Les deux fichiers [avant](terrain-initial.json) et [après](terrain.json) précèdent le dernier changement de préchauffage. Les 20 essais sont séparés du score ci-dessus.

- Sans outil de suivi, une question sur l’expédition de la commande donnait une demande vague en 2 078 ms. Le second passage signale explicitement que le suivi est inaccessible en 967 ms. Le classement reste `clarification`, sans crédit de réponse utile ni écriture en mémoire. Un hôte Ollobu connecté garde la priorité pour consulter les données.
- Lors d’une relance sur la Grèce, une faute d’homophone dans la question précédente faisait perdre le pays. La seconde passe retrouve le grec via CLDR en 670 ms. La projection utilise uniquement des questions suivies d’une réponse jouée, des entités reconnues et un ensemble limité de formulations. L’historique, le texte présenté au client et la dictée restent intacts.
- La réponse « Athénée » est fausse. La suggestion de recette est mal formulée et le conseil d’emballage manque de précision. La réponse métier requiert encore une validation factuelle par des sources adaptées. Une simple détection de quelques questions de suivi ne protège pas de toutes les inventions.

## Activer et désactiver

Sur un studio Linux local déjà configuré avec les [modèles requis](../v16/atelier.md), activer chaque option séparément dans le studio et le service de modèles. Pour retrouver le témoin, remettre les deux options V21 à zéro et redémarrer les services. Le style neutre est utilisé pour le chronométrage. La comparaison d’émotions utilise les styles choisis, sans souffle.

```dotenv
VOICE_QWEN_PROFILE=qwen3:1.7b
VOICE_LOW_LATENCY=1
VOICE_V17_DRAFT=1
VOICE_V17_PICO=1
VOICE_KITTEN_FR=pico
VOICE_V21_CALL=1
VOICE_V21_EMOTION=1
VOICE_BREATH=0
```

Le réglage de conversation réemploie le détecteur de fin de tour des questions nettes, la reconnaissance privée et l’annulation du brouillon existants. Un score moyen intermédiaire ne suffit que pour une demande française courte reconnue, sans chiffre et sans jeton faible. La seconde passe conserve davantage de contexte acoustique pour les tours courts. La consigne de dialogue V21 vise le décodeur local 1,7B en style neutre. Seules des instructions publiques constantes peuvent être réutilisées entre appels. Aucun droit applicatif supplémentaire, aucun apprentissage sur les clients et aucun changement des voix par défaut.

## Vérifier et écouter

```bash
python -m scripts.score_v21
python -m scripts.score_v21 --budget
python -m scripts.score_v21 --require-95
```

Un code 2 signale que le seuil n’est pas atteint. Un code 1 signale un dossier invalide. Les tests automatisés contrôlent le calcul, sans exiger qu’un échec de performance soit transformé en succès.

```bash
umask 077
d="$(mktemp -d)"
python -m scripts.bench_v21 "$d/essai" --device auto-llm
# Compléter les avis pending du formulaire mesures/avis.json après lecture.
python -m scripts.score_v21 "$d/essai/mesures" --require-95
python -m scripts.field_v21 "$d/metier"
python -m scripts.call_emotions_v21 "$d/intonation"
python -m scripts.atelier_samples "$d/extraits"
VOICE_KITTEN_FR=pico VOICE_LOW_LATENCY=1 VOICE_V17_PICO=1 \
  python -m scripts.atelier "$d/extraits" "$d/Atelier-Ollobu-V21.html" --replays-v21 --emotions
```

La commande de fabrication utilise les résultats publiés du dépôt. Le fichier privé contient les écoutes des deux profils sur les 25 tours et quatorze comparaisons de voix. Une réponse sans fin de lecture confirmée ne reçoit pas de piste d’écoute. Les réponses sont resynthétisées à partir du texte produit. Leurs délais affichés proviennent du banc. Les préférences sont temporaires et locales. [Détails sur les émotions](emotions.md).

## Matériel restant

La [nouvelle simulation](mobile-reprises.json) donne 995 ms sur le profil iPhone 13 et 1 478 ms sur le profil Galaxy S24. Deux appels confirmés, une dictée par profil, trois visèmes distincts et révocation des deux sessions. Le navigateur a utilisé les modèles locaux sur CPU. Les microphones simulés et les rapports exclus de la qualification physique sont indiqués dans le fichier.

### Simulation antérieure

Chromium a vérifié deux profils mobiles en HTTPS local avec des entrées synthétiques et les modèles réels. Premier signal à 1 290 ms sur le profil iPhone 13 et à 941 ms sur le profil Galaxy S24. Une dictée par profil, révocation du cookie, trois visèmes distincts et retour au repos. Les repères phonétiques sont prédits. Les deux rapports ont `hardwareVerified=false`. Ces essais ont précédé le dernier préchauffage.

Pour tester le processeur graphique local du banc Linux, employer `--device cuda-llm` sur une machine équipée, avec la variante CUDA de llama.cpp. Pour un PC Windows associé au VPS, le [diagnostic RTX](../v20/windows.md) contrôle séparément le dialogue Ollama. Il faut ensuite chronométrer de vrais appels avec le PC allumé et éteint. Restent les [téléphones physiques](../v13/mobile.md), Bluetooth, l’écho, les interruptions en double parole, le réseau mobile et les écoutes humaines. Aucune conclusion de disponibilité commerciale ne découle de ce banc.

## Comparaison des modèles sur Windows

Les [27 sorties de texte](windows-qwen.json) proviennent du [banc Windows sur GitHub](https://github.com/smokersklubs-dot/voix-ollobu/actions/runs/52503758855/job/162431986240). Chaque modèle Q4_K_M a reçu les mêmes neuf demandes en français, anglais et chinois sur quatre fils CPU. Le premier fragment non vide ne donne aucune mesure du délai vocal.

| Qwen3 | Format exact | Réponses reconnues, équivalents inclus | Premier fragment médian | Fin médiane |
|---|---:|---:|---:|---:|
| 0,6B | 1/9 | 5/9 | 286 ms | 402 ms |
| 1,7B | 6/9 | 6/9 | 800 ms | 1 114 ms |
| 4B Instruct | 8/9 | 8/9 | 1 793 ms | 1 977 ms |

Cette épreuve mesure aussi le respect du format. La V21 garde le profil local 1,7B pour les comparaisons vocales. Le 0,6B Q4 testé ici diffère de la version Q8 du studio de base.

### Relancer explicitement le banc CPU dans la CI

Sur cette branche de qualification, le job `qwen-cpu` est déclenché par un commit contenant le marqueur `[banc-qwen]`. Il compare les trois modèles sur neuf demandes chacun avec les poids réels. Un job ignoré n'est pas une validation. Cette campagne textuelle est indépendante du banc vocal : ne pas utiliser ses temps de premier fragment pour remplacer les 25 tours audio, ni la qualification physique RTX, iPhone, Samsung ou Bluetooth.

## Dialogues expressifs et charge CPU

Avec le même corpus de quatre questions et les deux options V21 activées, la [première passe sous charge](appels-emotions-charge.json) a confirmé une seule lecture. Le banc lançait simultanément d’autres modèles, des synthèses et des tests. Le démarrage d’un autre studio a dépassé son délai de préchauffage. Ces conditions ne permettent pas d’estimer une capacité en appels simultanés.

La [relance sans autres inférences en parallèle](appels-emotions.json) a confirmé les quatre lectures. Les quatre styles attendus sont présents sur toutes les propositions de chaque réponse. « On continue ? » est mal transcrit en « En continue. » et reçoit une réponse générique. L’intonation correcte ne suffit pas pour valider la pertinence. Le délai jusqu’au premier son varie ici de 1 393 à 5 035 ms. Ces quatre appels expressifs sont distincts des 25 tours neutres.

### Déconnexion et retour de l’agent PC

Le [scénario de bascule](agent-bascule.json) simule le générateur du poste. La coupure et le délai dépassé déclenchent un vrai calcul Qwen3 1,7B local. Le serveur annule le travail lent et l’agent répond au tour suivant.

Un autre essai utilise Whisper et Kokoro sur un agent et un serveur Linux locaux, avec Qwen3 0,6B sur le serveur. Dans les deux séries, les quatre lectures sont complètes. [Sous charge](agent-audio-charge.json), le serveur termine la synthèse avant l’agent au deuxième tour. Lors du [second passage](agent-audio.json), le client autorise l’audio et l’agent fournit transcription et synthèse. Après déconnexion le serveur reprend les deux. Au retour, l’agent fournit la synthèse, la transcription est marquée indisponible et le serveur prend le relais. Ce dernier parcours reste partiellement déporté. Aucun résultat ne valide une RTX ni une liaison distante.
