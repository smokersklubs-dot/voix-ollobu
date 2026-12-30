# VOIX-13 à VOIX-22 · Recette du 28 décembre 2026

## Conversation libre sur CPU

**La cible de 800 ms en conversation libre reste ouverte.** Sur seize tours synthétiques, le délai médian du micro à la première trame vocale rendue passe de **1 715 à 1 295 ms**. Le profil rapide fournit 3 départs sous 800 ms. Le temps de rendu seul ne permet pas de compter ces départs comme des réponses utiles.

| Série | Lectures confirmées | Médiane | P90 | Sous 800 ms |
| --- | ---: | ---: | ---: | ---: |
| Ensemble · référence | 16/16 | 1 715 ms | 2 180 ms | 0/16 |
| Ensemble · profil rapide | 16/16 | 1 295 ms | 2 010 ms | 3/16 |
| Douze appels isolés · référence | 12/12 | 1 621 ms | 2 180 ms | 0/12 |
| Douze appels isolés · profil rapide | 12/12 | 1 280 ms | 1 950 ms | 2/12 |
| Un appel de quatre tours · référence | 4/4 | 1 885 ms | 2 069 ms | 0/4 |
| Un appel de quatre tours · profil rapide | 4/4 | 1 300 ms | 2 010 ms | 1/4 |

[Bilan](bilan.json) · [Détail du profil rapide](conversation.json) · [Détail de référence](reference.json)

**Le contrôle strict a renvoyé le code 2.** La baisse médiane constatée atteint 420 ms, soit 24,5 %. Le gain porte sur ce banc précis. Les trois démarrages sous le seuil correspondent à trois réponses exactes et très courtes, « Paris » en 717 ms, « Tokyo » en 790 ms, puis « Paris » en 690 ms au premier tour de l’appel continu. Aucun des trois tours suivants ne franchit ce seuil. La réponse la plus lente commence à 2 810 ms.

**Relecture du contenu.** Le profil rapide propose « Café de l’air » en 1 011 ms et « Une étoffe de velours » en 1 180 ms. La relance sur la capitale de l’Italie donne Rome, contre Londres en référence. Le modèle se trompe ensuite de langue et suggère un plat trop générique. Il fournit aussi des explications incorrectes sur les feuilles et la photosynthèse. La reconnaissance déforme « bébé chat » et transforme la consigne sur une couleur en affirmation. La dernière erreur entraîne une simple répétition. La reprise du sujet a été renforcée dans le texte transmis au modèle, mais le modèle local de 0,6 milliard de paramètres reste peu fiable pour les connaissances et les références implicites.

Pour la prochaine qualification, comparer le modèle généraliste de l’application à ce modèle local sur un corpus inédit. Côté client, vérifier la restitution réelle du premier mot informatif à l’aide d’une prise de son de référence autorisée. Un changement de modèle ou de matériel demande une nouvelle mesure.

### Ce que mesure le banc

Les 16 enregistrements synthétiques de Siwis comprennent douze demandes isolées, puis quatre tours dans un seul appel avec historique. Les demandes portent sur des faits, un calcul, une traduction, des explications et des idées. Chaque paire repose sur le même WAV vérifié par son SHA-256, la même voix de sortie et le même ordre de passage. Les séries se suivent sur un CPU partagé. Elles ne constituent ni un test en aveugle ni une garantie de temps de réponse sous charge. Les formulations ont aussi servi au réglage. Il manque des conversations spontanées et un corpus indépendant avec bruits et accents.

Sous Linux x86-64, Chromium 158, AudioWorklet et WebSocket, le navigateur injecte le WAV à vitesse réelle. Whisper utilise six fils, Qwen3 0,6B Q8 six et Kitten Pico trois. Les poids sont chargés avant le premier appel. Aucune commande liée, aucun outil métier, aucune table de réponses et aucun message de remplissage. Amélie et Théo alternent sur les appels isolés. Le même client conserve la voix d’Amélie sur les quatre tours suivants.

