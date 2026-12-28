# VOIX-16 et VOIX-18 · Intonation et mouvement

## Essai du 28 décembre 2026

À l’écoute des seize fichiers synthétiques, la différence la plus nette est la pause après « Je comprends ». Le « Bravo » de Théo démarre avec un accent plus marqué. Sur Amélie, la question remonte un peu en fin de phrase. Le réconfort change peu à l’oreille, avec un souffle très discret. Les deux voix gardent une diction assez régulière. Ces observations d’écoute logicielle restent à vérifier auprès d’auditeurs francophones en aveugle.

Les durées ci-dessous représentent le son produit, pauses comprises. Elles ne mesurent pas la latence de l’appel.

| Intention | Amélie V5 | Amélie V6 | Théo V5 | Théo V6 |
|---|---:|---:|---:|---:|
| Féliciter | 2 074,9 ms | 2 015,5 ms | 2 120,2 ms | 2 060,5 ms |
| Rassurer | 4 706,8 ms | 4 743,7 ms | 4 673,5 ms | 4 710,5 ms |
| Questionner | 2 148,5 ms | 2 124,5 ms | 2 190,1 ms | 2 164,0 ms |
| Hésiter | 2 582,2 ms | 2 700,8 ms | 2 811,8 ms | 2 976,1 ms |

Les [mesures par fichier](emotions.json) donnent les empreintes des WAV, les niveaux et les durées. Le banc a utilisé KittenTTS 2 Pico en français, sur CPU, avec un fil de calcul. Les deux profils, Amélie et Théo, utilisent deux vecteurs distincts du même modèle. Les références et les conditions du modèle figurent dans [Kitten FR](../kitten-fr.md). Aucun clonage ni enregistrement de client.

Pour les trois premières intentions, les règles V5 et V6 reçoivent exactement les mêmes échantillons de la voix neuronale, à la même vitesse. Les six paires ont la même empreinte du PCM source et le même instant de premier signal au seuil de 104 unités sur 32 768. La V5 utilise les réglages antérieurs de `ConversationDelivery` reproduits dans le banc. La V6 passe par `synthesize`. L'hésitation impose deux demandes de synthèse en V6. La comparaison porte alors sur le même texte et la même voix, avec des formes d'onde sources différentes.

Sur « Je comprends… On fait une petite pause. », le plus long intervalle intérieur sous ce seuil passe de 176,2 à 382,3 ms chez Amélie et de 132,6 à 385,1 ms chez Théo. La crête la plus élevée des seize extraits est de −4,77 dBFS. Aucun échantillon à la limite du PCM signé 16 bits.

## Réglages et limites

- Le flux neuronal français conserve le premier bloc de 50 ms. La courbe de vitesse et de niveau démarre au premier signal au-dessus du seuil, au plus tôt à 50 ms. Une horloge fractionnaire relie les paquets sans lecture anticipée. Le débit commandé reste entre 0,7 et 1,4. Ce rééchantillonnage léger déplace aussi les formants. Il peut modifier le timbre et atténuer certaines fréquences aiguës.
- Les styles `warm`, `calm` et `lively` modulent l’attaque. Une question reçoit une inflexion progressive. En neutre, seules les intentions de félicitation et de réconfort activent la courbe. L’analyse se limite aux indices contenus dans le texte de la réponse. La courbe de question culmine vers deux secondes et peut donc tomber avant ou après la dernière syllabe.
- La première ellipse écrite, suivie d’une espace entre deux groupes contenant des lettres, déclenche une pause minimale. Le moteur déduit le silence final du premier groupe et n’ajoute aucun mot. Il garde le même fournisseur, un seul budget PCM et la possibilité d’annuler avant le second groupe.
- Le souffle de 135 ms utilise du bruit filtré avec une attaque brève et une extinction progressive. Il requiert `VOICE_BREATH=1`, une phrase admissible en style chaleureux ou calme, au moins quatre secondes de signal traité et moins de 145 ms de silence terminal. Il est désactivé par défaut et activé pour ce banc.

## Rendu du compagnon

Le pilote existant expose dans `onFrame` les champs supplémentaires `gesture`, `accent`, `smile` et `browLift`. L’indication de jeu provient de la phrase de l’assistant lors du premier `rendered`. Le pilote ne conserve aucun texte. Les trois intensités, entre 0 et 1, modulent une expression visuelle, sans attribuer une émotion à l’utilisateur.

L'accent suit la montée d’énergie de sortie et décroît selon le temps Web Audio. Les mouvements liés à la parole exigent un signal rendu. Le regard peut aussi indiquer l’écoute et la réflexion. Une pause locale ferme la bouche immédiatement. La reprise requiert le bon fragment puis un nouveau niveau. Une interruption invalide le tour. Les pistes acoustiques vérifiées priment sur les indices phonétiques. Sans piste, Kitten anime la bouche par énergie, sans inventer de visème. Les personnages et leurs priorités restent gérés par Ollobu.

[Traces Chromium](rendu-compagnons.json) · Les deux questions Kitten ont rendu et acquitté 13 blocs sur 13 chacune. Pour chaque félicitation, le test interrompt la préécoute après neuf images de bouche ouverte et vérifie la fermeture immédiate puis l’absence de réouverture pendant 350 ms après confirmation. Le second scénario utilise une transcription simulée, eSpeak en appel et Flite en aperçu. Ces tests vérifient le rendu logiciel. Le décalage acoustique réel, le Bluetooth et la synchronisation sur téléphone physique restent à qualifier.

## Reproduire

Après l’installation des modèles Pico et des dépendances du dépôt, lancer le service local dans un terminal.

```sh
MODEL_THREADS=1 MODELS_PORT=8780 VOICE_KITTEN_FR=pico python -m engine.inference
```

Dans un autre terminal, choisir un dossier de sortie encore absent. Le test Chromium Kitten crée ses propres services éphémères. Définir `CHROMIUM_PATH` si nécessaire.

```sh
VOICE_KOKORO_URL=http://127.0.0.1:8780 VOICE_KITTEN_FR=pico python -m scripts.compare_emotions essais-pico
python -W error -m unittest tests.test_catalogue tests.test_tts tests.test_expression
node --test tests/sdk-audio.mjs tests/sdk-driver.mjs tests/sdk-emotions.mjs
MODEL_THREADS=1 python -m tests.browser_expression
python -m tests.browser_companion
```

Les 27 tests Python et 33 tests Node ciblés ont réussi. Les deux tests Chromium ont réussi. L’inférence neuronale peut varier entre deux exécutions. Une empreinte identique d’une exécution à l’autre n’est donc pas exigée.
