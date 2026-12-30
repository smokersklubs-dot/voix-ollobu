# VOIX-13 à VOIX-22 · Qualification V8 du 28 décembre 2026

**L’objectif de 800 ms en conversation libre reste ouvert.** Les 16 tours ont été lus jusqu’au bout dans Chromium. Sur la même série synthétique, la médiane de démarrage passe de 1 295 à 966 ms, soit 329 ms de moins. Deux réponses V8 proviennent d’outils locaux. Sur les douze réponses générées par le modèle, la médiane atteint **1 115,5 ms**.

[Contrôles GitHub](ci.md) · [Intonation et écoute](intonation.md) · [Visèmes](visemes.md) · [Essais sur les deux téléphones](mobile.md)

## Délai du dernier son entrant au premier son rendu

| Série | Tours | Médiane | P90 | Moins de 800 ms |
| --- | ---: | ---: | ---: | ---: |
| V7 | 16 | 1 295 ms | 2 010 ms | 3 |
| V8 complète | 16 | 966 ms | 1 721 ms | 6 |
| Dont génération Qwen | 12 | 1 115,5 ms | 1 721 ms | 4 |
| Dont calcul | 1 | 790 ms | 790 ms | 1 |
| Dont données linguistiques | 1 | 680 ms | 680 ms | 1 |
| Dont demande de précision | 2 | 989,5 ms | 1 139 ms | 0 |

Les quatre départs rapides de Qwen concernent Paris deux fois, Tokyo et une idée de petit déjeuner. Les deux autres sont le résultat d’une multiplication et la langue officielle de l’Italie. **Le contrôle strict renvoie le code 2**. Une seule réponse absente, une clarification ou un délai de 800 ms ou plus suffit à l’échec.

[Référence V7](../v7/conversation.json) · [Tours V8](conversation.json) · [Comparaison calculée](bilan.json)

Douze appels isolés et un appel de quatre tours utilisent les mêmes 16 WAV synthétiques Siwis et les mêmes voix de sortie Amélie et Théo. Le comparateur vérifie les empreintes des fichiers, les questions, les voix, l’ordre, la version de Chromium et les paramètres de calcul. Le travail de développement a réutilisé ces questions. Cette série ne représente donc pas une population d’appels clients.

Sous Linux avec Chromium 158, le lecteur injecte les WAV en temps réel. Il mesure sur la même horloge la dernière notification du micro d’énergie RMS ≥ 0,008 puis la première notification de sortie rendue d’énergie RMS ≥ 0,015. Ce délai inclut la pause de fin de tour. Le banc exige aussi une confirmation de fin de lecture. Les médianes de transcription finale restent à 504,5 ms dans les deux séries. La première phrase de réponse arrive à 756,5 ms de médiane en V8 contre 955 ms en V7. Ce sont des médianes indépendantes. Le banc mesure la sortie logicielle et laisse à vérifier le premier mot utile, le haut-parleur et la sortie Bluetooth.

## Qualité et incidents

- Sur le dernier appel, le moteur a répondu Paris, Rome puis l’italien. La quatrième demande, « Propose un plat typique », a été transcrite avec le mot « platypique ». La réponse générée était inutilisable.
- Les erreurs « Baby Cha » et « C’est une couleur chaude » ont déclenché des demandes de précision. La réponse sur les feuilles classe à tort la chlorophylle parmi les protéines. L’explication de la photosynthèse est incomplète. Le petit modèle CPU reste insuffisant pour valider des informations métier.
- Une [première passe de développement](essai-initial.json) a atteint 1 543,5 ms de médiane et un maximum de 8 890 ms. La pression mémoire était importante. Après libération de mémoire de travail, les délais ont diminué. Les versions et la charge variaient aussi, ce qui empêche d’attribuer l’écart à une cause unique.
- Une [passe intermédiaire](essai-intermediaire.json) à 950 ms a perdu l’Italie et attribué le roman au mauvais auteur. Nous avons rétabli la fenêtre de reconnaissance normale pour les relances courtes et bloqué la reprise d’un pays précédent après une demande de clarification. Ces deux incidents n’ont pas été observés dans la dernière passe. Une seule série réussie sur ces deux points ne garantit pas leur stabilité.

