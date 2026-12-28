# Architecture et exploitation

## Une seule autorité dans Ollobu

Le serveur d’Ollobu conserve le WebSocket applicatif, son contrôle des comptes et des compagnons, les priorités de transcription, son historique, son moteur de conversation et le contrôle des coûts. L’inférence locale fournit les réponses aux requêtes HTTP existantes. L’activation consiste à choisir ces fournisseurs dans le serveur Ollobu et à contrôler les chemins qui les contournent. Le [guide d’intégration](integration.md) identifie les fichiers et les versions examinés.

Le studio simule le rôle de l’application cliente pour les essais hors produit. Il possède un WebSocket de test, son propre domaine de comptes de laboratoire et un modèle local sans outils. Le studio ne lit ni n’écrit les conversations d’Ollobu. En production applicative, retirer le studio et désactiver son adaptateur de dialogue Qwen. Un seul client capture et lit le son par appel.

| Élément | Implémentation | Responsabilité |
|---|---|---|
| Capture et sortie | `sdk/audio-worklet.mjs`, `sdk/voice.mjs` | Demande de permission, annulation d’écho demandée au navigateur, rééchantillonnage, horloge du rendu, interruption, reconnexion |
| Animation | `sdk/companion.mjs` | Validation de la piste fournie, énergie après traitement, retour au repos. Les composants graphiques restent dans l’application |
| Apprentissage facultatif | `engine/learning.py`, `engine/glossary.py` | Règles à valider par compte, mesures, essais réversibles et [limites de conservation](../APPRENTISSAGE.md) |
| API de test | `engine/server.py` | Tickets, contrôles d’origine, limites, préférences SQLite et révocation |
| Tour de parole | `engine/audio.py`, `engine/dialogue.py`, `engine/session.py` | Détection adaptative, prélecture, brouillon, interruption, synthèse et crédit de lecture |
| Adaptateurs | `engine/providers.py`, `engine/tts.py` | Whisper, réponses compatibles SSE locales, Kokoro, eSpeak et Flite |
| Calcul | `engine/inference.py`, `engine/qwen.py`, `engine/mandarin.py` | Exécution locale par file série et par modèle, synthèse progressive par propositions |
| Sauvegarde | `scripts/backup.py` | Copie des préférences validées vers une destination neuve |

### Détection et interruption

Le micro fournit des fenêtres de 20 ms. Le détecteur suit le bruit ambiant, ignore la composante continue, conserve jusqu’à 200 ms avant déclenchement et demande quatre fenêtres actives. Il attend normalement 500 ou 680 ms de silence selon la durée de parole, avec 360 ms de marge supplémentaire si la phrase semble suspendue. La limite absolue est de 25 secondes. Ce compromis peut couper une longue réflexion. Une phrase très brève peut être écartée. La réduction de bruit et l’annulation de l’écho dépendent du navigateur, du pilote et des périphériques. Il n’existe pas encore d’annulateur d’écho acoustique indépendant qualifié.

En appel local, après 160 ms de faible énergie, le moteur peut faire décoder le début d’une prise de 1,6 à 8 s avec un complément de silence. Cette opération peut masquer une partie du coût de reconnaissance. Elle ne sollicite jamais le modèle de dialogue avant la fin confirmée. Un retour de parole ou même une remontée d’énergie plus faible annule cette hypothèse. Si le texte est vide ou si le fournisseur échoue, le moteur traite le signal complet à la fin de la prise. Deux tentatives anticipées au maximum par tour. La dictée et les préécoutes ne bénéficient pas de ce chemin. Le silence ajouté peut modifier la ponctuation. Une fin de mot très douce sous le seuil reste un risque à tester. Les règles lexicales FR, EN et ZH dans `engine/dialogue.py` ne prolongent que les fins incomplètes détectées à temps. Elles ne constituent pas une analyse sémantique complète.

Un tour possède un numéro croissant. Le début d’une nouvelle parole interrompt un calcul ou un son précédent. L’interruption annule les tâches asynchrones, vide les crédits, invalide les anciens résultats et purge la file dans l’AudioWorklet. La poursuite d’un calcul natif déjà commencé peut encore consommer du CPU. Les résultats annulés ne doivent plus entrer dans la session. Le serveur bloque la synthèse après huit fragments en attente. Un accusé ne libère que le premier identifiant de la file. Un nouvel essai chez un autre fournisseur n’est possible qu’avant le premier WAV de la proposition concernée. La bascule est annoncée au client, sans passage automatique à une API externe.

