# V20 · Quel réglage accélère la première réponse utile ?

**La cible de 95 % sous 800 ms échoue sur ce CPU.** Le témoin reste disponible sans aucune des quatre options expérimentales. Les résultats ne justifient pas de changer le profil par défaut.

[Mesures détaillées](bilan.json) · [Avis sur les textes](avis.json) · [Diagnostic Windows](windows.md) · [Essais mobiles](mobile/qualification.md)

| Essai | Rendus | Justes | Utiles en moins de 800 ms | Médiane | P95 | Qwen seul, utiles sous 800 ms |
|---|---:|---:|---:|---:|---:|---:|
| [Témoin](temoin.json) | 16/16 | 10/16 | 3/16 | 1140 ms | 3080 ms | 1/13 |
| [Whisper seul](ecoute.json) | 16/16 | 11/16 | 2/16 | 1330,5 ms | 3190 ms | 1/13 |
| [Fin de parole seule](pause.json) | 16/16 | 10/16 | 2/16 | 1200 ms | 3060 ms | 1/13 |
| [Dialogue V19 seul](dialogue.json) | 16/16 | 12/16 | 2/16 | 1650 ms | 3230 ms | 1/14 |
| [Les trois réglages V19](ensemble.json) | 16/16 | 12/16 | 1/16 | 1225 ms | 2802 ms | 0/13 |
| [Réponse directe V20](direct.json) | 16/16 | 10/16 | 1/16 | 1353,5 ms | 3070 ms | 0/13 |

La médiane et le P95 mesurent le délai entre la dernière activité d’entrée et le premier son rendu par Web Audio. Les valeurs sont calculées sur tous les rendus confirmés, même les réponses fausses. Sur 16 tours, le P95 correspond au cas le plus lent. La colonne Qwen exclut outils locaux et demandes de précision. Le seuil de 95 % demanderait 16 réussites sur 16 ici.

## Ce que les essais permettent de conclure

- La question sur l’auteur des *Misérables* obtient « Victor Hugo » en 1 560 ms avec la consigne directe. Le témoin reprend le titre et répond en 2 220 ms. Pour la demande de cadeau, « Cadeau pour sœur » n’apporte aucune idée. Les deux réponses sont consultables et audibles dans l’Atelier privé.
- Le réglage de transcription seul a compris « plat typique » et proposé des pâtes siciliennes. À plusieurs autres passages, « platypique » a entraîné une explication inventée. Sur la question du « bébé chat », un passage a produit « Bibichat », repris par le modèle dans sa réponse. Ces erreurs comptent intégralement dans le score.
- Le [premier essai du témoin](initial/temoin.json) a livré 15 rendus confirmés sur 16 et une longue réponse hors sujet sans confirmation de fin. Il reste dans le dépôt, à part des six séries complètes de la nouvelle campagne. Le nouveau témoin a réussi les 16 rendus. La charge du processeur partagé et la segmentation de l’entrée Chromium peuvent varier d’un passage à l’autre.
- Une réponse à moins de 800 ms doit être juste dès le premier segment parlé, avec une fin de lecture confirmée. Une erreur de sens, une demande de précision et une réponse incomplète ne passent pas. Les avis hérités de V19 sont liés au même WAV, à la transcription, à la réponse, à la première proposition et aux tours précédents par empreinte. Les autres réponses ouvertes ont été jugées sur texte par IA. Un seul ingrédient ou une boisson seule a été considéré insuffisant pour proposer un petit déjeuner. Les avis restent à vérifier à l’écoute par des humains.
- Les 16 questions sont connues et répétées. Les résultats portent sur une machine de laboratoire, avec des entrées vocales synthétiques françaises. Ils ne constituent pas une estimation du taux de réussite chez les clients. La campagne de 41 tours de la V19 utilisait un autre CPU et une répartition différente. Comparer les lignes de ce tableau entre elles.

## Moteur et matériel

