# V18 · Qualité du dialogue et délai avant le premier son

**28 décembre 2026 · Pilote privé · Seuil de 95 % non atteint.** Les trois modèles ont été chargés pour de vrai et sont revenus sur CPU faute de CUDA. Sur 41 essais par profil, il faudrait 39 réponses utiles strictement sous 800 ms. Le meilleur résultat est de 16. Même en supprimant tout délai de calcul, les réponses jugées justes plafonnent ici à 28 sur 41. Il faut donc travailler aussi la transcription et le contenu.

| Dialogue | Réponses jugées justes | Utiles et sous 800 ms | Dont Qwen seul, hors outils et demandes de précision du moteur | Médiane du premier son | P95 du premier son |
|---|---:|---:|---:|---:|---:|
| Qwen3 0,6B Q8 | 27/41 | 16/41 · 39,0 % | 10/30 | 720 ms | 2 150 ms |
| Qwen3 1,7B Q4 | 27/41 | 13/41 · 31,7 % | 8/32 | 941 ms | 2 976 ms |
| Qwen3 4B Instruct Q4 | 28/41 | 7/41 · 17,1 % | 1/32 | 1 100 ms | 2 029 ms |

Les délais globaux couvrent tous les rendus confirmés, même les réponses fausses et les demandes de précision. La médiane de 720 ms masque 25 tours trop lents ou insuffisants. Le 4B fournit une seule réponse juste de plus, sur une courte série avec répétitions. Cette différence ne permet pas de le déclarer plus intelligent. Le modèle et la quantification changent ensemble. Aucune variante n’est promue automatiquement.

[Campagne recalculée](campagne.json) · [Données et avis](./) · [Protocole GPU](gpu.md) · [Relais Windows](agent.md)

## D’où vient le délai

Médianes par étape pour les tours produits par Qwen, outils exclus. Chaque colonne est calculée sur les différences au sein des tours, sur l’horloge du navigateur. Les médianes de colonnes ne s’additionnent pas.

| Profil | Fin de parole → transcription finale | Transcription → premier segment à dire | Segment → premier son | Fin de parole → son |
|---|---:|---:|---:|---:|
| 0,6B | 434 ms | 250,5 ms | 158,5 ms | 921,5 ms |
| 1,7B | 432,5 ms | 333 ms | 160 ms | 979,5 ms |
| 4B Instruct | 423,5 ms | 671,5 ms | 170 ms | 1 370 ms |

La première colonne inclut la détection du silence. La génération peut commencer avant validation de la transcription. La dernière étape comprend la synthèse, le transport local et le rendu. Le 4B consomme à lui seul une grande partie du budget entre transcription et premier segment. Pour une RTX sur un PC séparé, mesurer aussi les deux trajets réseau, la charge de la carte et le délai des premiers mots. Vérifier la concurrence avec les tâches graphiques et la reprise sur CPU, puis comparer 1,7B et 4B sur les mêmes questions nouvelles.

## Trois séries par modèle

| Série | 0,6B | 1,7B | 4B Instruct | Comparaisons avec le 0,6B |
|---|---:|---:|---:|---|
| 16 tours · ordre croissant de taille | 6/16 | 3/16 | 3/16 | [1,7B](bilan-medium.json) · [4B](bilan-large.json) |
| 9 tours complémentaires | 3/9 | 5/9 | 2/9 | [1,7B](bilan-medium-extra.json) · [4B](bilan-large-extra.json) |
| 16 tours rejoués · ordre inverse des modèles | 7/16 | 5/16 | 2/16 | [1,7B](bilan-medium-repeat.json) · [4B](bilan-large-repeat.json) |

123 tours, tous avec rendu confirmé. Il s’agit de 25 positions de test par profil dont 16 rejouées. Elles incluent un dialogue suivi et des questions répétées. Ces résultats descriptifs ne mesurent pas la population réelle. La charge du CPU partagé varie. La V17 publiait notamment 14 démarrages rapides sur 24 tours Qwen, sans condition de pertinence. Les dénominateurs et le critère ont changé.

