# V27 — candidat CPU compact LFM2.5 350M (expérimental)

Le VPS ne doit pas dépendre du PC ni d'une RTX pour les réponses vocales.
Les latences V24 partielles étaient encore élevées, notamment au premier
token. V26 (MiniCPM5 2B Q4 + LFM2.5 2.6B Q4, 150 tours) reste indépendant,
sans modification de son plan épinglé, ni abandon des échecs précédents.

V27 ajoute un seul candidat explicite, LFM2.5-350M Q4_K_M officiel :
229312224 octets (contre 1674455040 pour LFM2.5-2.6B Q4), SHA-256
7e6f72643caafc9a68256686638c4d7916f2cec76d1df478d4c3ddcd95a6aed4.
Sources officielles : [poids](https://huggingface.co/LiquidAI/LFM2.5-350M-GGUF/raw/main/LFM2.5-350M-Q4_K_M.gguf),
[configuration](https://huggingface.co/LiquidAI/LFM2.5-350M/raw/main/config.json),
[gabarit conversationnel](https://huggingface.co/LiquidAI/LFM2.5-350M/blob/main/chat_template.jinja).
Le modèle est textuel, multilingue et emploie la variante ChatML sans
ouverture de réflexion au début de la génération. Le nettoyeur de
marqueurs et la réinitialisation LFM entre appels sont conservés.
Les 16 blocs + sortie sont vérifiés dans la provenance native.
Le débit de l'éditeur n'est pas une mesure de Contabo. La qualité
conversationnelle d'un modèle 350M peut être inférieure; aucune substitution
en production, aucun résultat de performance revendiqué.

Dans le laboratoire isolé non-root avec runtime 0.3.38 déjà installé,
et seulement quand aucune campagne vocale ne tourne et que les ressources
CPU, RAM et disque sont disponibles :

    bash scripts/qualify_vps_voice_models.sh prepare-edge /chemin/lab
    bash scripts/qualify_vps_voice_models.sh pilot-edge /chemin/lab 3,3,2

Pilote : 25 tours réels (16+9, deux corpus identiques au protocole précédent),
Whisper Tiny vérifié, aucun raccourci de réponses, Chromium et preuve CPU.
La revue sémantique est obligatoire. Le score du pilote ne peut jamais
valider la campagne de 150 tours, même avec 25/25 sous 800 ms.
Si les résultats justifient un nouveau candidat, après revue :

    bash scripts/qualify_vps_voice_models.sh confirm-v26 /chemin/lab 3,3,2 lfm2.5:350m-q4

Il faut 143/150 réponses utiles en moins de 800 ms sur le nouveau banc
indépendant. Aucun test physique, téléchargement de poids ni mesure réelle
n'est effectué par les tests unitaires.