Linux, AMD EPYC 9V74, neuf processeurs logiques partagés, Chromium 149, Python 3.12. Whisper base avec relecture éventuelle par small quantifié, Qwen3 1,7B Q4_K_M et Kitten Pico (Amélie et Théo). Six fils pour la transcription, six pour le dialogue, trois pour la synthèse. Le mode auto-llm a détecté l’absence de CUDA et s’est replié sur CPU. Les six passages utilisent les mêmes fichiers WAV Siwis et le même ordre de questions. Le moteur redémarre avec préchauffage au début de chaque série. Ordre des profils testé — témoin, réponse directe, écoute, fin de parole, dialogue puis les trois options V19 ensemble.

Le [profil direct](../../engine/dialogue.py) est facultatif. En mode local à faible latence avec Qwen3 1,7B, `VOICE_V20_DIRECT=1` donne une consigne commune et concise aux questions simples en français de style neutre. Le modèle choisit le jeton le plus probable. Seul l’en-tête public fixe est réutilisable entre les comptes. Le [contrôle](../../engine/qwen.py) vérifie que les jetons concordent avant de conserver ce préfixe. L’historique, les personnalités, la dictée, les requêtes relayées au PC et les autres langues gardent leur fonctionnement. Le filtre linguistique ne donne aucun droit d’exécuter une action. Pour revenir au fonctionnement antérieur, retirer la variable puis redémarrer les services. Le modèle par défaut reste celui du projet.

## Écouter les réponses en privé

Dans l’Atelier autonome, ouvrir **Écouter les échanges**, choisir un tour, puis lancer l’une ou l’autre réponse. Le sélecteur indique la phrase du banc. Chaque carte indique ce que le système a transcrit, le texte réellement produit et le délai mesuré. Les voix sont régénérées localement à partir des réponses du témoin et du profil direct. La comparaison emploie la même voix pour une même question. Les écoutes ne reproduisent pas les pauses réseau ou la chronologie de l’appel. Un tour incomplet ou en échec ne reçoit aucun extrait.

Pour produire ce fichier depuis les sources Linux, installer les [modèles de l’Atelier](../v16/atelier.md) dans l’environnement Python du projet puis exécuter depuis la racine du dépôt.

```bash
umask 077
d="$(mktemp -d)"
python -m scripts.atelier_samples "$d/extraits"
VOICE_KITTEN_FR=pico VOICE_LOW_LATENCY=1 VOICE_V17_PICO=1 \
  python -m scripts.atelier "$d/extraits" "$d/Atelier-Ollobu-V20.html" --replays
```

Le fichier HTML, les poids et les WAV restent privés. Le mode autonome ne fait aucun appel au modèle. Pour parler au moteur, ouvrir le [studio installé](../v16/atelier.md). Le [lanceur Windows](windows.md) mesure séparément la génération de texte dans Ollama.

## Reproduire et contrôler

Pour recalculer la campagne publiée sans modèle, exécuter ces commandes. Le contrôle strict sort avec le code 2 quand la cible échoue. Une entrée invalide donne 1. Le code 0 exige qu’au moins un candidat atteigne 95 % sur tous les tours et sur les seuls tours Qwen, sans échec, en conservant toutes les questions traitées par le modèle chez le témoin.

```bash
python -m scripts.score_v20 > /tmp/ollobu-v20.json
diff -u docs/v20/bilan.json /tmp/ollobu-v20.json
python -m scripts.score_v20 --require-95
```

Pour une nouvelle campagne, installer au préalable les dépendances des modèles, le profil Qwen3 1,7B, Kitten Pico, Whisper, Kokoro et Chromium via Playwright. Le [lanceur](../../scripts/bench_v20.py) exécute les mêmes réglages sur un seul poste de test. Utiliser un dossier neuf hors Git. Le mode `--device cuda-llm` exige CUDA sur ce même poste Linux. Ce mode est indépendant du relais Ollama sur Windows.

```bash
d="$(mktemp -d)"
python -m scripts.bench_v20 "$d/essai" --device auto-llm
# Vérifier les verdicts et renseigner les entrées pending dans le fichier avis.json
python -m scripts.score_v20 "$d/essai/mesures" --require-95
```

Ne pas corriger les transcriptions dans les journaux. Affecter à chaque avis en attente `correct` si la réponse est juste et informative d’emblée, `late` si l’information utile arrive ensuite et `wrong` si elle est erronée ou insuffisante. Les sorties partielles restent des échecs. Un nouveau relevé doit conserver les mêmes questions et les mêmes entrées entre profils.
