# VOIX-16 · Les questions de Théo

Dans « Tu veux que je te montre les deux versions ? », Théo baissait la voix après le son « s ». Le contour V8 suit la dernière voyelle assez longtemps pour relever la fin de la question. À l’écoute comparative des WAV, la différence ressort aussi sur « matin » et « message ». Le timbre reste synthétique sur certaines voyelles tenues. Aucune préférence humaine ne peut encore être déduite de cet essai.

## Résultat sur quatre questions françaises

Chaque paire part de la même synthèse locale KittenTTS 2 Pico. Le tableau donne la fréquence fondamentale médiane estimée dans la dernière fenêtre commune, puis la durée du WAV de Théo, pause comprise. Les deux versions gardent la même durée dans les huit paires.

| Passage | Style | Théo V7 → V8 | Durée | Amélie V7 → V8 |
| --- | --- | ---: | ---: | ---: |
| les deux versions | chaleureux | 97,5 → 107,8 Hz | 2 182,8 ms | 179,4 → 179,4 Hz |
| On reprend | chaleureux | 138,8 → 138,8 Hz | 850,8 ms | 256,1 → 256,1 Hz |
| demain matin | calme | 98,3 → 108,2 Hz | 2 942,6 ms | 189,9 → 189,9 Hz |
| le message | enjoué | 91,9 → 108,4 Hz | 1 604,0 ms | 182,3 → 182,3 Hz |

Sur « demain matin », la mesure passe de 101,2 à 98,3 Hz entre deux groupes de trames en V7 et de 98,7 à 108,2 Hz en V8. Sur « message », elle passe de 107,3 à 91,9 Hz puis de 99,6 à 108,4 Hz. La première fenêtre des « deux versions » comporte trop peu de trames communes fiables pour donner une pente. Les quatre paires d’Amélie et la courte « On reprend ? » de Théo restent identiques octet pour octet. Ce sont des témoins.

## Traitement et limites

- La correction cible les questions non neutres avec une hauteur médiane inférieure à 150 Hz. Le moteur réexamine uniquement la fin du signal sur une copie filtrée. Il vérifie la périodicité locale pour éviter de modifier les bruits de consonne.
- Sur la dernière zone voisée, le moteur compense progressivement une chute de hauteur, avec une correction plafonnée à 4,5 demi-tons. Il conserve le contour précédent si la zone offre moins de six trames fiables. Il protège aussi les silences numériques de 40 ms ou plus autour de la correction.
- Le test a utilisé huit sorties neuronales françaises synthétiques et 16 WAV mono à 24 kHz. Les deux parcours ont conservé les 347 405 échantillons de voix avant ajout des pauses. La crête maximale a atteint −6,96 dBFS. Les 154 repères fournis par le modèle restent des prédictions. Un test du service vérifie la transmission de repères inchangés sur un signal contrôlé.
- Les fenêtres de mesure contiennent cinq centres de trames, espacés de 10 ms. Les deux groupes sont décalés de 70 ms. Après filtrage d’analyse, il faut au moins deux trames suffisamment périodiques aux mêmes instants dans la source et les deux rendus. Le fichier `questions.json` indique les instants retenus. Cette méthode diffère du calcul sur les douze dernières trames du [rapport V7](../v7/emotions.md).
- Ces essais portent sur le son synthétisé. La latence en conversation libre, le décalage entre le son et les lèvres sur écran et l’appréciation sur téléphone physique demandent des essais distincts.

## Reproduire et écouter hors ligne

Avec l’environnement du projet et le [pack Pico](../kitten-fr.md) installés, lancer depuis la racine du dépôt.

```bash
python -W error -m unittest tests.test_intonation tests.test_expression
sortie="$(mktemp -d)/ecoute"
MODEL_THREADS=1 python -m scripts.compare_questions "$sortie"
python -m tests.browser_listening "$sortie/Ollobu-Ecoute-V8.html"
```

Le script de comparaison désactive uniquement la correction finale pour reproduire le contour V7. Sur les huit sources capturées, ces rendus ont été comparés au code V7 d’origine et sont identiques. Une nouvelle synthèse peut varier légèrement. Le répertoire de sortie contient les 16 WAV, les mesures JSON et le comparateur HTML autonome. Le mode à l’aveugle mélange les versions. Les votes sont exportables après écoute et restent locaux.

Les 14 tests d’intonation et d’expression ont réussi. La dernière commande, facultative, utilise Playwright et Chromium. Sur les pages V7 et V8, le test local a vérifié le démarrage des 16 extraits, l’arrêt mutuel, la lecture complète d’une paire, le mode à l’aveugle, le vote et son export puis son effacement. Les largeurs testées sont 320, 390 et 1 024 pixels.
