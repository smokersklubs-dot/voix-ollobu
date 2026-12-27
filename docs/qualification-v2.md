# Voix-Ollobu V2 · Essais privés du 27 décembre 2026

**Le moteur local répond et accepte une interruption. La qualification commerciale reste ouverte.** Le code testé porte la référence `31d0ed1710eab27592407e7a23763ef17aa873ea`. La comparaison part de la [version initiale](qualification.md) et du contrat Ollobu au commit `49309ac441f136f1df6e8ee113b522d4697bbbe7`. Les enregistrements proviennent de phrases synthétiques fixes et du rendu logiciel de Chromium. Aucun enregistrement personnel.

## Ce qui appartient au projet

Le moteur Voix-Ollobu contrôle les tours de parole, les annulations, les preuves de rendu, le choix des moteurs, la diction, les profils et les liaisons avec les compagnons. Le SDK traite le flux audio et les retours des tâches. Le moteur utilise Whisper.cpp Base pour reconnaître la parole, Qwen3 0.6B Q8 pour répondre dans le studio et Kokoro-82M INT8 pour la synthèse neuronale. Les poids restent ceux de leurs auteurs. Il s’agit d’une chaîne locale avec texte intermédiaire. Aucun entraînement de modèle de bout en bout, clonage ou appel commercial.