## Neuf demandes supplémentaires

Le [second corpus](transfert.json) a été fixé après les modifications du moteur. Il comprend six questions isolées puis trois tours dans un seul appel. Les neuf tours sont allés jusqu’au bout, avec **1 087 ms de médiane et deux départs sous 800 ms**. Le P90, ici le maximum, atteint 2 261 ms. Sur les six réponses générées par Qwen, la médiane vaut 1 325 ms et seule la réponse « Lisbonne » démarre en moins de 800 ms. Le calcul local « douze plus cinq » donne 17 en 713 ms.

La conversation sur le Portugal puis la Belgique aboutit à Lisbonne, Bruxelles et aux trois langues officielles de la Belgique. La traduction de « merci » et le slogan pour une boîte de thé sont exploitables. Deux réponses sont fausses. La transcription a fusionné « mot fragile » en « monfragile » et le modèle lui a inventé une définition. Sur une question correctement transcrite, il a donné l’humidité comme contraire de froid. Enfin, la demande sur le code-barres a nécessité une répétition.

**Décision de qualification.** Garder ce profil pour les essais. Comparer le modèle généraliste d’Ollobu sur ces mêmes fichiers avec une vérification indépendante des contenus, puis utiliser d’autres demandes encore inédites. Ne déclencher aucune action métier sur la seule foi d’une transcription ou d’une phrase générée. Le lancement mobile et commercial demeure à qualifier.

## Contrôles complémentaires

