# Calcul local et choix du décodeur

## Installation et confidentialité

Préparer les cinq fichiers de base avec `python -m scripts.models`. Cette commande télécharge des fichiers publics et vérifie leur taille et leur SHA-256. Les tests de la version Tiny requièrent en plus `--benchmark`. Le service ne lance aucun téléchargement. Pour un contrôle sans accès réseau, lancer `python -m scripts.models --check` puis `python -m scripts.device`. Utiliser le même compte système et le même environnement virtuel que pour les modèles. Aucune clé de fournisseur ne doit y être nécessaire.

Le serveur du studio communique avec le serveur de modèles par HTTP local. Les travailleurs d’inférence interdisent les nouvelles connexions réseau par seccomp, y compris les processus du modèle direct. La télémétrie ONNX est désactivée. Le navigateur a besoin du serveur du studio et de la permission de micro pour les appels, jamais d’un compte de fournisseur vocal. Le port d’inférence est interne. L’isolation des modèles ne remplace ni une passerelle HTTPS avec authentification, ni la configuration d’un pare-feu.

## Reconnaissance

Le lanceur et Compose activent `WHISPER_FR_SMALL=1`. Whisper Small multilingue Q5_1 est réservé aux transcriptions finales françaises explicites de 1,6 à 8 s, silences compris. Le contexte est de 192 jusqu’à 3,4 s, puis 256 jusqu’à 4,45 s et 512 au-delà. La décision repose sur la durée audio, jamais sur une réponse attendue. Les autres entrées, y compris la détection automatique de la langue, les résultats partiels et les segments longs, utilisent Base. `WHISPER_ADAPT=1` réduit le contexte anglais à 256 pour les entrées courtes admissibles. Les segments français très courts gardent le contexte complet de Base en l’absence du second décodeur. Le chinois garde le contexte de référence. Une boucle pathologique de huit répétitions d’au moins deux caractères est rejetée. Elle peut aussi supprimer une répétition volontaire. Les changements de langue ont été évalués entre les tours.

Pour comparer les anciens réglages, lancer les processus avec `WHISPER_FR_SMALL=0 WHISPER_ADAPT=0 WHISPER_AUDIO_CTX=512`. Le contrôle du lanceur standard requiert toujours les poids complets. Pour préparer uniquement une installation réduite, utiliser `scripts.models --base-only` et les services indépendants. Libérer les ressources d’une première installation avant de lancer les bancs qui démarrent les mêmes services. Pour deux comptes simultanés, un processus de modèles partagé suffit. Les travaux natifs d’une même catégorie sont sérialisés.

## Réduction des délais

`MODEL_WARMUP=1` charge les moteurs et lance une inférence avant ouverture du service. `VOICE_WARM_CONTROLS=1` génère au démarrage une petite liste fermée de salutations et de confirmations de contact pour les voix neutres par défaut. Aucune phrase enregistrée par un utilisateur n’entre dans cette liste. Le cache dynamique reste lié à la session. Le moteur de dialogue peut réutiliser seulement le début d’une consigne système intégrée. La transcription anticipée reste sans sortie avant confirmation de la fin de tour. Le SDK fournit le signal mesuré dans le graphe audio. Il ne prouve pas l’audibilité d’un haut-parleur.

## Accélération

Le réglage `VOICE_DEVICE=cpu` emploie trois fils configurables par moteur. La commande `python -m scripts.device` vérifie les composants et les options du système local. L’API interne `/health` distingue le matériel demandé des modèles chargés. Pour la réception, compléter la sonde par une inférence puis une trace audio de bout en bout.

| Valeur | Calcul visé | Condition |
|---|---|---|
| `cpu` | Voix et dialogue CPU | Configuration livrée et testée |
| `cuda-llm` | Déport des couches de Qwen | Liaison llama.cpp avec CUDA, pilote et carte disponibles |
| `cuda-tts` | Kokoro sur ONNX CUDA | Environnement séparé avec ONNX Runtime GPU compatible, prise en charge du graphe INT8 |
| `cuda` | Les deux | Doit satisfaire les deux configurations |

Whisper et le prototype anglais direct restent sur CPU. Les variantes GPU sont des options du lanceur Linux. Le conteneur livré est CPU. Avec les dépendances CPU seules, le précontrôle GPU échoue explicitement. Les options n’installent aucun pilote, ne réservent aucune machine et n’entraînent aucun frais. La disponibilité d’un fournisseur ne prouve ni le placement effectif des calculs ni leur performance. Mesurer l’occupation réelle de la carte, le rendu et la qualité sur une machine physique avant d’activer un profil accéléré.

Le [mode anglais direct](direct.md) possède son propre paquet de fichiers et n’est pas chargé dans le conteneur standard. Son essai fonctionnel à travers le studio se lance avec `VOICE_DIRECT_DIR=/chemin python -m scripts.direct_call`, après arrêt des autres services et préparation de Chromium. Ce test utilise une entrée synthétique locale et désactive la cascade texte.