Le cache mémoire conserve au plus quatre synthèses courtes de 180 000 octets chacune par session. Le texte, les résultats provisoires et les derniers échanges restent éphémères. En appel, le contexte du banc est limité aux trois dernières paires question et réponse dont une partie a été confirmée. Le moteur exige les deux signaux de rendu et de fin de lecture de chaque bloc consécutif. Seules les propositions entières terminées avant la coupure alimentent le contexte. Un client de test envoyant uniquement des crédits de flux ne crée pas de mémoire de réponse. En dictée, la transcription produit uniquement un brouillon. Une reconnexion démarre une nouvelle session, sans retransmettre l’audio et sans recopier le dialogue précédent. L’application hôte reste seule responsable d’une reprise de son historique.

### Horloges et animation

La réception du premier PCM valide confirme le micro. Un signal silencieux ne garantit ni la qualité du micro ni la présence de l’utilisateur. Le navigateur mesure séparément le premier bloc rendu et le premier échantillon dont l’amplitude atteint un pas PCM 16 bits. L’événement `level` de sortie utilise l’énergie mesurée après gain. Les débuts de phonèmes IPA produits par eSpeak sont rattachés au bloc concerné. Sans piste acoustique valide, le SDK expose une énergie et une forme de bouche inconnue. Utiliser les états d’écoute, parole, interruption et silence pour piloter le regard et les expressions existants. L’horloge logicielle ne connaît pas la latence restante du système, du Bluetooth ou du transducteur.

## Configuration

