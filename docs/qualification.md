# Voix-Ollobu · Rapport de qualification du 27 décembre 2026

**Décision proposée : poursuivre les essais privés.** Le studio local tient une conversation en trois langues avec reconnaissance, génération et synthèse réelles. Un second tour peut interrompre le premier. La latence, les essais sur appareils physiques et la validation par des locuteurs restent les principaux obstacles à une livraison commerciale.

Code testé `59b111d40ccb66fe6ba4b9ea3d58f90f402cc385`. Contrats Ollobu lus à la révision `49309ac441f136f1df6e8ee113b522d4697bbbe7`. Les fichiers de ce rapport et les dernières répétitions de mesure sont ajoutés après le commit de code. Aucun changement appliqué au dépôt de l’application.

## 1. Ce qui a tourné

Exécution Linux x86-64, CPU partagé identifié AMD EPYC 9V74, Python 3.12.16, Node 24.24.0, Chromium 141.0.7390.37 sans affichage. Chaque moteur dispose de trois fils de calcul. Le microphone de Chromium reçoit des phrases synthétiques. Le navigateur traite le son avec Web Audio et AudioWorklet. Les processus d’inférence et du studio utilisent les sockets HTTP et WebSocket de la machine locale. Les modèles préchargés sont Whisper.cpp Base multilingue, Qwen3 0.6B Q8 et Kokoro-82M INT8. Les transcriptions provisoires sont actives.

| Contrôles | Résultat | Ce que couvre le résultat |
|---|---:|---|
| [Python](python-tests.txt) | 36/36 | Audio, validation, réseau, deux comptes, quotas, effacement, sauvegarde et restauration, redémarrage, isolations, repli et annulation. Les pannes et réponses tardives sont provoquées par les tests |
| [SDK JavaScript](sdk-tests.txt) | 19/19 | Fréquences de 16 à 96 kHz, rendu, interruption, silence, consentement, micro retiré, changement de périphérique, reconnexion, synchronisation des repères. Certaines interfaces matérielles sont simulées |
| [Passerelles Ollobu](compatibility.txt) | 3/3 | Clients TypeScript d’origine, transport et port mobile simulés, tests avec les modèles locaux et vérification du correctif proposé dans des copies |
| Installation Linux | Validée | Environnement virtuel distinct, vérification des dépendances, initialisation d’un compte temporaire, validation des quatre poids, démarrage du lanceur, HTTP 200 sur `/healthz` et arrêt contrôlé |
| Docker et automatisation | Partiel | Validation de la configuration Compose. Le démon Docker n’était pas disponible. Ni la construction des images ni l’exécution sur GitHub Actions n’ont été vérifiées |

Ces 58 tests ne comptent pas les passages Chromium, les mesures acoustiques logicielles et les essais à deux comptes décrits ci-dessous. Les logs des tests ne contiennent aucun enregistrement personnel.

## 2. Délais observés dans Chromium

Trois séries avec le même code et les mêmes modèles, dont les deux dernières après extraction propre des sources. Les temps sont cumulés, en millisecondes. Chaque colonne présente la médiane de trois essais par langue. Ce nombre de passages ne permet pas de calculer un percentile élevé fiable.

| Langue | Transcription finale | Premier fragment | Première proposition | Premier WAV | Premier signal | Plage du signal |
|---|---:|---:|---:|---:|---:|---:|
| Français | 495 | 895 | 1251 | 2945 | 2960 | 2900–3630 |
| Anglais | 520 | 943 | 1175 | 1959 | 1969 | 1881–2081 |
| Mandarin | 488 | 904 | 1042 | 2278 | 2290 | 2160–2400 |

**Interruption vocale.** Le second signal de parole commence pendant la réponse. La notification d’interruption arrive après 50, 61 et 63 ms, soit 61 ms de médiane. Aucun événement tardif du tour interrompu n’a été observé. Les trois seconds tours sont allés au bout du rendu. Le test utilise deux pistes Web Audio contrôlées. Le délai de vidage d’un casque ou d’une enceinte reste inconnu.

