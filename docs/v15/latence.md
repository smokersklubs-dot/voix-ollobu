# Dialogue libre sur CPU de secours

## Mesures

**Seuil de 800 ms non atteint.** Les [résultats détaillés](bilan-cpu.json) donnent 1 025 ms de médiane au réglage habituel, contre 1 260 ms en mode compact. Le [comparateur](../../scripts/score_v11.py) vérifie que les entrées, les voix et la configuration du banc correspondent. Son option `--require-800` renvoie le code 2 dès qu’un tour dépasse le budget ou demande une précision. Une réponse rapide ne prouve pas sa justesse.

| Passe | Rendus | Médiane | P90 | Sous 800 ms |
| --- | ---: | ---: | ---: | ---: |
| [Témoin](cpu-temoin.json) | 16/16 | 1 025 ms | 1 840 ms | 4/16 |
| Dont Qwen | 12/12 | 1 165 ms | 1 840 ms | 2/12 |
| [Compact](cpu-compact.json) | 16/16 | 1 260 ms | 2 008 ms | 5/16 |
| Dont Qwen | 13/13 | 1 380 ms | 2 008 ms | 3/13 |

Le profil compact a été essayé avant le témoin. Les tours 7, 15 et 16 diffèrent par le texte ou la source de réponse. Le profil compact ajoute un départ rapide et sa médiane augmente de 235 ms. **Conserver le profil habituel.** Sur celui-ci, huit dépassements sur douze ont lieu pendant la génération de texte et quatre pendant le rendu. Le calcul déporté du texte cible donc le principal poste à mesurer, avec son temps de transport réel.

Dans les deux passes, les deux autres réponses rapides proviennent d’un calcul et de données linguistiques locales. Parmi les onze dépassements en mode compact, trois surviennent avant la transcription finale, six entre celle-ci et la première phrase, deux pendant la préparation de la sortie audio. Pour Qwen, les médianes de ces trois intervalles sont respectivement de 433, 509 et 264 ms. Elles ne s’additionnent pas pour calculer la médiane totale.

Le modèle attribue encore *Les Misérables* à Émile Zola. La reconnaissance déforme « bébé chat » et « plat typique ». Le dernier tour en mode compact prend 2 397 ms. L’essai couvre des questions ouvertes et un suivi court, sans assurer la fiabilité en conversation libre.

### Variabilité

Le [premier témoin](cpu-initial.json), avant libération d’environ 181 Mio de stockage temporaire en mémoire, affichait une médiane de 3 540,5 ms et un P90 de 10 769 ms. Un [premier essai sans mappage mémoire](cpu-echec-initial.json) avec lots de 64 et contexte fixe de 4 096 a échoué sur les 16 tours, sans cause établie. Ces deux séries précèdent la comparaison retenue. Un [relevé antérieur](../consolidation/qualification.md) avait obtenu 920,5 ms de médiane et un P90 de 1 750 ms. Une seule paire de passes sur une machine partagée ne permet pas de déduire un gain reproductible sur le VPS.

## Conditions

Le test rejoue 12 questions indépendantes et un appel de quatre tours, intégralement en français. Siwis produit les signaux synthétiques. Le navigateur alimente le SDK et les vrais services locaux via WebSocket. Whisper, Qwen3 0.6B Q8 et Kitten Pico (Amélie et Théo) tournent sur le même hôte Linux que Chromium 158, avec 6 threads pour Whisper, 6 pour Qwen et 3 pour la voix. Modèles préchauffés, raccourcis factuels désactivés, outils locaux autorisés.

Le [scénario](../../tests/browser_status.py) mesure le temps entre la dernière activité d’entrée et le premier niveau significatif de sortie dans Web Audio. Il inclut le silence de fin de tour et exige une confirmation de lecture. Ces délais excluent le WAN et la sortie acoustique. Il s’agit du mode CPU local uniquement. Aucune RTX 4060, aucun VPS distant ni téléphone physique n’a participé à cette série.

## Réglage facultatif

Avec `VOICE_LOW_LATENCY=1` et un LLM sur CPU, `VOICE_QWEN_COMPACT=1` limite les lots de calcul à 64 jetons au lieu de 256/128 et démarre avec un contexte de 1 024 jetons. Qwen découpe les longs textes en plusieurs lots. Dès que la longueur en octets UTF-8 du prompt complet dépasse 896, le processus recharge le modèle avec le contexte habituel de 4 096 et y reste jusqu’au redémarrage. Cette borne conservatrice inclut une réserve pour les 96 jetons de réponse et les marqueurs. Un historique long ou multilingue peut entraîner cette pause de rechargement. La limite historique de 4 096 reste applicable.

