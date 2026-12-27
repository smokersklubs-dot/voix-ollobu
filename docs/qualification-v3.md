# Voix-Ollobu V3 · Qualification du 27 décembre 2026

**Décision de recette** — Candidat local pour revue. Les essais démontrent une conversation interruptible, une synthèse locale multivoix et un mode expérimental de réponse audio directe. Le délai de réponse libre en français et la régularité des réponses restent insuffisants pour une qualification commerciale. Aucune parité mesurée avec Dot, Grok Bot ou Muse.

Dans l’historique local des essais, le code de la livraison est au commit `8d2f63703288f4913d359d6854c6543e72ac9541`. Les preuves sont enregistrées dans le commit documentaire suivant. La branche de revue GitHub regroupe ces sources et ces preuves dans un instantané rattaché à la branche principale. Banc Linux x86-64 partagé, CPU, trois fils par moteur sauf LFM à deux fils. Chromium 141.0.7390.37 sans interface graphique, piste d’entrée synthétique, rendu Web Audio, aucune conversation privée. Les mesures de la cascade utilisent les modèles locaux préchargés et des connexions en boucle locale. Il n’y a eu ni achat ni appel payant, ni fusion, ni déploiement.

## Écouter les résultats

L’archive de livraison séparée contient le fichier autonome `ecoute/Ollobu-Ecoute-V3.html`, les originaux des trois appels, une version MP3 du scénario d’interruption et la paire de fichiers du modèle direct. Les durées de silence ne sont pas coupées. Les [44 lecteurs hors ligne](v3/gallery.json) correspondent à trois conversations, deux lecteurs de comparaison et 39 extraits de catalogue. Les filtres ont été contrôlés à 390 et 1 280 pixels.

- [Interruption](v3/interruption.json). Nacre demande les plus grandes villes de France. Siwis commence sa réponse à 4,428 s. La seconde question la coupe à 5,307 s. La réponse « La capitale de la France est Paris » commence à 9,287 s, soit 2,180 s après la dernière trame active de la nouvelle question et 1,688 s après la fin de tour détectée. Dernier bloc confirmé à 11,118 s. On entend clairement la coupure au milieu d’un mot. Les timbres français restent assez proches. L’accord « quels » pour « quelles » est fautif dans la transcription.
- [Contact](v3/contact.json). « Est-ce que tu m’entends ? » est reconnu. Le premier signal de la confirmation prédéfinie arrive à 460 ms après détection et 1 141 ms depuis la dernière trame de parole. Ce profil utilise une réponse vocale préparée. Ce délai ne représente pas une réponse générée librement.
- [Ouverture de conversation](v3/bonjour.json). Une réponse générée par Qwen commence à 1 779 ms après détection et 2 280 ms depuis la dernière trame active. Le contenu propose une aide à la rédaction. La fin de phrase est intelligible et l’attente perceptible. L’intonation et le choix entre tutoiement et vouvoiement restent variables.
- [Audio direct anglais](v3/direct.json). L’entrée Flite est reçue par LFM2.5 Audio sans appeler Whisper, Qwen ou Kokoro. Le modèle produit une réponse vocale correcte et plus faible que la question. Il génère aussi des jetons texte en interne. Le calcul à froid, vérification comprise, prend 7,154 s pour 2,460 s de son. [Dans le studio](v3/direct-call.json), l’interruption pendant le calcul empêche le premier tour de parler. La question suivante produit un seul signal 7 337 ms après détection. Le lecteur confirme le dernier bloc. Le mode direct reste désactivé par défaut.

## Répétitions et référence

Trois séries finales sur la même phrase synthétique par langue. Les [séries 1](v3/serie-1.json), [2](v3/serie-2.json) et [3](v3/serie-3.json) utilisent les vrais moteurs. Les sorties de dialogue ne sont pas fixes. Chaque colonne présente la médiane de sa mesure et les chiffres ne s’additionnent pas. La [référence V2](qualification-v2.md) est interne.