L’horloge est celle du client. Le départ est la dernière notification du micro dont le niveau RMS atteint 0,008. L’arrivée est la première notification de sortie rendue dont le niveau RMS atteint 0,015. Ce temps inclut la détection du silence. Le banc exige aussi une confirmation de fin de lecture. Le premier signal non nul peut précéder ce seuil. Une trame active peut porter une reformulation ou une erreur. La mesure ne donne donc ni le temps du premier mot utile ni le temps acoustique au haut-parleur. Les compteurs de transcription et de réponse sont des délais cumulés. La médiane est interpolée pour un effectif pair. Le 90ᵉ centile utilise le rang entier supérieur.

### Pourquoi certains tours restent lents

- Le profil facultatif commence une lecture privée de l’audio après une chute d’énergie. Il attend toujours la fin de parole pour communiquer avec le client. Whisper base travaille sur une fenêtre courte entre 1,6 et 4,8 secondes de PCM préparé. Un résultat vide, répétitif, balisé ou trop incertain repart sur la voie ordinaire, avec le modèle small si configuré. Le score de jetons est une heuristique. Il ne garantit pas les noms ni les nombres.
- Le serveur peut lancer une génération de texte provisoire sur son propre processus Qwen. Il ne déclenche ni outil, ni synthèse, ni écriture de mémoire pendant cette anticipation. La reprise de parole, une consonne tardive, la coupure du micro, le changement de tour ou la déconnexion annulent le brouillon. Une file bornée garde au plus 24 fragments. Un appel natif déjà engagé peut encore consommer du CPU. L’API vérifie à nouveau le tour, le texte et la langue avant de diffuser le premier fragment.
- Les contrôles vocaux, la dictée, l’intégration métier, l’apprentissage activé et les fournisseurs distants restent hors de cette anticipation. En cas d’indisponibilité, la génération ordinaire peut reprendre une fois avant le premier texte. La mesure `overlapMs` donne l’avance au lancement d’un brouillon ayant produit du texte. Elle ne s’ajoute pas au gain constaté.
- Pour une question simple, le modèle peut recevoir une amorce qui reprend uniquement son sujet. Il fournit lui-même le résultat. Une relance en « et celle de… » peut reprendre le dernier sujet explicite du même genre grammatical si le tour précédent a été joué. Le traitement s’applique à la requête du modèle, sans réécrire la transcription. Une première proposition peut partir avant la fin d’une phrase longue sur une liaison orale. Les nombres décimaux et les négations ne constituent pas des coupures.
- Le moteur conserve le chargement par fichier mappé. Prévoir environ 610 Mio pour les poids Qwen, en plus de Whisper, de la synthèse, des contextes et du système. La comparaison emploie la même procédure de préchauffage des voix utilisées dans les deux séries. Kokoro sert à préparer les questions dans un processus séparé pour éviter de le charger dans le banc de mesure.

### Reproduire sur la branche