Le changement réduit les dimensions des tampons de calcul. Sa consommation réelle de mémoire dépend du système et du mappage du fichier. Aucun seuil de détection vocale, règle de confidentialité, texte d’amorce ou plafond de réponse n’a été modifié. Le réglage reste désactivé par défaut. Pour revenir à la configuration habituelle, retirer la variable et redémarrer le service des modèles. Les [tests automatisés](../../tests/test_v15_latency.py) vérifient le ciblage CPU et la promotion du contexte sans suppression de messages avec un modèle instrumenté. La suite lancée avec `VOICE_V15_MODELS=1` a également sollicité le vrai modèle via HTTP. Elle a confirmé trois réponses diffusées jusqu’au marqueur de fin, avec des contextes de 1 024, 4 096 et 4 096. Les 18 tests V11 et V15 ciblés ont réussi. L’option Python `-W error` révèle à l’arrêt deux avertissements relatifs aux fichiers globaux `/dev/null` de `llama_cpp._utils`.

## Reproduction du banc

Utiliser l’environnement du projet, les modèles locaux préparés et le répertoire des stimuli V7. À défaut, générer les WAV une seule fois dans un nouveau dossier avec `python -m tests.browser_free ../essais/v7/stimuli --generate`. Pour comparer au relevé fourni, les empreintes des fichiers doivent correspondre. Adapter le chemin de Chromium.

```bash
export CHROMIUM_PATH=/tmp/chromium OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONPATH="$PWD"
VOICE_V15_MODELS=1 python -m unittest -q tests.test_v11_latency tests.test_v15_latency
mkdir -p ../essais/v15
for compact in 1 0
do
  VOICE_QWEN_COMPACT="$compact" VOICE_QWEN_MMAP=1 \
    DIALOGUE_REPORT="../essais/v15/run-$compact.json" \
    python -m tests.browser_free ../essais/v7/stimuli
done
python -m scripts.score_v11 ../essais/v15/run-0.json ../essais/v15/run-1.json --require-800
```

## Continuité pendant la perte du PC

Le [rapport de routage](pc.json) concerne un seul appel de quatre tours, sans reconnexion automatique du client vocal. Le [banc Chromium](../../tests/browser_pc.py) associe l’agent via HTTP et utilise son vrai canal WebSocket. Un double de test remplace le calcul GPU et renvoie deux marqueurs connus. Ces marqueurs sont exclus des mesures de vitesse. La reconnaissance et la synthèse locales fonctionnent sur les quatre tours. Les deux replis font appel au vrai Qwen sur CPU.

| Tour | État de l’agent | Décision du serveur | Début du rendu |
| --- | --- | --- | ---: |
| 1 | En ligne | Marqueur de test reçu | Exclu |
| 2 | Déconnecté | CPU, « Tokyo. » | 1 231 ms |
| 3 | Retard imposé de 2 s | Tâche PC annulée, CPU | 1 320 ms |
| 4 | Disponible sur le même canal qu’au tour 3 | Marqueur de retour reçu | Exclu |

Les quatre lectures ont été confirmées. Après une expiration du délai au tour 3, le banc attend 3,1 s avant de jouer la quatrième question pour laisser passer la temporisation de 3 s du serveur. Aucun temps de réveil de Windows ni de chargement CUDA n’a été mesuré.

Deux exécutions de développement ont révélé un défaut de reprise après annulation. Le canal réutilisait une tâche déjà annulée et la quatrième requête ne parvenait pas au moteur du PC. Après remise à zéro de cette tâche dans l’agent, le parcours complet a réussi. Le script exige désormais le retour de l’agent sur ce même canal, le passage par Qwen aux tours 2 et 3, ainsi que l’annulation du traitement lent.

Pour reproduire cet essai avec l’environnement du banc précédent, lancer `python -m tests.browser_pc ../essais/v7/stimuli --out ../essais/v15/pc.json`.

### Deuxième exécution du même appel

Après intégration de la mesure de génération dans le client, le [second relevé](pc-reprise.json) confirme les quatre lectures dans un même appel. Le PC déconnecté, le rendu de « Tokyo » commence après **761 ms** avec Qwen CPU. Sur la question ouverte, le CPU devance cette fois l’échéance du PC. Sa réponse est rendue après **1 310 ms**. Le traitement distant ralenti est annulé. Le PC répond de nouveau au quatrième tour. Les deux marqueurs du PC restent exclus. Ce résultat sur une question courte ne démontre ni une amélioration statistique, ni une génération sur GPU.

Pour une mesure avec le matériel du client, suivre la [recette Windows et VPS](agent-windows.md). Le choix 11 mesure Ollama seul. Le studio exige une lecture confirmée pour comparer les délais de restitution selon la route.