| Repère fonctionnel | Vérification réalisée | Écart à évaluer |
|---|---|---|
| [Dot et continuité du travail](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot) | Le contexte de l’appel conserve uniquement les propositions lues et confirmées. La notification d’une tâche attend son tour | Reprise d’une mission plusieurs jours après, avec les permissions et la mémoire du compte applicatif |
| [Grok Voice et variété des timbres](https://docs.grok.com/developers/model-capabilities/audio/text-to-speech) | Quatre styles et deux timbres neuronaux français, écoute comparative sur phrases identiques | Naturel sur de longues réponses et conservation du même timbre dans plusieurs langues |
| [Muse Realtime Voice et délégation](https://research.meta.ai/blog/muse-realtime-voice) | Lecture simultanée d’un catalogue et d’un flux vocal. Résultat présenté après le son, jamais vocalisé en parallèle | Délégation de travaux métier réels aux agents d’Ollobu et évaluation du dialogue libre |

Ces repères proviennent des capacités publiées par les éditeurs. Aucun essai concurrent chronométré à matériel et corpus identiques. Une équivalence de qualité n’est pas établie.

## Mesures comparées

CPU partagé AMD EPYC 9V74, trois fils par moteur, modèles préchargés, boucle locale et Chromium 141.0.7390.37 sans affichage. Chaque médiane porte sur trois répétitions de la même phrase synthétique par langue. Les textes des réponses sont produits librement. Le fournisseur de la deuxième préécoute française passe d’eSpeak à Nacre. La réponse mesurée en français utilise Siwis dans les deux versions.

| Langue | Premier signal V1 | Premier signal V2 | Étendue V2 | Dernière trame vocale → premier signal V2 |
|---|---:|---:|---:|---:|
| Français | 2 960 ms | 1 520 ms | 1 369–1 709 ms | 2 042 ms |
| Anglais | 1 969 ms | 1 367 ms | 1 340–1 739 ms | 1 890 ms |
| Mandarin | 2 290 ms | 1 284 ms | 1 259–1 449 ms | 1 785 ms |

Les deux premières colonnes commencent à la réception de la décision de fin de tour. La dernière commence à la dernière trame capturée de niveau RMS supérieur ou égal à 0,015 pendant la prise de parole. Elle comprend la pause de détection. Le premier signal est le premier échantillon de sortie d’au moins un pas PCM16 relevé dans l’AudioWorklet. Les horloges du serveur et du client ne sont jamais soustraites l’une de l’autre. Le haut-parleur et le transport Bluetooth ne sont pas inclus.

| Langue | Transcription restante | Premier fragment du modèle | Première proposition | Premier WAV côté serveur |
|---|---:|---:|---:|---:|
| Français | 246 ms | 771 ms | 825 ms | 1 513 ms |
| Anglais | 107 ms | 405 ms | 593 ms | 1 362 ms |
| Mandarin | 77 ms | 470 ms | 530 ms | 1 267 ms |

Chaque valeur de ce tableau est cumulative depuis la décision du serveur. L’anticipation masque une partie du calcul pendant le silence. Dans un [essai complet](v2/bonjour.json), l’appel de reconnaissance dure 438,1 ms dont 340,2 ms pendant la pause. La première salutation arrive 1 319 ms après la décision, puis la proposition suivante commence à 2 839 ms, soit 3 340 ms après la dernière trame vocale. Le français et le mandarin commencent ici par une salutation. Le premier son ne mesure donc pas toujours l’arrivée d’une information utile. La transcription française « sur quoi vous voulez vous travailler » contient aussi une répétition.

Les [trois](v2/serie-1.json) [passages](v2/serie-2.json) [finaux](v2/serie-3.json) conservent les textes affichés sur ce seul corpus synthétique. Le [premier essai de développement](v2/development.json) montrait une prolongation anglaise inutile due à un fragment trop ancien. La V2 ignore l’indice si plus de quatre trames vocales se sont ajoutées. Un [passage complémentaire de la V1](v2/v1-complement.json) vérifie la mesure depuis la dernière trame active et reste exclu des médianes de référence. Les chiffres n’autorisent pas une extrapolation aux utilisateurs, à d’autres phrases ou aux services concurrents.

## Interruption et tâches

- La notification d’interruption dans les trois essais arrive après 63, 53 et 70 ms. La médiane est 63 ms contre 61 ms dans le banc initial. Aucune accélération démontrée sur ce point. Les trois seconds tours ont confirmé leur lecture et aucun événement du premier tour n’est revenu après sa coupure.
- Le [filtre de retour direct](v2/echo.json) supprime un faux départ à 400 ms avec une boucle de 80 ms et un gain de 0,56. La seconde voix, introduite à 900 ms, est détectée à 1 220 ms seule et superposée. Ce cas isolé ne démontre pas l’annulation de la réverbération d’une pièce.
- Dans la [prise française enregistrée](v2/interruption.json), la deuxième question est correctement reconnue. Le nouveau son commence à 8 917 ms, soit 1 990 ms après la dernière trame vocale de la question. Le lecteur confirme le dernier bloc à 10 759 ms.
- Le [résultat du catalogue local](v2/jobs-bonjour.json) est prêt à 149 ms et présenté par rappel à 12 218 ms, après la fin confirmée à 12 127 ms. Dans le [scénario interrompu](v2/jobs-interruption.json), la première notification est écartée. La seconde est délivrée à 11 125 ms après le dernier bloc à 11 033 ms. Cette démonstration effectue une lecture réelle du catalogue. Aucune écriture ni commande envoyée à un service tiers.
- [Deux comptes](v2/duplex.json) ont conservé leurs voix et transcriptions respectives après une coupure forcée avec nouveaux tickets et délais irréguliers. Les crédits audio de ce scénario sont simulés.

## Contrôles et limites

| Contrôle | Résultat |
|---|---|
| [Moteur et protocoles](v2/python.txt) | 54 réussis |
| [SDK, audio, écho et résultats](v2/sdk.txt) | 38 réussis |
| [Clients d’Ollobu](v2/compatibility.txt) | 3 réussis, dont le catalogue et un WAV Nacre de 2 176 ms. Port audio mobile simulé |
| [Diction et timbres](voix.md) | [Huit extraits de diction](v2/diction.json) et [21 prises de comparaison](v2/timbres.txt). Une légère différence de souffle reste audible dans certaines variantes |
| Poste Linux | Installation isolée, compte temporaire, validation des poids, serveur HTTP, arrêt et restauration du dépôt vérifiés |
| Compose et CI | Configuration Compose vérifiée. Aucune construction de l’image dans cet environnement et aucune exécution distante de la CI |

Les 95 contrôles n’incluent pas les scénarios Chromium supplémentaires. Utiliser les [commandes du dépôt](../README.md) et le [plan d’intégration](integration.md) pour reproduire les essais. L’interface d’écoute autonome jointe comporte 12 lecteurs vérifiés en 390 et 1 280 pixels. L’application hôte n’a pas été modifiée. Le correctif d’écoute prématurée reste à appliquer à une branche applicative dédiée.

Avant livraison, tester les phrases interrompues et les hésitations avec des locuteurs consentants, les téléphones et ordinateurs physiques, le haut-parleur et le Bluetooth, les permissions et l’arrière-plan. Mesurer aussi la première information utile et les trous entre phrases sur une série longue. Conserver les politiques de compte, les droits et les validations de l’agent Ollobu. Valider les licences de distribution par composant avant la diffusion d’un binaire.