Données brutes du [premier passage](acceptance.json), du [deuxième](repeat-2.json) et du [troisième](repeat-3.json).

Le départ est la décision de fin de tour. Le détecteur attend déjà 500 à 680 ms de silence avant cette décision. Le délai humain complet comprend aussi la capture, le transport et la sortie du matériel. La transcription, le premier fragment de texte, la première proposition et le premier WAV utilisent l’horloge du serveur. Le premier signal utilise uniquement l’horloge du navigateur entre la réception de la fin de tour et la notification du premier échantillon de sortie d’amplitude au moins égale à un pas PCM 16 bits. Ne pas soustraire les horloges entre elles. Le premier bloc rendu peut contenir du silence. Aucun haut-parleur physique n’a été mesuré.

Le navigateur vérifie le refus de micro par politique de permissions, deux préécoutes sans capture, l’arrêt manuel, l’appel, le changement de voix, la persistance du choix et la dictée dans un brouillon modifiable sans envoi au dialogue. Un affichage de 390 pixels de large est contrôlé. Cette vérification ne permet pas de conclure sur Safari iOS.

### Références de comparaison

Le premier banc [à froid](browser.json) et les [premiers passages préchargés](acceptance-first.json) ont servi au réglage du nombre de fils et à la distinction entre bloc rendu et premier signal. Deux autres séries [avant correction du contexte](acceptance-2.json) et [pendant le réglage des hypothèses provisoires](acceptance-3.json) documentent la variabilité. Elles ne sont pas incluses dans les médianes de la version finale.

Sur les neuf signaux identiques du [banc de reconnaissance](asr.json), le temps médian de décodage de Whisper Base est passé de **2 185 ms** avec le contexte complet à **627,5 ms** avec le contexte réduit à 512, soit environ 3,5 fois plus rapide. Le rapport médian entre durée de calcul et durée d’audio est passé de 0,798 à 0,248. Le taux d’erreur est resté de 30 % des mots français, 0 % des mots anglais et 44 % des caractères chinois sur ce petit corpus qui inclut des voix à formants. Tiny a davantage déformé le français et le mandarin. Aucun de ces chiffres ne caractérise une population réelle.

En dehors du banc, une prise française de 1 451 ms avait perdu des mots. Le moteur conserve désormais le contexte complet pour les prises finales inférieures à 1,6 s ou supérieures à 8 s. Les demandes provisoires courtes peuvent encore utiliser le contexte réduit. Le client de transcription d’Ollobu a ensuite obtenu « Bonjour, comment allez-vous ? » en entier sur le même exemple.

## 3. Langue, voix et animation

Le [second corpus](auto.json) alterne neuf phrases générées avec des voix neuronales. La langue a été reconnue 9 fois sur 9. Le français compte une erreur sur 20 mots (« en » pour « un ») et l’anglais aucune sur 18. Le mandarin compte cinq caractères différents sur 25, soit 20 % avec la notation brute. Les cinq écarts correspondent ici aux graphies traditionnelles et simplifiées. Le calcul ne les fusionne pas. Il manque des prises avec accents, noms propres, chiffres, hésitations, bruit et alternance de langues à l’intérieur d’une phrase.

Les [30 synthèses de référence](tts.json) et les [observations d’écoute](voix.md) distinguent la rapidité des voix à formants et le rendu plus naturel des voix neuronales. Siwis articule clairement avec une fin de question peu marquée. Michael est sensiblement plus grave que Heart. Les essais mandarin incluent Xiaobei et Yunxi. Le fichier d’écoute joint présente dans l’ordre Siwis, Heart, Michael, Xiaobei et Yunxi. Aucune voix personnelle clonée. L’écoute logicielle est qualitative et ne constitue pas un test à l’aveugle de locuteurs natifs.