- **[GitHub Actions sur le moteur V8](https://github.com/smokersklubs-dot/voix-ollobu/actions/runs/52256226598)** a exécuté 239 tests Python dont 238 réussis et un ignoré en l’absence du modèle Whisper. Les 120 tests Node, les configurations Compose, la construction Docker du studio, l’appel Chromium avec Flite et le parcours HTTPS avec deux profils ont réussi. En local, les 239 tests Python, y compris le test de transcription téléphonique, et les 120 tests Node ont réussi. Le contrôle strict des 800 ms est séparé du contrôle d’intégrité des mesures.
- **[Français, anglais et chinois](langues.json)**. Un appel synthétique par langue avec les modèles locaux a contrôlé le refus du micro, la préécoute, l’interruption, le changement de voix et le brouillon de dictée. Sur le scénario français d’interruption par la voix, le dernier son logiciel arrive 29 ms après la reprise de parole, l’événement d’interruption à 63 ms et le deuxième tour finit sans événement tardif. Dans cette série du studio ordinaire, le délai de la dernière entrée active au signal de sortie est de 2 368 ms en français, 4 493 ms en anglais et 1 902 ms en chinois. Protocole et seuil de signal différents de la série rapide. Pour reproduire ces trois appels, utiliser `python -m scripts.acceptance --pico --whisper-threads 6 --out "$out/langues.json"` après création du répertoire temporaire ci-dessous.
- **[Interruption et animation](regressions.json)**. Avec un acquittement retardé artificiellement de 320 ms, la pause locale s’est déclenchée 43 ms après le premier événement d’entrée. Le banc n’a constaté aucune sortie résiduelle après la coupure confirmée. Sur le scénario du compagnon, six formes de bouche ont été observées pendant le rendu de quatorze fragments puis la bouche est revenue au repos. Les entrées sont synthétiques. Le scénario d’animation utilise une transcription contrôlée.
- **[Statut d’une commande](commandes.json)**. Deux consultations vocales accélérées ont démarré en 480 et 448 ms. Les deux témoins ont demandé 1 130 et 1 081 ms. Les quatre réponses sont correctes sur les données fictives. Deux tours supplémentaires ont couvert la préparation, la lecture, la revue, la validation puis l’effacement d’une mission locale. Aucun message, paiement ou appel extérieur.
- **[Téléphones simulés](telephones.json)**. Le lanceur a chargé les quatre composants et s’est arrêté proprement. En HTTPS sur Chromium avec Whisper, Qwen et Kitten, le profil iPhone 13 à 390 pixels avec Amélie a démarré en 1 050 ms. Le profil Pixel 7 à 320 pixels avec Théo a démarré en 881 ms. Chaque profil a produit trois visèmes distincts, un retour au repos, un brouillon et une révocation confirmée. Les rapports sont exclus du registre des appareils réels. Aucun Samsung ni iPhone physique n’a été connecté.

## Comportement et périmètre

Le profil rapide reste facultatif. Il vise le banc local avec Whisper, Qwen3 0,6B Q8 et Kitten Pico. Le deuxième décodage de certains extraits brefs en français peut réduire la fenêtre Whisper. Une sortie vide, une boucle ou une indication de bruit relance le décodage avec la fenêtre complète. Les scores de jetons servent de signal d’incertitude et ne représentent pas une probabilité étalonnée. Le moteur peut demander de répéter ou de préciser. Une telle réponse ne crée pas de nouveau sujet dans l’historique.

Pour une demande en français, les sources facultatives de l’événement WebSocket `reply` sont `llm`, `arithmetic`, `cldr` et `clarification`. Le temps `firstTokenMs` est réservé aux jetons réellement reçus. Une réponse locale directe a son propre repère `localAnswerMs`. Le service conserve le lecteur, le mécanisme d’interruption et l’accusé de rendu existants. Aucun texte n’est transmis au client avant confirmation du tour pour ces réponses.

`VOICE_LOCAL_TOOLS=0` coupe les aides locales. Elles sont activées par défaut avec le seul profil rapide compatible. L’hôte Ollobu, la dictée, l’apprentissage actif et les commandes vocales gardent leur priorité. Les calculs acceptent deux entiers dans une question complète, avec division exacte uniquement. Les langues sont issues du classement officiel national de [Babel 2.19.0](https://babel.pocoo.org/en/latest/api/languages.html) et des données Unicode CLDR. Une langue régionale ou d’usage courant peut manquer. Une relance se fonde uniquement sur les questions déjà entendues du même appel. Aucun accès aux commandes, prix, contacts ni outil d’écriture. Consulter les licences [Babel BSD à trois clauses](https://github.com/python-babel/babel/blob/master/LICENSE), [Unicode](https://www.unicode.org/license.txt) et [modèles de voix](../kitten-fr.md) avant redistribution.

## Reproduire

Les contrôles suivants lisent les preuves du dépôt sans charger les modèles.

```sh
python -m scripts.score_v8 docs/v7/conversation.json docs/v8/conversation.json
python -m scripts.score_v8 docs/v7/conversation.json docs/v8/conversation.json --require-800
```

Pour une nouvelle mesure après [installation](../../README.md#installation-locale-vérifiable-sans-docker), prévoir les modèles locaux, le pack Pico, Playwright et Chromium. Éviter les essais concurrents sur la même machine. Le port local 8784 doit être disponible. Les séries se lancent dans des processus successifs.

```sh
. .venv/bin/activate
export OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export WHISPER_THREADS=6 VOICE_LLM_THREADS=6 MODEL_THREADS=3
export VOICE_LOW_LATENCY=1 VOICE_LOCAL_TOOLS=1 VOICE_QUICK_FACTS=0
out=$(mktemp -d)
python -m tests.browser_free --generate "$out/entrees"
DIALOGUE_REPORT="$out/v8.json" python -m tests.browser_free "$out/entrees"
python -m tests.browser_free --transfer --generate "$out/entrees"
DIALOGUE_REPORT="$out/transfert.json" python -m tests.browser_free --transfer "$out/entrees"
```

Pour refaire une comparaison sur un autre matériel, utiliser les mêmes WAV dans une copie séparée de la [V7](https://github.com/smokersklubs-dot/voix-ollobu/tree/e5d8bca158d287e22d1e12131db9425635483aa1) avec le même environnement. Fournir les deux nouvelles mesures au comparateur. Les questions supplémentaires restent hors de cette comparaison.