- **Entrée** — Les mêmes fichiers WAV synthétiques français de la V17, voix Kokoro Siwis, vérifiés par empreinte. Micro virtuel, serveur sur boucle locale, Chromium 149.0.7827.0. Modèles préchauffés, Whisper base et small quantifié, llama-cpp-python 0.3.19, Kitten Pico Amélie et Théo. Six threads de reconnaissance et de dialogue, trois pour le modèle audio. Les profils V17 de préparation anticipée et de voix Pico sont actifs. Les réponses factuelles rapides sont désactivées. L’arithmétique et les langues officielles restent identifiées séparément.
- **Temps** — Du dernier niveau d’entrée ≥ 0,008 au premier niveau de sortie ≥ 0,015 dans Web Audio. La livraison doit être confirmée et complète. Le P95 correspond au rang supérieur de 0,95 × N sur les résultats bruts. Le début du son est une approximation du début de la parole utile. Il ne date ni le mot décisif ni la sortie physique du haut-parleur.
- **Traçabilité** — Les neuf journaux identifient le modèle chargé, les poids, le matériel et le repli. Le deuxième passage de 16 ajoute un contrôle au niveau de chaque flux Qwen, une fois la télémétrie de provenance ajoutée. Les premiers journaux ne sont pas complétés rétroactivement.
- **Contenu** — [Le barème](../../scripts/score_v18.py) vérifie certaines réponses exactes, les répétitions et plusieurs erreurs connues. Les autres cas sont appréciés par IA sur le texte, sans écoute humaine. Les avis `notes-*.json` sont liés au contexte, au premier segment et à la réponse entière. Une demande de précision peut éviter une erreur, mais reste hors des succès. Une réponse correcte dont le premier segment est vide de sens ne gagne aucun point de vitesse. Aucun filtrage des échecs du dénominateur général. Le sous-groupe Qwen varie selon la décision du moteur de demander une précision.
- **Exemples de jugement** — « Le contraire de froid est l’humidité » échoue malgré 580 ms. « Thé pur, plaisir quotidien » réussit en 770 ms. La préférence inventée « elle aime cuisiner » invalide l’idée de cadeau. La lumière présentée comme directement transformée en nourriture est jugée insuffisante. « C’est une couleur chaude » perd la consigne « Cite » même si le modèle répond « jaune ». Un café seul a été jugé insuffisant comme proposition de petit déjeuner. Ces appréciations conservatrices peuvent être révisées en modifiant les avis et en recalculant tous les bilans concernés.
- **Défauts persistants** — Les confusions « platypique », « Baby Cha » et « monfragile » apparaissent avant la génération. Tester des locuteurs humains, les noms métier, les langues mixtes et des scénarios inédits avant toute conclusion commerciale. Ni comparaison concurrentielle, ni écoute humaine, ni mesure sur iPhone, Samsung, RTX ou VPS distant.

## Ce qui change

Dans l’[Atelier vocal](../v16/atelier.md), choisir **Comparer les 3 modèles Qwen**. Changer de série pour comparer la stabilité et les demandes complémentaires. Le fichier autonome permet l’écoute de quatre extraits et la consultation des mesures. La conversation en direct exige le studio démarré localement.

Le studio affiche dans **Les 7 étapes du tour** le modèle et le matériel du flux de dialogue effectivement retenu en mode basse latence. L’événement WebSocket `metrics` peut fournir `llmProfile`, `llmBackend` et, en cas de repli, `llmFallback`. Les appels via le PC conservent `pcRoute` et `pcModel`. Ces champs restent absents sur un autre fournisseur ou lorsque la provenance n’est pas établie. La génération tronquée avant la marque de fin échoue. Pour une réponse vocale ordinaire, `drained.complete` indique si la livraison audio a été continue. Ce champ ne certifie pas le sens des propos.

Les trois profils reprennent le même service de dialogue. Le [registre local](../../engine/qwen_profiles.py) fixe la taille et l’empreinte des fichiers. Le studio refuse une discordance avec le service de modèles. Le modèle Instruct utilise son propre début de réponse. Les deux autres conservent le format Qwen3 sans raisonnement vocalisé. Le réglage initial reste à 0,6B sur CPU.