Après [installation locale](../../README.md#installation-locale-vérifiable-sans-docker), installer le pack Pico et disposer de Playwright et Chromium. Le serveur du banc réserve le port local 8784. Lancer les séries successivement avec le même répertoire temporaire privé. Le mode strict renvoie le code 2 dès qu’un tour manque ou atteint au moins 800 ms.

```sh
. .venv/bin/activate
export OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export WHISPER_THREADS=6 VOICE_LLM_THREADS=6 MODEL_THREADS=3
out=$(mktemp -d)
python -m tests.browser_free --generate "$out/entrees"
VOICE_LOW_LATENCY=0 DIALOGUE_REPORT="$out/reference.json" python -m tests.browser_free "$out/entrees"
VOICE_LOW_LATENCY=1 DIALOGUE_REPORT="$out/candidat.json" python -m tests.browser_free "$out/entrees"
python -m scripts.score_free --require-800 "$out/reference.json" "$out/candidat.json"
```

Pour essayer le profil dans le studio, fermer les autres moteurs puis lancer la commande suivante. Choisir **Appel**, **Français** et Amélie ou Théo. L’option `VOICE_LOW_LATENCY=0` rétablit le traitement habituel. Le lancement ordinaire reste sur ce réglage. Le lanceur de test téléphonique active le profil rapide par défaut.

```sh
VOICE_LOW_LATENCY=1 VOICE_KITTEN_FR=pico WHISPER_THREADS=6 VOICE_LLM_THREADS=6 MODEL_THREADS=3 python appel_vocal.py --studio
```

## Validation des autres fonctions

Les **214 tests Python et 112 tests JavaScript** ont réussi localement après les corrections. Le contrôle historique du moteur, `pip check`, les deux validations Compose et le contrôle des trois packs Kitten ont réussi. L’environnement ne fournit pas de démon Docker. Le workflow GitHub se lance manuellement. Aucun résultat de compilation Docker ni de CI distante n’est déduit de ces contrôles.

| Fonction | Observation |
| --- | --- |
| Interruption et écho | Avec 320 ms de retard injecté sur l’accusé, le lecteur s’est mis en pause 42 ms après le premier événement d’entrée. L’interruption a été confirmée à 382 ms, sans restitution tardive de l’ancien tour. Le test d’écho numérique a distingué la superposition de voix de l’écho seul. |
| Émotions | [Comparaison des intonations](emotions.md) sur 16 extraits appariés. Dix segments conservent leurs 539 579 échantillons, sans écrêtage. L’inflexion interrogative de Théo reste discrète. |
| Animation | [30 synthèses, 15 profils français](visemes.md). Les repères vocaux de Kitten restent des prédictions. Les deux voix ont produit sept formes distinctes sur la question testée dans Chromium. Les deux interruptions ont remis la bouche au repos. |
| Continuité et apprentissage | Reprise après suspension et perte réseau simulées, séparation des comptes, validation d’une correction puis retour arrière et effacement. Le test du studio sans modèles utilise des doublures pour la transcription et le dialogue. |
| Commandes | Le test avec mission vocale a vérifié la lecture, la revue, la validation et la suppression. La première série de consultation a échoué une fois sur quatre, « carnande » à la place de « commande ». Le service a demandé une reformulation. La reprise stricte a donné quatre réponses correctes sur quatre. Les deux séries restent dans le rapport. La variabilité de la transcription persiste. |
| Appareils | Le lanceur a chargé les quatre composants et s’est arrêté proprement. Deux essais HTTPS avec modèles, micro synthétique et profils Chromium iPhone 13 et Pixel 7 ont mesuré 800 et 910 ms, puis vérifié la dictée et la révocation. Le contrôle exigeant des appareils physiques a bien rejeté ces rapports. Aucun iPhone, Samsung, Safari réel, Bluetooth ou appel opérateur n’a été qualifié. |

[Mesures des régressions et des interruptions](regressions.json) · [Rapport HTTPS](telephones.json) · [Essai sur téléphones personnels](telephones.md)

### Incidents conservés dans le bilan

Pendant le développement, des essais simultanés ont fait tomber Chromium. Une première série de douze questions a perdu une réponse et a présenté une pointe à 11 956 ms. Sur une autre série, le dernier appel avec historique a expiré. Le premier collecteur a invalidé les quatre tours de cet appel ensemble. Les tests suivants conservent les tours déjà rendus et distinguent les tentatives restantes. Le chargement forcé en RAM a provoqué quatre arrêts d’onglet et une indisponibilité du parcours mobile. Ce changement a été retiré. Le dernier passage utilise un seul processus d’inférence, des entrées fabriquées séparément et plus de mémoire disponible pour Chromium. Les chiffres de cette page ne prédisent donc pas le comportement de plusieurs appels simultanés en production.

## Périmètre de la livraison

[Les limites de la V6](../qualification-v6.md) restent applicables aux missions, à la téléphonie et à l’exploitation. Cette livraison n’a pas modifié le dépôt de l’application. Le même service et le SDK traitent les appels. Conserver la boucle d’Ollobu et ses contrôles d’accès lors de l’intégration. Mettre à jour ensemble le serveur et le SDK pour que les anciennes vues ne perdent pas la provenance des visèmes. Aucun numéro public n’a été appelé. Aucune validation commerciale ou de production n’est prononcée.