| Langue | Détection → premier signal V2 | Détection → premier signal V3 | Étendue V3 | Dernière trame active → signal V3 |
|---|---:|---:|---:|---:|
| Français | 1 520 ms | 2 339 ms | 2 178–2 450 ms | 2 861 ms |
| Anglais | 1 367 ms | 1 620 ms | 1 436–1 680 ms | 2 140 ms |
| Mandarin | 1 284 ms | 730 ms | 671–1 623 ms | 1 251 ms |

Le français et l’anglais ont ralenti sur ce banc. En français, le décodeur plus précis et une première proposition plus longue demandent du temps. Le mandarin commence par une salutation préchargée. Le premier signal ne mesure donc pas le moment où l’information recherchée a été prononcée. Une latence utile inférieure à 800 ms en conversation libre n’est pas démontrée. La charge de l’hôte et le petit nombre d’essais limitent la comparaison.

| Langue | Fin STT | Premier jeton | Première proposition | Premier WAV |
|---|---:|---:|---:|---:|
| Français | 520 ms | 907 ms | 1 295 ms | 2 326 ms |
| Anglais | 0 ms | 485 ms | 711 ms | 1 608 ms |
| Mandarin | 76 ms | 662 ms | 718 ms | 722 ms |

Ces quatre horloges serveur démarrent à la décision de fin de tour. Le 0 anglais arrondi indique que la reconnaissance anticipée a couvert ce travail pendant la pause. La première table est chronométrée sur le client. Le seuil de la dernière entrée active est 0,015 RMS. Le signal est le premier échantillon de sortie d’au moins un pas PCM16 vu par l’AudioWorklet. La preuve concerne le rendu logiciel. Le système d’exploitation, le convertisseur, le haut-parleur et le Bluetooth ne sont pas instrumentés.

Les trois notifications d’interruption arrivent 69, 71 et 61 ms après le début de la nouvelle entrée active. Médiane 69 ms contre 63 ms en V2. Aucun événement tardif du tour interrompu, trois reprises confirmées. La dernière observation de niveau audio ne prouve pas l’instant où le son a cessé dans la pièce.

## Décodeur et corrections

La [première prise de contact](v3/initial-contact.json) transformait la question en « Est-ce que tu montes ton ? ». La [première interruption](v3/initial-interruption.json) aboutissait à une réponse erronée. Un [premier essai de dialogue](v3/initial-bonjour.json) attribuait des projets fictifs à l’assistant. Une [autre prise](v3/dev-dialogue.json) révélait encore une invention après amélioration du texte. Ces essais de développement sont exclus des médianes. La comparaison de [cinq contextes sur neuf phrases](v3/context.json) a aussi mis en évidence des répétitions pathologiques sur certaines entrées chinoises. Le décodage actuel refuse les longues boucles répétitives.

Un [essai sur six phrases françaises](v3/sweep-fr.txt) a comparé Base et Small Q5_1. La durée audio détermine désormais le contexte du décodeur spécialisé en français. Aucune règle ne remplace un mot selon le résultat attendu du test. La consigne du dialogue a été revue et les questions simples d’identité, de contact, d’arrêt et de répétition suivent un chemin limité au studio. Les erreurs des petits modèles restent possibles. L’historique retient uniquement les propositions lues et acquittées.

Sur [neuf autres passages en alternance](v3/auto.json), les neuf langues détectées concordent avec la langue attendue. En mode explicite, le taux d’erreur brut est de 2 mots sur 20 en français, 0 sur 18 en anglais et 5 caractères sur 25 en chinois. En mode automatique, respectivement 1/20, 0/18 et 5/25. Le calcul chinois compte les variantes traditionnelles et simplifiées comme différentes. Ce corpus artificiel de trois phrases par langue ne donne aucune garantie pour des locuteurs humains, les accents, le bruit ou les changements au milieu d’une phrase.

## Couverture de VOIX-03 à VOIX-12

