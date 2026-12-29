# V21 · Conversation, intonation et qualification

Banc du 29 décembre 2026. **Profil expérimental désactivé par défaut.** Le critère de sortie porte sur le premier son d’une réponse utile et sur la justesse de la première proposition. La validation acoustique du matériel reste ouverte.

## Résultat de la dernière passe

| Profil | Justes | Utiles sous 800 ms | Médiane | P95 |
|---|---:|---:|---:|---:|
| Témoin · toutes les questions | 17/25 | 5/25 | 1 131 ms | 2 668 ms |
| V21 · toutes les questions | 20/25 | 4/25 | 1 170 ms | 2 510 ms |
| Témoin · Qwen seul | 13/19 | 2/19 | 1 380 ms | 3 440 ms |
| V21 · Qwen seul | 16/19 | 1/19 | 1 479 ms | 2 510 ms |

[Mesures et avis](mesures/) · [Bilan calculé](mesures/bilan.json) · [Dix questions complémentaires](terrain.json) · [Essais mobiles](mobile.json) · [Mesures d’intonation](emotions.json)

**16 % des réponses sont utiles sous 800 ms.** Il faudrait au moins 24 succès sur 25 et un taux de 95 % sur les seuls tours Qwen. La dernière version obtient 20 réponses justes, 3 erreurs et 2 demandes de précision. Le témoin en obtient 17 de justes. Les 17 paires utiles des deux côtés se répartissent en 10 tours plus rapides et 7 plus lents pour la V21. Écart médian sur ces paires, -23 ms (V21 moins témoin).

Pour la V21, les durées moyennes des étapes sont de 598,7 ms entre la fin de parole et la transcription, 669,1 ms de plus pour la première proposition et 286,1 ms jusqu’au signal rendu. La réduction du délai sur le premier tour de référence de 1 163 à 780 ms après préchauffage ne se généralise pas aux autres réponses.

### Comment interpréter le résultat

- Entrées françaises synthétisées une fois avec Kokoro Siwis. Mêmes WAV par paire, contrôlés par empreinte. Appels par WebSocket avec le SDK et Chromium 149, Whisper base et seconde lecture small quantifiée si nécessaire, Qwen3 1,7B Q4_K_M et Kitten Pico. Amélie et Théo alternent selon l’appel. Poste Linux partagé AMD EPYC 9V74, neuf processeurs logiques visibles, six fils par modèle de transcription ou de dialogue, trois pour la synthèse. Le mode auto a signalé `cuda_unavailable`, zéro couche chargée sur le GPU.
- Horloge unique du SDK, du dernier niveau d’entrée ≥ 0,008 au premier niveau de sortie ≥ 0,015. Il faut une fin de lecture confirmée. Ces instants sont ceux du graphe Web Audio. Un haut-parleur, la latence Bluetooth et l’instant du premier mot informatif ne sont pas mesurés. Les médianes et P95 incluent les rendus erronés.
- Seuil strictement inférieur à 800 ms. Le dénominateur inclut les erreurs, clarifications, délais dépassés et lectures incomplètes. Le modèle seul doit aussi atteindre 95 %. Le contrôle refuse de qualifier une série qui perd des parcours Qwen au profit d’un outil. Aucun cache de réponse aux questions du banc. Les outils de calcul et de langues publiques CLDR sont identiques dans les deux profils.
- Le jugement utilise la grille [V18](../../scripts/score_v18.py). Les cas fermés sont comparés aux réponses attendues. Un avis antérieur exige la même empreinte du son, du contexte et des sorties. Les autres avis portent sur les textes relus par l’assistant, sans jury humain. Une réponse juste dont le début est trop vague reçoit `late`. Une demande de précision ne rapporte aucun point. L’intonation s’évalue à part.
- Les 25 occasions regroupent 16 tours de référence et neuf complémentaires, dont des relances. Elles ne constituent pas une estimation de la performance chez les clients. La charge du CPU et le découpage des trames varient. Un écart observé une seule fois ne prouve pas une accélération durable.

## Essais conservés

