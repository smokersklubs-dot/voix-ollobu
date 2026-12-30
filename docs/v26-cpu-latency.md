# V26 — candidat CPU, non qualifié

Le précédent essai V24 partiel n'a pas établi 95 %. Le démarrage de LFM2.5
dispose désormais du budget V24 de 90 s; le superviseur Chromium V26
attend au plus 240 s avant les mesures. Les limites des appels restent inchangées.

V26 est opt-in: Whisper Tiny multilingue (empreinte vérifiée), confiance
renforcée avant le brouillon, repli Small existant, aucun changement de
réponse sémantique ou de définition de la latence. Pour MiniCPM5 Q4 et
LFM2.5 Q4, préremplissage 256/128 au lieu de 64/64 tokens, contexte 1024
avec promotion existante à 4096. Le budget RAM augmente: vérifier sur VPS.
Tiny peut être plus rapide mais moins précis; seule la revue réelle tranche.

Dans le checkout dédié non-root, après validation du runtime et de la
capacité du VPS, sans service de production ni port publié:

    bash scripts/qualify_vps_voice_models.sh prepare-v26 /chemin/lab
    bash scripts/qualify_vps_voice_models.sh pair-v26 /chemin/lab 3,3,2

75 tours par modèle, mêmes enregistrements (16+9, trois passes).
Le rapport exige la preuve CPU, l'empreinte Tiny, les modèles exacts et
les réglages V26. Aucun score sans revue sémantique complète. Un candidat
retenu est ensuite qualifié indépendamment sur 150 tours (confirm-v26).
Pour 150 essais, le seuil est 143 réponses utiles strictement sous 800 ms.
Aucun résultat matériel V26 n'est revendiqué ici.
