# VOIX-16 · Intonation française

Le mode expressif ajuste la hauteur et le niveau des sons voisés de la voix choisie. Le modèle KittenTTS 2 et les profils Amélie et Théo restent inchangés. Les [conditions d’utilisation des voix](../kitten-fr.md) restent applicables. Aucun clonage ni enregistrement de client n’a servi à cet essai.

## Ce que l’on entend

L’écoute comparative des **16 extraits synthétiques** fait ressortir l’attaque de « Bravo » chez Théo, la fin de la question chez Amélie et le relâchement sur « tranquillement » dans les deux voix. Certaines voyelles graves et tenues gardent une texture synthétique. La question de Théo reste discrète. Ces constats d’écoute interne demandent encore une évaluation humaine à l’aveugle et des essais sur haut-parleurs et casques.

| Passage | Amélie V6 → V7 | Théo V6 → V7 |
| --- | ---: | ---: |
| Félicitation, début | 164,2 → 160,6 Hz | 128,1 → 133,0 Hz |
| Réconfort, fin | 144,0 → 134,6 Hz | 88,2 → 82,4 Hz |
| Question, fin | 161,1 → 172,0 Hz | 113,4 → 110,9 Hz |
| Hésitation, pause intérieure la plus longue | 382,4 → 382,4 ms | 384,4 → 384,4 ms |

Les valeurs en hertz sont des estimations de la fréquence fondamentale médiane sur les 12 premières ou dernières trames jugées périodiques, parfois discontinues. Leur évolution varie selon la voix. Ces chiffres décrivent le signal et ne mesurent ni la préférence d’un auditeur ni sa perception de l’émotion. La pause correspond à la durée intérieure sous le seuil de 104 en PCM signé 16 bits.

## Méthode et contrôles

Le banc utilise KittenTTS 2 Pico local sur CPU, un fil de calcul, quatre textes français et deux voix. Pour chaque paire, le banc réinjecte la même sortie neuronale avant traitement. Il vérifie l’égalité des empreintes SHA-256 de chaque source entre les deux parcours. Le premier reproduit le contour V6 sur le flux PCM. Le second négocie le rendu V7 dans le service d’inférence. Les huit paires ont produit 16 WAV mono à 24 kHz. Une nouvelle synthèse peut varier légèrement entre exécutions.

- Les [mesures par WAV](intonation.json) montrent zéro échantillon à la limite du PCM. La plus forte crête atteint −4,88 dBFS en V6 et −4,93 dBFS en V7.
- La correction de hauteur V7 conserve **539 579 échantillons sur 539 579**, vérifiés séparément sur les dix segments neuronaux. La V6 changeait localement la vitesse, les durées finales des deux versions peuvent donc différer.
- Les WAV V7 transportent 310 repères prédits, fragments compris. La [synchronisation labiale](visemes.md) continue à suivre le rendu audio. Un repère prédit reste une approximation.
- Les résultats portent sur la synthèse. Le délai de première réponse en conversation et la sortie physique du téléphone demandent des mesures distinctes.

## Traitement et compatibilité

Le serveur de synthèse demande les durées Kitten et transmet le style dans l’en-tête interne `X-Ollobu-Contour`. Le moteur local confirme par `pitch-v1`. Sans confirmation, le traitement historique reste utilisable. Le client ne superpose jamais les deux contours. Le mode `neutral` évite l’analyse et la conversion de hauteur.

Le moteur estime la périodicité sur 40 ms tous les 10 ms. Selon l’intention du texte, il infléchit la hauteur et le niveau de chaque zone suffisamment périodique en interpolant deux cycles voisins. Il réduit l’effet si la hauteur devient instable. Une transition de 5 ms protège les pauses numériques intérieures longues d’au moins 40 ms. Le traitement s’exécute dans le même fil de calcul que la synthèse, avant découpage en paquets. Un écart de longueur empêche l’émission de repères désalignés.

Le moteur laisse le PCM intact pour les segments de moins de 200 ms, de plus de 12 secondes ou contenant moins de huit trames exploitables. Les styles `calm`, `warm` et `lively` donnent une courbe de fond quand le texte ne signale ni question, ni réconfort, ni félicitation. La respiration et les pauses restent gérées par le moteur existant.

## Reproduire localement

Avec l’environnement du projet activé et le [pack Pico](../kitten-fr.md) installé, lancer depuis la racine du dépôt.

```bash
python -W error -m unittest tests.test_intonation tests.test_expression
sortie="$(mktemp -d)/ecoute"
MODEL_THREADS=1 python -m scripts.compare_intonation "$sortie"
python -m tests.browser_listening "$sortie/Ollobu-Ecoute-PR4.html"
```

Le script démarre le modèle sur la boucle locale et crée un répertoire privé avec les 16 WAV, le rapport et le fichier autonome `Ollobu-Ecoute-PR4.html`. Ouvrir ce dernier dans un navigateur. Le mode à l’aveugle mélange les versions. Un vote devient disponible après lecture intégrale des deux extraits. Les votes restent en mémoire et peuvent être exportés localement en JSON. Le fichier ne demande aucun accès au micro.

La dernière commande facultative utilise Playwright et Chromium pour vérifier le démarrage des 16 fichiers, l’arrêt mutuel, la lecture complète d’une paire, le mode à l’aveugle et l’export puis l’effacement d’un vote. L’essai a réussi dans Chromium sans écran en local. La page s’adapte aux largeurs testées de 320, 390 et 1 024 pixels.

Le banc historique `scripts.compare_emotions` reste disponible pour la comparaison V5/V6.
