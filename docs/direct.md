# Audio direct anglais · expérimentation locale

Le moteur [LFM2.5 Audio 1.5B](https://huggingface.co/LiquidAI/LFM2.5-Audio-1.5B) reçoit la parole et génère une réponse en anglais. La variante [GGUF officielle de Liquid AI](https://huggingface.co/LiquidAI/LFM2.5-Audio-1.5B-GGUF) utilise le mode de génération entrelacé. L’exécutable livre un WAV complet à la fin de chaque tour. Cette expérience est désactivée par défaut. Elle réutilise la session du studio et son contrôle d’interruption. Elle ne conserve aucun historique de conversation et ne propose ni transcription, ni choix de timbre, ni repères de phonèmes.

## Conditions d’essai

- Linux x86-64, Python du projet, NumPy et libseccomp. Le binaire publié pour Ubuntu exige les symboles `GLIBC_2.38` et `GLIBCXX_3.4.32` d’après la lecture de ses exécutables et bibliothèques. La machine testée utilise glibc 2.41. Le conteneur standard Debian Bookworm ne convient pas à ce binaire. Utiliser un hôte compatible. Un répertoire temporaire privé permettant l’exécution, `memfd_create` et `/proc/self/fd` sont nécessaires.
- Environ 1,09 Go pour les quatre fichiers GGUF et l’archive du programme. Chaque appel décompresse le programme dans un dossier temporaire de 34 Mo environ. Garder les modèles dans un dossier de confiance en lecture seule pour le service.
- Le test de référence utilise la voix synthétique Flite SLT du filtre FFmpeg. Le moteur direct fonctionne indépendamment de ce générateur de test.
- Les poids suivent la [LFM Open License v1.0](https://huggingface.co/LiquidAI/LFM2.5-Audio-1.5B-GGUF/blob/7d525f883a077e20afb782f2ff618edcae0e39e4/LICENSE). Le dépôt est accessible publiquement, sans clé ni validation manuelle. L’essai local de recherche ne nécessite pas d’achat. L’usage commercial dépend du chiffre d’affaires annuel de l’entité. Dès le seuil de 10 millions de dollars US, vérifier les droits auprès de [Liquid AI](https://www.liquid.ai/lfm-license) avant tout usage commercial. La fiche du modèle crédite notamment les poids Canary de NVIDIA et Mimi de Kyutai sous CC BY 4.0, le code NeMo sous Apache-2.0 et le code Mimi sous MIT. L’archive inclut la licence MIT des auteurs de ggml et les notices des bibliothèques tierces. Le projet ne redistribue ni cette archive ni les poids.

## Installation séparée

Dans un dossier neuf hors du dépôt, télécharger les fichiers publics de la révision testée. Cette étape utilise le réseau. Les scripts d’inférence et d’essai ne téléchargent rien.

```bash
set -eu
umask 077
export VOICE_DIRECT_DIR="$HOME/voix-direct-q4"
mkdir "$VOICE_DIRECT_DIR"
base="https://huggingface.co/LiquidAI/LFM2.5-Audio-1.5B-GGUF/resolve/7d525f883a077e20afb782f2ff618edcae0e39e4"
for prefix in '' mmproj- tokenizer- vocoder-
do
  file="${prefix}LFM2.5-Audio-1.5B-Q4_0.gguf"
  curl --proto '=https' -fLsS "$base/$file" -o "$VOICE_DIRECT_DIR/$file"
done
file=llama-liquid-audio-ubuntu-x64.zip
curl --proto '=https' -fLsS "$base/runners/$file" -o "$VOICE_DIRECT_DIR/$file"
curl --proto '=https' -fLsS "$base/LICENSE" -o "$VOICE_DIRECT_DIR/LICENSE"
```

[Les métadonnées publiques de la révision](https://huggingface.co/api/models/LiquidAI/LFM2.5-Audio-1.5B-GGUF/revision/7d525f883a077e20afb782f2ff618edcae0e39e4?blobs=true) donnent pour chaque objet LFS une taille et une empreinte SHA-256. [Le code de vérification](../engine/direct.py) fixe ces cinq couples et les contrôle à chaque appel avant de lancer le modèle. Conserver l’archive ZIP intacte. Une autre quantification, une archive modifiée ou un fichier remplacé par un lien symbolique sont refusés.

## Lancer le test et le studio

Depuis la racine du dépôt avec l’environnement Python local activé, lancer le test sur un dossier de sortie neuf.

```bash
python -W error -m unittest -v tests.test_direct
python -m scripts.direct --models "$VOICE_DIRECT_DIR" --out /tmp/voix-v3-direct
```

Le script produit `question.wav`, `answer.wav` et `manifest.json`. Le manifeste donne les durées, fréquences, niveaux, empreintes et temps de calcul. Seule la question synthétique fixe est utilisée. Pour tester dans le studio, lancer `VOICE_DIRECT_DIR=/chemin python -m scripts.studio` en remplaçant le chemin par celui du dossier téléchargé. Avec la variable exportée plus haut, `python -m scripts.studio` suffit. L’option **Audio direct** apparaît en mode **Appel** et uniquement en anglais. Retirer la variable puis redémarrer pour désactiver le mode.

La session WebSocket demande `"mode":"call"`, `"lang":"en"` et `"direct":true`. Le studio limite le tour à 12 secondes, détection de fin de parole comprise. Le service d’inférence limite le calcul à 35 secondes. Le client HTTP interne accorde 39 secondes, transport compris. En configuration manuelle, le processus d’inférence lit `VOICE_DIRECT_DIR` et le studio utilise `VOICE_DIRECT_URL` vers sa base HTTP privée. La route `POST /internal/direct` échange des corps `audio/wav`. Elle reste interne et traite un seul appel à la fois.

## Contrat et confidentialité

La fonction bloquante `engine.direct.respond(source, directory, cancel)` prend un WAV canonique mono PCM16 à 16 kHz, le dossier des modèles et éventuellement un `threading.Event`. Le contrôle bas niveau accepte 0,2 à 15 secondes, le studio impose la limite plus courte. Le résultat fournit `audio` en WAV mono PCM16 à 24 kHz, `elapsed_ms` pour le calcul complet et `run_ms` pour le processus seul. Le programme utilise deux fils CPU, un contexte de 1 024 jetons et une borne demandée de 160 jetons générés. Les réponses longues risquent donc d’être incomplètes.

Un fil dédié applique `engine.isolate.offline()` avant tout lancement. Le processus enfant hérite des interdictions de création et de connexion de sockets et s’exécute avec l’option hors ligne. Ses flux de diagnostic sont ignorés. Les fichiers d’entrée et de sortie du modèle résident en mémoire anonyme. La conversion valide les flottants du WAV à 24 kHz et réduit le gain en cas de dépassement de la pleine échelle. Seul le script d’essai écrit la paire synthétique sur disque.

Une annulation par `cancel.set()` interrompt le processus et écarte la réponse. Le code teste le signal pendant la vérification des empreintes et au fil du calcul, puis avant de remettre le résultat. Une limite de 60 secondes protège le processus hors transport HTTP. Les cinq tests sans poids couvrent notamment les formats, une archive altérée, le nettoyage des fichiers, le refus des sockets par le fils et son arrêt réel à l’annulation.

## Résultat mesuré

Le banc local a soumis « What is the capital of France? Give a short answer. » par Flite SLT. La sortie anglaise entendue est « The capital of France is Paris. » Elle est intelligible et plus faible que l’entrée. La réponse est correcte sur cet exemple élémentaire. Le test ne permet pas de généraliser la précision des réponses ou leur naturel.

| Fichier | Durée | Crête | Niveau efficace |
|---|---:|---:|---:|
| `question.wav` | 3,270 s | −4,81 dBFS | −17,24 dBFS |
| `answer.wav` | 2,460 s | −14,48 dBFS | −31,04 dBFS |

Sur cet essai CPU unique, le processus a pris 6 044,2 ms. Le temps complet a atteint 7 154,4 ms avec vérification des fichiers et préparation du programme. Le rapport du temps complet à la durée de réponse atteint 2,9083. Le calcul dépasse la durée de lecture et le premier échantillon ne peut être rendu avant réception du WAV complet. Ces mesures excluent l’attente de fin de tour, le transport HTTP et le matériel de lecture. Elles ne qualifient pas une conversation continue à faible latence. L’anglais est la seule langue annoncée pour ce modèle.
