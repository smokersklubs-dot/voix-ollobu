# VOIX-18 · Visèmes français sur le rendu audio

Le studio utilise maintenant les durées prédites par KittenTTS 2 pour les packs français Pico, Nano et Mini. L'énergie réellement calculée par le processeur Web Audio commande l'ouverture de la bouche. Les phonèmes et les formes de lèvres restent des **estimations**. Le navigateur ne prouve ni l'émission du son par le haut-parleur ni la synchronisation physique des lèvres.

## Du modèle au compagnon

1. Chaque trame de durée couvre 600 échantillons à 24 kHz. Le moteur vérifie la somme contre la sortie ONNX brute, enlève les balises, rattache les marques nasales et tient compte des échantillons retirés au montage.
2. Sur chaque segment, une corrélation entre énergie RMS et sonorité attendue recherche un décalage global dans une fenêtre de ±150 ms, par pas de 5 ms. Le moteur garde le repère initial si le gain est faible ou le maximum en bord de fenêtre.
3. Le service local négocie `X-Ollobu-Alignment: kitten-v1` pour Kitten et le flux interne `application/vnd.ollobu.kitten-v1`. Chaque proposition transporte sa taille et ses repères avant le PCM. Le protocole public WAV/PCM habituel reste disponible. Un ancien serveur PCM fonctionne avec l'énergie seule.
4. Le serveur découpe les intervalles en même temps que les WAV. Sur le WebSocket, chaque entrée prédite de `phonemes` porte `phoneme`, `startMs`, `endMs` et `predicted: true`, relativement à son fragment. Une syllabe qui traverse une frontière peut produire plusieurs repères. Une transformation qui modifie la durée désactive cette piste.
5. Le SDK rejette les pistes incohérentes et suit le curseur du bloc rendu. Il expose `level.predictedPhone` et un événement `phoneme` marqué `predicted`. L'animation respecte les pauses, se ferme au silence et annule les repères à l'interruption. Les visèmes acoustiques fournis par l'hôte gardent la priorité. En l'absence de repère exploitable, seule l'énergie module la bouche.

## Intégration dans Ollobu

Le studio interpole la largeur des lèvres (`frame.lipWidth`) sur l'horloge audio. Dans Ollobu, choisir `allowPredictedVisemes: true` dans les options de `createOllobuPose` pour autoriser une pose estimée sur un personnage connu avec un jeu de formes validé. La pose conserve `predicted: true`. Par défaut, sous verrouillage de l'hôte ou en mouvement réduit, cette option n'active aucune pose estimée. Le canal natif des visèmes reçoit uniquement les formes acoustiques validées.

## Contrôles sur CPU Linux

[Mesures brutes sans audio ni transcription](visemes.json)

- Sur 15 voix françaises et deux débits, les 30 synthèses de la même phrase ont produit des intervalles ordonnés et bornés par le PCM. L'ajustement calculé varie de −80 à −30 ms. Il déplace les repères et ne mesure aucune réduction de la latence de réponse.
- Sous Chromium 158, Amélie et Théo ont chacune rendu les 13 fragments de la question. Le pilote a produit sept formes distinctes par voix, sur 61 et 55 événements de niveau avec prédiction. Lors de deux autres lectures interrompues, la bouche s'est refermée et aucune pose tardive n'est revenue dans les 350 ms de contrôle.
- Ces tests ne mesurent pas l'erreur par rapport à une annotation phonétique humaine. Une évaluation perceptive et une vérification audio/vidéo sur les téléphones restent nécessaires.

## Reproduire

Depuis la racine du dépôt, avec l'environnement du projet, les trois packs installés, Playwright et Chromium disponibles, définir `CHROMIUM_PATH` si le navigateur est externe. Le contrôle des graphes désactive le réseau du processus via le mécanisme d'isolation Linux du projet.

```bash
python -W error -m unittest tests.test_alignment tests.test_kitten tests.test_tts
node --test tests/sdk-{audio,client,driver,emotions,alignment}.mjs
VOICE_KITTEN_FR=all python -m tests.check_kitten_alignment
MODEL_THREADS=1 python -m tests.browser_expression
```
