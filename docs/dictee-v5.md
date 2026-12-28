# Dictée V5 · « du pont » ou « Dupont » ?

Le même signal audio donne « prépare la commande Dupont. » dans le compte qui a activé la correction et « prépare la commande du pont. » dans l’autre compte. Pendant l’essai, « Nous passons près du pont. » reste inchangé. Le retour arrière rétablit la transcription de départ sur le premier compte.

[Trace des 13 dictées synthétiques](v5/dictee.json) · [Script reproductible](../scripts/learning_demo.py)

## Conditions du test

Le banc du 28 décembre 2026 utilise deux comptes de test, le même compagnon et deux voix françaises locales. Siwis et Amélie lisent trois textes prédéfinis. Le programme convertit les WAV en PCM16 mono à 16 kHz, ajoute 120 ms avant la parole et une seconde de silence à la fin, puis envoie des trames WebSocket de 20 ms en temps réel. Il réutilise les mêmes octets pour les répétitions. Les empreintes SHA-256 du PCM figurent dans la trace.

La détection de parole, Whisper small Q5_1 à trois fils, l’API du studio, les WebSockets, les deux bases SQLite temporaires, la synthèse initiale et le traitement des corrections fonctionnent localement. Un script joue le rôle du testeur pour les trois retours, la validation, l’application et le retour arrière. Le script ne sollicite aucun modèle de dialogue et n’envoie aucune commande commerciale. Aucun microphone ni haut-parleur physique n’a servi.

## Ce qui a été vérifié

| Étape | Observation |
|---|---|
| Consentement | La première dictée avec autorisation vocale seule a produit un brouillon sans identifiant d’apprentissage ni observation. Les deux comptes ont ensuite activé l’apprentissage séparément. |
| Collecte | Trois tours de dictée ont reçu la même correction contrôlée. La proposition affichait trois preuves. |
| Décision | Valider seul laisse « du pont » dans le brouillon suivant. Il faut appliquer la règle pour ouvrir l’essai. |
| Persistance | Le serveur WebSocket a été arrêté puis recréé avec les mêmes bases. L’essai a survécu. Le processus d’inférence est resté actif. |
| Isolation | A et B ont traité en parallèle le même signal de Siwis. Seul A a bénéficié de la correction. |
| Cas inédit | Amélie a dicté « Cinq cents boîtes rigides avec dorure pour Dupont. ». B a reçu « 500 boîtes rigides avec dorure pour du pont. » et A « 500 boîtes rigides avec dorure pour Dupont. ». Le nombre et la description sont inchangés. |
| Retour arrière | Après annulation manuelle, A a de nouveau obtenu « prépare la commande du pont. » sur le signal initial. |
| Effacement | Le profil A a perdu consentement, historique d’apprentissage et propositions. Les deux observations de B sont restées accessibles à B. |

Le banc a recherché des fragments des phrases de test dans les lignes des deux fichiers SQLite avant effacement. Aucun fragment recherché n’a été retrouvé. Cette vérification porte uniquement sur les lignes courantes de ces fichiers. La trace de recette contient les phrases artificielles pour permettre la comparaison. Elle ne contient ni clé, ni ticket, ni identifiant aléatoire de session.

## Interprétation

Les quatre dictées de référence du compte A reproduisent l’erreur, y compris celle effectuée après la validation et avant l’application. Les trois dictées sur le même signal après application donnent toutes « Dupont ». Le compteur de corrections passe de trois retours scriptés sur quatre tours à zéro sur trois tours. La vérification utile est la comparaison directe des brouillons au texte cible. Le seul compteur de retours ne suffirait pas à prouver la qualité.

Le temps moyen de transcription depuis la détection de fin de parole atteint 733,0 ms avant application et 810,4 ms pendant l’essai sur ces répétitions. La pause de fin de 500 ms précède cette mesure. Le premier tour de l’essai s’exécute en parallèle avec B, qui attend 1 479 ms pour sa transcription. Les autres contrôles de contexte et le retour arrière ont lieu après ce relevé. La charge et le petit nombre d’essais empêchent d’attribuer l’écart à la règle.

Whisper ne change pas de poids. L’application corrige le résultat final dans un contexte prédéfini. Le test porte sur un nom, deux voix synthétiques et un contre-exemple. Les retours sont scénarisés et aucune satisfaction humaine n’a été mesurée. Il reste à tester des locuteurs, accents et bruits réels et d’autres noms de clients. Les résultats ne prouvent aucun gain général de reconnaissance ni de vitesse de réponse en appel.

## Reproduire

Après l’[installation locale](../README.md), installer les modèles et le pack Pico. Utiliser Python sans option d’optimisation et un nouveau nom de fichier de sortie à chaque essai.

```sh
python -m scripts.models
python -m scripts.kitten_fr --pack pico
python -m scripts.learning_demo --out essai-synthetique/dictee-v5.json
```

Le traitement choisit un port local temporaire pour le studio et le port 8769 pour les modèles. L’option `--port` change celui des modèles. Les deux bases sont détruites à la fermeture du banc. Si la reconnaissance ne reproduit plus l’homophonie attendue, les assertions interrompent l’essai. Le banc ne fabrique pas une erreur pour faire passer le test.