Le synthétiseur neuronal produit le premier groupe de mots avant de transmettre le PCM. Le premier délai dépend donc de sa longueur. Les styles ajustent le rythme et la ponctuation. La reproduction d’émotions complexes reste à évaluer. Les repères phonétiques eSpeak peuvent piloter la bouche. Avec Kokoro seul, l’animation s’appuie sur l’énergie mesurée et le temps de rendu. Des visèmes acoustiques sont acceptés si fournis. Le regard et l’expression finale restent à vérifier sur les personnages d’Ollobu.

## 4. Continuité et exposition des données

Le [test à deux comptes](duplex.json) injecte des blocs de 100 ms avec une cadence simulée de 50, 140, 80 puis 130 ms et des crédits différés de 75 ms. Les deux comptes conservent chacun leur voix et leur propre transcription. L’un reçoit 10 blocs, l’autre 12. Après coupure forcée, chacun se reconnecte avec un ticket neuf. Les crédits sont simulés dans cet essai. Les blocs audio passés ne sont pas rejoués. L’historique de raisonnement du modèle local n’est pas garanti après déconnexion. Une panne de production prolongée, une perte de paquets sur réseau cellulaire et une charge de longue durée restent à tester.

Le repli vers une autre voix est annoncé avant le premier son. Si le flux échoue après le début du son, le tour est interrompu pour éviter de répéter la phrase. La vérification inclut des fournisseurs de test volontairement défaillants. La relève transparente d’un générateur de dialogue en cours de réponse reste hors du périmètre validé.

Une première tentative de test a été bloquée en raison d’un risque de télémétrie ONNX. Les événements de télémétrie ont été désactivés et les fils d’inférence Linux refusent les créations de sockets et connexions par seccomp. Le test d’isolation vérifie ce refus. L’API interne des modèles exige un réseau privé. Les quotas de session et leurs compteurs sont en mémoire et ne couvrent pas encore plusieurs répliques. Le [guide de sauvegarde](sauvegarde.md) détaille les préférences et la gestion des suppressions après restauration.

## 5. Raccordement et décision de livraison

Le [guide Ollobu](integration.md) conserve le socket et l’agent existants. La classe mobile originale a traité deux tours dont un interrompu. Le banc a reçu 16 blocs WAV, dont 15 sont passés au lecteur de test. L’application de référence peut indiquer l’écoute dès la connexion. Le générateur fourni crée un correctif contrôlé pour le serveur, les deux clients et leurs libellés. Il a été testé sur des copies et reste à intégrer dans une branche dédiée.

Avant de décider d’une livraison, prévoir les contrôles suivants.

1. Essayer le raccordement privé sur un compte de test dans Ollobu. Vérifier la première trame capturée, la coupure d’un tour, la conservation des permissions et le retour aux fournisseurs précédents.
2. Tester Chrome et Safari, iPhone, Android, Windows et macOS sur matériel. Mesurer au casque, sur haut-parleur puis via Bluetooth, y compris les changements de route, les appels entrants, l’écran verrouillé et le retrait du micro.
3. Enregistrer avec autorisation la fin acoustique de la question et la sortie réelle sur la même horloge. Comparer les latences médianes et hautes à froid et à chaud, l’écho, les fausses interruptions, le bruit et la qualité perçue sur des séries plus longues.
4. Vérifier les licences de redistribution par composant, faire écouter les variantes à des locuteurs des trois langues et valider le choix par compagnon. Évaluer une deuxième voix française neuronale avec des droits documentés.
5. Construire les images, exécuter la CI, valider le réseau privé et les limites de charge avant l’ouverture à d’autres comptes. Obtenir une validation séparée avant toute fusion ou mise en production.

Les commandes de reproduction se trouvent dans le [guide d’installation](../README.md). Les mesures sont celles du poste d’essai, sans extrapolation au PC, au téléphone ou au serveur de l’utilisateur.