| Lot | Vérifié dans cette livraison | Limite principale |
|---|---|---|
| 03 · Réactivité | Anticipation locale, préchauffage borné, horloges de rendu, 3 séries | Réponse utile universelle sous 800 ms non obtenue |
| 04 · Catalogue | [37 profils natifs et deux mélanges](v3/catalogue.json), 77,60 s générées, zéro échantillon saturé | Deux couleurs françaises, dont un mélange. Revue des [licences](voix.md) avant distribution |
| 05 · Expression | [Cinq comparatifs](v3/prosody.json), pauses, diction, débit, souffle synthétique optionnel | Aucune étude d’écoute en aveugle. Souffle désactivé par défaut |
| 06 · Intention et pauses | Hésitations, reprise, commandes intégrales, dictée séparée, interruption | Les règles ne mesurent pas la compréhension générale des intentions |
| 07 · Tâches | Catalogue consulté pendant l’appel. Résultat du tour coupé écarté, une notification après fin confirmée. Diagnostic micro dans un worker local | Le serveur de missions métier d’Ollobu n’a exécuté aucune action |
| 08 · Bouche et regard | [14 blocs français et 9 anglais](v3/companion.json), 49 trames guidées par les phonèmes eSpeak et 33 par l’énergie en français. Piste de visèmes simulée dans l’adaptateur Ollobu | Aucune trame acoustique exacte pour Kokoro. Dessins originaux intacts, animation sur appareils à contrôler |
| 09 · Compagnons | 177 identifiants vérifiés dans chaque version du manifeste, expression et préférences par compte et compagnon | Rendu individuel des 177 personnages non vérifié |
| 10 · Audio direct | Modèle anglais local, test fichier et appel interrompu | WAV complet par tour, aucune mémoire, aucun français direct |
| 11 · Appareils | SDK, permission refusée, [grille de réception](device-check.md) et export validés dans Chromium | [Aucun rapport physique](v3/devices.json) sur iPhone, Android, Windows ou macOS |
| 12 · Calcul local | Cinq poids contrôlés, [CPU](v3/cpu.json), échec explicite de la [sonde CUDA](v3/gpu.txt), vérification de la configuration Compose | Pas de GPU, d’image Docker construite, de CI distante ou de production |

## Contrôles de livraison

- [83 tests Python](v3/python.txt), [55 tests Node SDK](v3/sdk.txt), [7 contrôles de raccordement](v3/compatibility.txt) et [38 tests Jest mobiles](v3/jest.txt) réussis. Total de 183 contrôles, hors scénarios Chromium supplémentaires. Les tests Jest utilisent des copies temporaires, un WebSocket et des périphériques simulés. Les contrôles de raccordement incluent les fournisseurs locaux réels. Le diff proposé est généré sous garde d’empreintes. Le dépôt hôte reste inchangé.
- [Deux comptes](v3/duplex.json) ont conservé leur voix avec des coupures forcées, de nouveaux tickets, des intervalles irréguliers et des accusés de lecture simulés. Les tests de redémarrage, d’effacement et de restauration SQLite utilisent des bases jetables. Une indisponibilité HTTP 503 injectée pour Kokoro a déclenché deux tentatives puis le vrai repli eSpeak. Le test vérifie le PCM produit.
- Le [test de retour audio](v3/echo.json) écarte le faux départ à 400 ms et conserve le départ de l’interlocuteur à 1 220 ms avec ou sans superposition. Un retour direct contrôlé ne reproduit pas l’acoustique d’une pièce. Le [studio de diagnostic](v3/studio.txt) utilise des doubles STT et LLM. Les trois séries complètes incluent le refus du micro, la préécoute, le changement de voix et la dictée.
- Une exécution de deux bancs de modèles concurrents a dépassé le délai d’initialisation et perturbé le test à deux comptes. Les essais de livraison ont utilisé un seul serveur de modèles à la fois, partagé entre les deux comptes. Le délai d’initialisation a été ajusté et les scénarios relancés. Un contrôle du studio incompatible avec la politique de sécurité du navigateur a été corrigé sans relâcher cette dernière. La fermeture d’un synthétiseur interrompu vide maintenant son tube de sortie même si le processus s’est déjà arrêté.
- Le lanceur Windows et les contrôles d’import ont été testés hors ligne avec Git local et une identité simulée. Le lanceur d’import privé n’a pas servi à publier la branche de revue. Le test sur Chrome Windows, la réception acoustique et la comparaison concurrentielle sur corpus identique restent à réaliser.