| Profil | Poids du dialogue | Source |
|---|---|---|
| `qwen3:0.6b` | 639 Mo · Q8_0 | [Qwen3 0.6B GGUF](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF) |
| `qwen3:1.7b` | 1 359 Mo · Q4_K_M | [Couche du modèle Ollama](https://ollama.com/library/qwen3:1.7b) |
| `qwen3:4b-instruct` | 2 497 Mo · Q4_K_M | [Couche du modèle Ollama](https://ollama.com/library/qwen3:4b-instruct) |

La taille sur disque ne donne pas la mémoire vidéo totale nécessaire. Les conditions des modèles de dialogue sont référencées dans le [comparatif](../v16/comparatif.md). Les voix ont leurs [propres conditions](../v9/qualification.md). Cette campagne n’accorde aucun droit de redistribution. Aucun poids ni enregistrement client n’est inclus.

### Activer un essai

Après installation des dépendances du studio, initialisation du compte et installation de Kitten Pico, les commandes suivantes téléchargent les fichiers manquants du profil choisi et vérifient leurs empreintes. Utiliser uniquement la commande avec `--check` pour rester hors ligne.

```bash
export VOICE_QWEN_PROFILE=qwen3:1.7b
python -m scripts.models --profile "$VOICE_QWEN_PROFILE"
python -m scripts.models --check
export VOICE_DEVICE=auto-llm VOICE_LOW_LATENCY=1 VOICE_KITTEN_FR=pico
export VOICE_V17_DRAFT=1 VOICE_V17_PICO=1
python -m scripts.studio
```

[CUDA dans le processus Linux](gpu.md) exige une compilation compatible, un pilote et une carte accessibles au processus. L’image Compose fournie est destinée au CPU. [Le relais Windows](agent.md) utilise séparément Ollama sur le PC associé, avec autorisation par compte. Sur le VPS, activer `VOICE_PC_AGENT=1` et, pour tester le démarrage simultané, `VOICE_V18_PC_CLAUSE=1`. Le serveur prépare alors aussi sa réponse, même si le PC gagne. Le premier texte est retenu sans mélanger les deux flux. Aucun changement de fournisseur après la première livraison. Pour revenir aux réglages initiaux, retirer les variables ajoutées puis redémarrer les services.

## Vérifications distinctes des 123 tours

Le [test de relais](relais.json) conserve un appel Chromium et la même connexion vocale pendant quatre tours. Le protocole d’agent est réel, son calcul GPU est remplacé par des réponses fixes. Le PC disponible répond au premier tour. Au deuxième tour, le PC déconnecté laisse le vrai Qwen3 1,7B répondre sur CPU en 690 ms au premier son. Au troisième, la réponse CPU arrive en 942 ms et le travail tardif du PC est annulé. Le PC retrouve la main au quatrième tour. Les quatre rendus sont confirmés. Ces résultats sont exclus du calcul des 95 %.

Le banc de développement a exécuté 439 tests Python avec le test local du modèle activé et 147 tests du SDK. La fermeture de llama-cpp-python a émis deux avertissements sur des fichiers de redirection vers `/dev/null`. Les sept parcours Chromium couvrent l’Atelier, la trace de l’appel, l’association PC, le banc mobile avec profils simulés, le SDK privé, les sorties et les quotas. Le fichier autonome a été ouvert à 390 et 1 400 pixels, les quatre extraits ont avancé en lecture, les quatre vues de résultats ont été vérifiées et aucune requête HTTP n’a été observée. Le contrôle automatique du temps de lecture ne constitue pas une écoute humaine.

## Reproduire et contrôler

### Relire les données versionnées

```bash
python -m scripts.campaign_v18 > /tmp/ollobu-v18.json
diff -u docs/v18/campagne.json /tmp/ollobu-v18.json
python -m scripts.campaign_v18 --require-95 medium
```

La commande finale renvoie 2 sur cette campagne. Le code 0 avec `--require-95` exige 95 % de réponses utiles sous 800 ms sur le total et sur les tours Qwen, des rendus confirmés et le maintien des tours Qwen de référence. Remplacer `medium` par `base` ou `large` pour contrôler les autres profils. Une CI verte vérifie le code et la reproductibilité du calcul. Elle n’implique aucune approbation commerciale.

### Refaire les appels sur de nouveaux fichiers

Installer les trois profils, les dépendances des modèles, Kitten Pico et Chromium pour Playwright. Exécuter depuis la racine du dépôt. Définir `CHROMIUM_PATH` au besoin. La génération des entrées crée de nouveaux WAV. Des différences de versions peuvent changer les empreintes. Toujours comparer les mêmes fichiers et refaire les avis dès que le texte ou le contexte change.

```bash
set -eu
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=3 MKL_NUM_THREADS=1
export WHISPER_THREADS=6 VOICE_LLM_THREADS=6 MODEL_THREADS=3
export VOICE_PARTIALS=1 VOICE_WARM_PREFIXES=stock VOICE_QWEN_MMAP=1
export VOICE_LOCAL_TOOLS=1 VOICE_LOW_LATENCY=1 VOICE_QUICK_FACTS=0
export VOICE_QWEN_COMPACT=0 VOICE_V11_ENDPOINT=0
export VOICE_V17_DRAFT=1 VOICE_V17_PICO=1 VOICE_DEVICE=auto-llm
d="$(mktemp -d)"
python -m tests.browser_free "$d/stimuli" --generate
python -m tests.browser_free "$d/stimuli" --generate --transfer
rejouer_dialogue() {
  nom="$1"
  profil="$2"
  shift 2
  VOICE_QWEN_PROFILE="qwen3:$profil" DIALOGUE_REPORT="$d/$nom.json" \
    python -m tests.browser_free "$d/stimuli" "$@"
}
rejouer_dialogue base 0.6b
rejouer_dialogue medium 1.7b
rejouer_dialogue large 4b-instruct
rejouer_dialogue base-extra 0.6b --transfer
rejouer_dialogue medium-extra 1.7b --transfer
rejouer_dialogue large-extra 4b-instruct --transfer
rejouer_dialogue large-repeat 4b-instruct
rejouer_dialogue medium-repeat 1.7b
rejouer_dialogue base-repeat 0.6b
python -m scripts.score_v18 "$d/base.json" "$d/medium.json" --review-template > "$d/notes-medium.json"
```

Lire les tours indiqués dans les deux rapports. Renseigner seulement les champs `verdict` du fichier d’avis. Utiliser `correct` si la transcription garde le sens et que la réponse complète est juste dès sa première proposition. Utiliser `late` si la bonne information arrive plus tard et `wrong` pour une erreur. Conserver `pending` dans une revue provisoire. La campagne cumulée exige tous les avis. Reprendre le calcul pour chaque paire, avec `--transfer` pour les séries de neuf.

```bash
python -m scripts.score_v18 "$d/base.json" "$d/medium.json" \
  --reviews "$d/notes-medium.json" > "$d/bilan-medium.json"
# Une fois les six bilans et leurs avis terminés
python -m scripts.campaign_v18 "$d"
# Essai séparé avec PC simulé et serveur CPU réel
VOICE_V18_PC_CLAUSE=1 VOICE_QWEN_PROFILE=qwen3:1.7b VOICE_V17_DRAFT=0 VOICE_V17_PICO=0 \
  python -m tests.browser_pc "$d/stimuli" --out "$d/relais.json"
```

Pour isoler l’effet du GPU Linux, répéter dans deux dossiers avec `VOICE_DEVICE=cpu` puis `VOICE_DEVICE=cuda-llm` sur les mêmes WAV. Une machine sans CUDA ne peut pas valider le second profil. Pour le trajet PC et VPS, utiliser le [protocole Windows](agent.md) avant la [qualification téléphone](../v13/mobile.md).
