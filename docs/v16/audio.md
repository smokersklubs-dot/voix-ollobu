# Audio facultatif sur le PC du client

Un utilisateur peut confier à **son propre PC** la transcription de ses phrases françaises et anglaises et la synthèse de deux voix Kokoro. Le serveur vocal conserve le contrôle de l’appel, du dialogue et du choix du moteur. L’agent fonctionne aussi en mode audio sur le processeur du PC sans GPU pour le dialogue. Une machine peu puissante ou une liaison lente peuvent augmenter le délai de réponse. Vérifier le temps du premier son dans le studio avant de choisir un profil.

## Activation

1. Dans le déploiement d’essai, activer `VOICE_PC_AGENT=1` et `VOICE_PC_AUDIO=1` pour le service vocal. Vérifier l’adresse HTTPS du studio et l’état du modèle CPU de secours.
2. Sur un PC Windows x64 équipé de Python 3.12, suivre le [guide de l’assistant](../../scripts/windows/agent/README.md). Choisir le pack **Audio CPU** pour commencer. L’installation nécessite une connexion et se fait uniquement à la demande. Les commandes équivalentes dans le menu sont 14 ou 15 pour installer le profil puis 17 pour l’autoriser dans la configuration du PC. Redémarrer l’agent après un changement.
3. Vérifier le nom de l’appareil associé dans le studio. Activer le calcul sur ce PC puis autoriser séparément l’audio pour l’appel. Sans cette dernière autorisation, la reconnaissance et la voix restent sur le service. Ne pas activer ce mode sur un PC partagé ou non maîtrisé.
4. Essayer `ff_siwis` en français et `af_heart` en anglais. Une voix différente ou une langue non couverte conserve le traitement habituel. Comparer les routes effectivement utilisées, puis arrêter l’agent au cours de l’appel pour tester la relève.

Le terminal transmet toujours le son au service vocal. Pour les tours éligibles, le PC peut recevoir une copie de la phrase en PCM mono 16 kHz, au plus 12 secondes par requête, et le texte de la réponse à prononcer, au plus 240 caractères par bloc. Il renvoie le texte reconnu ou le signal PCM mono 24 kHz. Une synthèse de plus de 15 secondes par bloc est rejetée. L’agent ne demande aucun accès au micro Windows. Le modèle reçoit le signal en mémoire. Les sorties privées ne sont ni ajoutées à un cache de réponses ni écrites dans des fichiers audio par ce module.

## Modes de calcul

| Opération | Mode CPU | Mode CUDA facultatif |
| --- | --- | --- |
| Transcription | whisper.cpp Base multilingue sur CPU | Même moteur sur CPU |
| Synthèse | Kokoro INT8, ONNX Runtime CPU | ONNX Runtime GPU, priorité à CUDA pour les opérations compatibles, autres opérations sur CPU |
| Dialogue | Choix indépendant | Choix indépendant |

