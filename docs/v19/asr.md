# V19 · Deuxième écoute des demandes courtes en français

Le réglage expérimental `VOICE_V19_ASR=1` vise les appels français en mode local à faible latence. Pour revenir au comportement antérieur, retirer la variable et redémarrer le service des modèles. Les dictées, transcriptions provisoires, autres langues et glossaires actifs gardent leur réglage. Le moteur ne remplace aucun mot et ne déduit aucune autorisation d’action d’un score de transcription.

## Décision de relire

Le décodeur Whisper base conserve son seuil habituel de 0,74 en moyenne avec un minimum de 0,105. Le réglage ajoute un cas où une moyenne un peu plus faible peut suffire. Les conditions suivantes doivent alors toutes être réunies.

- Le signal contient au plus 40 960 échantillons, soit 2,56 s à 16 kHz.
- Le texte comporte au moins quatre mots séparés par des espaces et contenant une lettre. Il ne contient aucun chiffre. Les quantités écrites en toutes lettres peuvent encore passer ce filtre.
- Au moins quatre scores de jetons sont disponibles. La moyenne atteint 0,68 et aucun score ne descend sous 0,35.
- Les contrôles existants de réponse vide, répétition et bruit sont satisfaits.

Lorsque la première lecture ne suffit pas, le décodeur français small, si activé avec `WHISPER_FR_SMALL=1`, dispose de 160 positions de contexte sur les signaux courts. La variante historique descendait à 128 jusqu’à 33 600 échantillons. Le mécanisme de reprise sur résultat vide ou artefact de décodage reste inchangé. L’augmentation de la fenêtre peut allonger certains seconds passages. Ces scores du décodeur sont des indices, sans calibration de la probabilité d’erreur.

## Essai exploratoire sur CPU

Les 25 WAV français synthétiques des deux séries V18 ont été convertis en PCM mono 16 kHz par FFmpeg. Pour ce diagnostic isolé, 500 ms de silence ont été ajoutées avant le signal et 1 s après. Le dernier événement `prepare` de `Endpoint(early=True)` avec `accelerate=True` alimente successivement les vrais décodeurs base et small quantifié Q5_1. Chaque décodage a utilisé six threads, une température nulle, aucun texte d’amorce et un contexte de 160 jusqu’à 40 960 échantillons ou 224 au-delà. Les scores et résultats de cette comparaison dépendent de la conversion audio et de l’ordre des décodages.

| Exemple d’entrée | Moyenne base | Minimum | Suite avec l’option |
|---|---:|---:|---|
| Demande du sens de « fragile » | 0,694 | 0,356 | Conservation de « le mot fragile ». Sur ce même signal, small a produit « le monfragile » |
| Traduction de « bonjour » | 0,726 | 0,367 | La première transcription est retenue |
| Demande d’explication scientifique | 0,727 | 0,443 | Seconde lecture, le premier texte n’a que trois mots et contient « photo-centèse » |
| Demande d’un plat local | 0,689 | 0,359 | Seconde lecture pour trois mots. Sur ce signal, small a rendu « un plat typique » |
| Multiplication en chiffres | 0,729 | 0,397 | Seconde lecture conservée |

Les valeurs du tableau sont arrondies. Sur ce passage, les nouvelles conditions permettent de conserver deux transcriptions de plus parmi les 25 lectures de base. Des erreurs persistent, notamment sur la question du bébé chat, celle du code-barres et la confusion entre « cite » et « c’est ». Les autres essais, avec changement de débit ou ajout d’un texte d’amorce, ont aussi produit des erreurs ou des répétitions. Ces transformations ont été écartées.

Cette exploration a servi à choisir les seuils sur une petite série connue. Elle ne permet pas de prédire une amélioration sur des voix humaines inédites. Les chiffres de délai et de réponse utile doivent provenir du trajet complet dans Chromium, puis de téléphones physiques. Pour contrôler le routage indépendamment des poids, lancer `python -W error -m unittest tests.test_v19_asr tests.test_refinement`.