| Variable | Rôle et valeur |
|---|---|
| `VOICE_REQUIRE_SCOPE` | Un mode est exigé par défaut. La valeur `0` active la compatibilité des anciens clients hors intégration. Voir les [restrictions du ticket](api.md#portée-des-tickets). |
| `VOICE_KEYS_JSON` | Objet JSON des comptes du studio vers des secrets ASCII distincts de 24 caractères minimum. Obligatoire, généré par `scripts.init`. Ne pas journaliser |
| `VOICE_DB` | Base des préférences, `data/voices.db` par défaut, et carnet joint avec le suffixe `.learning.db`. Utiliser `:memory:` pour des essais temporaires |
| `VOICE_ORIGINS` | Liste exacte séparée par virgules. Par défaut HTTP sur localhost et 127.0.0.1, port 8765 |
| `VOICE_BIND`, `MODELS_BIND`, `MODELS_PORT` | Boucle locale par défaut. Port du studio 8765, inférence 8766. Compose limite la publication du studio au poste local |
| `VOICE_STT_URL` | Base privée de Whisper. Son absence désactive la cascade texte et la dictée |
| `VOICE_LLM_URL`, `VOICE_MODEL` | Serveur local compatible chat SSE, modèle par défaut `qwen3:0.6b`. Sans URL, mode de diagnostic annoncé `rules`. Une panne n’active pas de modèle distant |
| `VOICE_KOKORO_URL`, `VOICE_KOKORO_LANGS`, `VOICE_KOKORO_MIX` | Base privée, liste `fr,en,zh`, mélange sur activation explicite. `VOICE_LOCAL=0` ou `VOICE_KOKORO=0` neutralise cet adaptateur Kokoro |
| `VOICE_EARLY_STT` | Activé par défaut pour les appels Whisper locaux. Définir à 0 pour désactiver le décodage pendant les pauses et la prolongation lexicale. Au plus 32 calculs anticipés et 64 hypothèses provisoires par compte et par minute |
| `VOICE_FR_NACRE` | Activé par Compose et le lanceur du studio. Autorise le choix de Nacre sur le serveur vocal intégré |
| `VOICE_KOKORO_IDS` | Liste facultative de voix autorisées par le studio, séparées par une virgule. Restreindre la liste aux profils validés pour le déploiement |
| `WHISPER_FR_SMALL`, `WHISPER_ADAPT` | Décodage français dédié et contexte adaptatif, activés par le lanceur local et Compose |
| `VOICE_DEVICE` | CPU par défaut, CUDA en option documentée dans [Calcul local](calcul-local.md) |
| `VOICE_WARM_CONTROLS`, `VOICE_BREATH` | Préparation de phrases publiques au démarrage et respiration facultative. Le souffle est désactivé par défaut |
| `VOICE_DIRECT_DIR`, `VOICE_DIRECT_URL` | Répertoire et base HTTP pour [l’audio direct anglais](direct.md), désactivé par défaut |
| `VOICE_PARTIALS` | `1` pour les hypothèses provisoires. Réduire à `0` si la file CPU pénalise la transcription finale |
| `MODEL_DIR`, `WHISPER_FILE` | Chemin des poids et fichier Whisper. Valeurs usuelles `models` et `ggml-base.bin` |
| `MODEL_THREADS`, `WHISPER_AUDIO_CTX` | Trois fils par modèle. Contexte 0 complet par défaut, 512 dans Compose pour les segments de 1,6 à 8 s. Voir les [règles de sélection](calcul-local.md) |
| `VOICE_QWEN`, `MODEL_WARMUP` | `1` charge le dialogue du banc et préchauffe les modèles si les deux sont activés. Les autres voix peuvent encore entraîner une initialisation |

## Données, accès et supervision

Les clés du studio sont destinées au test local uniquement. Les tickets sont aléatoires, liés au compte et au compagnon, à usage unique, valables 30 secondes et transmis dans le premier message. Les compteurs, quotas et sessions sont en mémoire dans un processus unique. Deux connexions simultanées par compte, trente demandes de ticket et vingt-quatre tours par minute. Les limites se réinitialisent au redémarrage. Le port d’inférence n’a pas d’authentification applicative. Isoler son accès sur un réseau de confiance réservé aux serveurs, exclure tout autre conteneur et interdire l’exposition publique. Les URL sont définies par l’opérateur. Un relais d’inférence exploité ailleurs doit faire l’objet d’un contrôle indépendant des accès et de la conservation.

Les journaux d’accès HTTP sont désactivés et les messages d’erreur n’incluent ni PCM, ni texte, ni clé. Les WAV sont traités en mémoire. Les threads d’inférence Linux appliquent un filtre seccomp qui refuse la création de sockets et les nouvelles connexions. Les événements de télémétrie ONNX sont désactivés. Le transport HTTP appartient au processus serveur. Ces contrôles ne remplacent pas une politique réseau de conteneur. Le réseau d’inférence de Compose est interne. Les téléchargements ont lieu séparément pendant la préparation.

Le consentement de session ne confère aucun droit à l’entraînement ou au clonage. Aucun enregistrement de voix privée, entraînement, import de clone ou export d’empreinte vocale n’est prévu. La suppression ferme les connexions et supprime tickets et réglages du compte. Elle ne constitue pas un effacement cryptographique de la mémoire, des anciennes copies de sauvegarde ou des appareils. Les procédures de [restauration](sauvegarde.md) couvrent les exclusions. Changer les clés et redémarrer pour révoquer définitivement un compte de test.

Contrôler `/healthz`, `/v1/metrics`, l’état `loaded` de `/health` et un aller-retour synthétique. Un processus actif seul ne prouve pas qu’une inférence est possible. Suivre la médiane et les percentiles de latence par langue, la profondeur des files et le taux de tours interrompus sur une charge représentative avant toute ouverture.

## Projets, modèles et licences

| Source | Licence publiée et rôle | Matériel validé dans ce lot |
|---|---|---|
| [Whisper](https://github.com/openai/whisper), [whisper.cpp](https://github.com/ggml-org/whisper.cpp), [pywhispercpp](https://github.com/absadiki/pywhispercpp) | MIT, reconnaissance multilingue. Poids convertis [Base, Small Q5_1 et Tiny](https://huggingface.co/ggerganov/whisper.cpp) | CPU Linux |
| [Qwen3 0.6B GGUF](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF) | Apache-2.0, Q8_0 pour les essais de dialogue. Le petit modèle n’a aucune autorité sur les actions Ollobu | CPU Linux |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) et [liaison Python](https://github.com/abetlen/llama-cpp-python) | MIT, compilation locale, CPU par défaut, déport CUDA optionnel | CPU Linux |
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), [conversion INT8](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) | Poids Apache-2.0. Voir le [détail par voix et composant](voix.md), notamment les composants GPL | ONNX Runtime CPU |
| [aiohttp](https://github.com/aio-libs/aiohttp), [NumPy](https://github.com/numpy/numpy), [ONNX Runtime](https://github.com/microsoft/onnxruntime) | Apache-2.0, BSD-3-Clause et MIT respectivement | Python 3.12 Linux |

Les accélérateurs peuvent être étudiés en remplaçant le service privé par une version compatible avec les mêmes routes. Les performances GPU, Metal et les binaires ARM n’ont pas été mesurés. Les versions installées sur un environnement Linux neuf sont dans `constraints-linux.txt`. Les fichiers de modèles ne sont pas redistribués ici. Vérifier les obligations de chaque composant, y compris les bibliothèques liées, avant toute redistribution commerciale.