La [roue officielle pywhispercpp 1.4.0](https://pypi.org/project/pywhispercpp/1.4.0/) est utilisée sur Windows. La [variante CUDA de Whisper](https://github.com/absadiki/pywhispercpp#installation) nécessite une compilation dédiée. Elle n’est pas incluse. L’installation standard préserve les ressources du GPU pour le dialogue.

Pour le profil de synthèse NVIDIA, prévoir **CUDA 12 et cuDNN 9** compatibles avec ONNX Runtime GPU 1.23.2. L’agent tente le [préchargement des DLL](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#preload-dlls) puis vérifie la priorité du fournisseur et génère deux phrases de chauffe. Un échec entraîne un nouvel essai du fournisseur CPU local. Si la bibliothèque ne peut pas être importée ou qu’aucun profil ne réussit, le service garde la synthèse. Le libellé `onnx-cuda+cpu` indique l’ordre des fournisseurs chargé. Il ne prouve ni la proportion d’opérations sur GPU ni un gain de vitesse. Aucun pilote n’est installé automatiquement.

Au démarrage, les capacités de reconnaissance et de synthèse sont vérifiées séparément. Chaque moteur dispose d’une file limitée à un calcul natif. Une interruption invalide le résultat en attente. Un appel de bibliothèque déjà lancé peut terminer son calcul en mémoire. Pendant ce temps, le client refuse les requêtes supplémentaires sur cette file pour laisser le serveur prendre la suite. Les transcriptions dont le score est trop faible sont également écartées. Ce score est une heuristique sur les jetons décodés.

## Installation vérifiable

Le [programme d’installation du pack](../../scripts/pc_audio_install.py) reprend le [manifeste des modèles](../../scripts/models.py). Les trois fichiers pèsent au total **268 527 134 octets**, hors dépendances. Leur taille et leur SHA-256 sont contrôlés après téléchargement et à la chauffe. Les roues Python x64 sont verrouillées par version et SHA-256 pour Python 3.12. Pip refuse les distributions sources, les modules non listés et les empreintes incohérentes.

- [Dépendances communes](../../requirements-pc-audio-common.txt)
- [Profil CPU](../../requirements-pc-audio.txt)
- [Profil CUDA](../../requirements-pc-audio-cuda.txt)

Les deux variantes ONNX s’installent dans des répertoires distincts du dossier `Runtime`. Chaque sélection est publiée après l’installation du profil entier. Une désinstallation de l’agent retire également ces profils et les poids stockés dans son propre `Runtime`. Le moteur de calcul ne télécharge aucun poids supplémentaire au cours d’un appel. Le serveur Linux utilise sa restriction réseau par thread. L’agent Windows repose sur les chemins locaux vérifiés et sur la désactivation de la télémétrie ONNX. Aucun cloisonnement réseau Windows équivalent à seccomp n’a été qualifié.

## Essai synthétique

Le [test natif](../../tests/pc_native_voice.py) génère deux phrases publiques avec Kokoro, valide la durée, la fréquence et le niveau, puis rééchantillonne chaque signal et le fait transcrire par Whisper. Il contrôle la langue, les mots attendus et le signal d’incertitude. Les deux transcriptions du relevé Linux correspondent après normalisation.

| Signal synthétique | Durée produite | Synthèse | Transcription |
| --- | ---: | ---: | ---: |
| « Quelle est la capitale de la France ? » | 1 749 ms | 801,6 ms | 227,4 ms |
| « Where is the nearest train station? » | 1 749 ms | 928,8 ms | 197,2 ms |

Relevé local Linux sur CPU partagé. Chauffe initiale de 8 365,6 ms. Une seule mesure par phrase. Ces temps concernent le modèle seul, sans réseau, sans génération de réponse et sans lecture acoustique. La conversation sous 800 ms, les performances CUDA et la compatibilité avec une carte graphique donnée restent à vérifier séparément.

### Contrôle Windows sur machine virtuelle

Le [travail Windows Server 2025 du 28 décembre 2026](https://github.com/smokersklubs-dot/voix-ollobu/actions/runs/52311164327/job/161781855747) a installé les dépendances et les trois modèles, exécuté la boucle réelle sur le profil CPU et retiré le profil temporaire. Après 3 701,7 ms de chauffe, les deux phrases ont été reconnues exactement après normalisation.

| Signal | Synthèse | Transcription |
| --- | ---: | ---: |
| Français | 867,0 ms | 275,8 ms |
| Anglais | 913,8 ms | 232,6 ms |

Cette exécution sur machine virtuelle ne sollicitait ni carte NVIDIA, ni micro physique, ni VPS distant.

### Reproduire le contrôle

Sous Linux avec les dépendances des modèles et les poids déjà installés, depuis la racine du dépôt, exécuter `OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 python tests/pc_native_voice.py`. Sur Windows, le [test d’installation isolée](../../tests/pc-audio-win.ps1) crée un profil temporaire, exécute la procédure CPU avec de vrais téléchargements, teste les deux boucles puis désinstalle le profil. Le test imprimera la cause d’un refus de qualification si les mots attendus manquent ou si la transcription est incertaine.

## Dépendances et diffusion

Le moteur utilise [whisper.cpp](https://github.com/ggml-org/whisper.cpp) et pywhispercpp sous MIT. Le modèle [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) est publié sous Apache-2.0. Le [paquet de synthèse](https://github.com/thewh1teagle/kokoro-onnx) repose aussi sur [eSpeak NG](https://github.com/espeak-ng/espeak-ng) et [phonemizer-fork](https://pypi.org/project/phonemizer-fork/3.3.2/), avec des composants sous GPL. Les droits de diffusion des voix et les obligations de chaque composant restent à examiner avant une distribution commerciale.