Un seul témoin de 25 tours sert aux trois passages du candidat. Les dossiers reprennent ses mêmes fichiers pour rendre chaque bilan vérifiable séparément. Ordre des passages sur le banc, témoin puis témoin complémentaire, ensuite complément puis référence pour chaque candidat. Les tests de réglage sont distincts des nouvelles questions métier. Les consignes expérimentales précédentes ne sont plus actives.

| Passage | Justes | Utiles sous 800 ms | Médiane | P95 |
|---|---:|---:|---:|---:|
| [Première consigne](initial/bilan.json) | 18/25 | 5/25 | 1 260 ms | 2 111 ms |
| [Consigne simplifiée](intermediaire/bilan.json) | 19/25 | 4/25 | 1 163 ms | 2 461 ms |
| [Dernier passage](mesures/bilan.json) | 20/25 | 4/25 | 1 170 ms | 2 510 ms |

La première consigne ajoutait parfois une justification à une demande de slogan et une répétition à une définition. L’itération suivante demande une phrase courte. Les questions d’attribution gardent leur instruction spécialisée. Le dernier passage précharge la consigne publique au démarrage. Il inclut aussi les garde-fous du banc métier ci-dessous. La transcription de certaines phrases varie d’un passage à l’autre.

## Essais métier et relances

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
python -m scripts.atelier_samples "$d/extraits"
VOICE_KITTEN_FR=pico VOICE_LOW_LATENCY=1 VOICE_V17_PICO=1 \
  python -m scripts.atelier "$d/extraits" "$d/Atelier-Ollobu-V21.html" --replays-v21 --emotions
```

La commande de fabrication utilise les résultats publiés du dépôt. Le fichier privé contient les écoutes des deux profils sur les 25 tours et six paires de voix. Les réponses sont resynthétisées à partir du texte produit. Leurs délais affichés proviennent du banc. Les préférences sont temporaires et locales. [Détails sur les émotions](emotions.md).

## Matériel restant

Chromium a vérifié deux profils mobiles en HTTPS local avec des entrées synthétiques et les modèles réels. Premier signal à 1 290 ms sur le profil iPhone 13 et à 941 ms sur le profil Galaxy S24. Une dictée par profil, révocation du cookie, trois visèmes distincts et retour au repos. Les repères phonétiques sont prédits. Les deux rapports ont `hardwareVerified=false`. Ces essais ont précédé le dernier préchauffage.

Pour tester le processeur graphique local du banc Linux, employer `--device cuda-llm` sur une machine équipée, avec la variante CUDA de llama.cpp. Pour un PC Windows associé au VPS, le [diagnostic RTX](../v20/windows.md) contrôle séparément le dialogue Ollama. Il faut ensuite chronométrer de vrais appels avec le PC allumé et éteint. Restent les [téléphones physiques](../v13/mobile.md), Bluetooth, l’écho, les interruptions en double parole, le réseau mobile et les écoutes humaines. Aucune conclusion de disponibilité commerciale ne découle de ce banc.

## Vérifications d’ingénierie

Sur Linux avec les modèles locaux activés, 519 tests Python ont réussi, y compris les vérifications du registre et du calcul des scores. Les 151 tests JavaScript du SDK ont réussi sans omission. Le processus Python a émis en sortie deux avertissements de fermeture de fichiers `/dev/null` ouverts par la dépendance llama-cpp-python. Le code de sortie des tests était 0. Le contrôle `--require-95` a bien renvoyé 2 et le même JSON que le bilan publié.

La dernière paire de séries améliore notamment la suggestion de cadeau, le petit déjeuner et la définition de « fragile ». Les trois erreurs concernent la photosynthèse, la couleur chaude et le plat typique. La confusion « platypique » déclenche un récit inventé. Les questions sur le bébé du chat et le code-barres aboutissent à des demandes de précision. Aucun de ces cinq tours ne compte comme succès.

À l’écoute des six paires de synthèse par l’assistant, les timbres sont distincts et les phrases intelligibles. Le calme se perçoit surtout par le ralentissement. L’enthousiasme reste discret et la diction est parfois saccadée. Il s’agit d’une appréciation qualitative de ces extraits, sans notation humaine ni mesure acoustique sur appareil.
