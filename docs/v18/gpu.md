# V18 · Vérifier le calcul du dialogue sur GPU

Le réglage concerne le processus Linux qui exécute llama.cpp. Il utilise uniquement le matériel accessible à ce processus. Si la RTX est sur un **PC Windows séparé du VPS**, conserver le [relais Windows et Ollama](../v16/comparatif.md) avec association et autorisation par compte. Activer CUDA sur le VPS ne lui donne aucun accès à la carte du PC.

## Choisir une politique

| `VOICE_DEVICE` | Dialogue local | Synthèse | En cas d’échec du chargement GPU du dialogue |
|---|---|---|---|
| `cpu` (par défaut) | CPU | CPU | Aucun essai GPU |
| `auto-llm` | Essai CUDA, puis CPU | CPU | Un seul chargement CPU du même modèle |
| `cuda-llm` | CUDA obligatoire | CPU | Échec explicite |
| `cuda-tts` | CPU | CUDA obligatoire | Aucun essai GPU pour le dialogue |
| `cuda` | CUDA obligatoire | CUDA obligatoire | Échec explicite |

Whisper reste sur CPU dans ces cinq modes. Le repli de `auto-llm` concerne le chargement initial. Il ne rejoue jamais une réponse déjà commencée. Une erreur pendant une génération, un arrêt brutal de la bibliothèque native ou un manque de mémoire tuant le processus ne déclenchent pas ce repli. Relancer le processus pour refaire une tentative CUDA après un repli. Un poids invalide ou absent est refusé avant la sélection du matériel.

## Essayer sur un poste Linux

Préparer les dépendances du studio, les poids du profil voulu et Kitten Pico. Utiliser un environnement Python de test isolé avec le pilote NVIDIA et le kit de développement CUDA compatibles. Vérifier `nvidia-smi` sur cet hôte. Le conteneur CPU fourni n’installe ni le pilote ni l’accès aux périphériques. Pour reconstruire la liaison de la version utilisée par le dépôt, dans cet environnement de test uniquement, la commande suivante demande CUDA à CMake.

```bash
CMAKE_ARGS="-DGGML_CUDA=ON" python -m pip install --no-deps --force-reinstall \
  --no-binary=llama-cpp-python --no-cache-dir llama-cpp-python==0.3.19
```

Conserver le service de modèles sur la boucle locale. Exemple pour le modèle intermédiaire déjà téléchargé et le studio déjà initialisé.

```bash
export VOICE_QWEN_PROFILE=qwen3:1.7b
export VOICE_DEVICE=auto-llm VOICE_LOW_LATENCY=1 VOICE_KITTEN_FR=pico
python -m scripts.models --check
python -m scripts.studio
```

Dans un autre terminal du même hôte, lire uniquement la partie dialogue de la réponse du service local.

```bash
curl -fsS --noproxy '*' http://127.0.0.1:8766/health | \
  python -c "import json,sys; print(json.load(sys.stdin)['dialogue'])"
```

La valeur `null` signifie qu’aucun chargement n’a été confirmé. Le champ `requested` indique l’intention. Le champ `backend` indique le chemin retenu. `profile` et `sha256` identifient les poids utilisés. Sur CPU, `offloadedLayers` vaut zéro. Si un repli est survenu, `fallback` en donne la raison.

| Code | Signification |
|---|---|
| `cuda_unavailable` | Périphérique ou capacité d’accélération indisponible |
| `cuda_load` | Échec de construction du modèle avec CUDA |
| `cuda_unverified` | Déclaration de chargement incomplète, absente ou incohérente |

Pour retenir `backend=cuda`, le moteur demande toutes les couches, vérifie la réussite du constructeur, la sélection de périphériques CUDA et une allocation positive de mémoire de modèle sur chacun de ces périphériques. Une allocation `CUDA_Host` seule ne suffit pas. Le nombre de couches déclaré par llama.cpp doit correspondre aux blocs du modèle plus la couche de sortie. Les lignes brutes du journal natif ne sont pas conservées. Le journal global est restauré après le chargement sur la file de calcul dédiée. Le contrôle utilise les formats de llama-cpp-python 0.3.19. Si ces formats changent, le chargement GPU peut être refusé par prudence.

Ces indices attestent le chargement déclaré et l’allocation. Ils ne mesurent ni le taux d’utilisation matérielle ni la durée d’une réponse. Pour comparer le temps de rendu, lancer le même banc Chromium sur les mêmes WAV avec `VOICE_DEVICE=cpu`, puis `VOICE_DEVICE=cuda-llm`. Vérifier le champ `backend` de chaque rapport. Un essai en mode automatique revenu au CPU compte comme un essai CPU. Comparer les réponses utiles sur le trajet complet, puis vérifier le rendu sur les appareils réels.

## Vérifications réalisées

- Les [tests du chargeur](../../tests/test_v18_device.py) simulent les messages de chargement via des pointeurs de fonction C. Ils vérifient les modes obligatoires, le repli, le rejet des tampons en mémoire hôte et des couches manquantes, la libération du modèle refusé et la restauration du journal.
- Avec les poids Qwen3 0,6B du dépôt, un chargement CPU réel de la bibliothèque 0.3.19 en mode silencieux a produit un tampon `CPU_Mapped` de 604,15 Mio et 28 blocs, soit 29 couches attendues avec la sortie. Le pointeur de journal initial a été restauré. Aucune allocation CUDA n’a été revendiquée.
- Aucune RTX physique accessible sur ce banc. Le chargement sur cette carte et le délai via le réseau du client restent à qualifier.
