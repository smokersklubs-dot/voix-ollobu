# Qualification de la V3 pour applications clientes

**Décision du 27 décembre 2026.** Branche de revue ouverte aux essais locaux. Le scénario de consultation fonctionne sur deux comptes de démonstration. La mise en service multi-entreprises et la vente restent à qualifier selon le [plan produit](outils.md).

| Contrôle | Résultat et preuve | Portée |
|---|---|---|
| Service et intégration HTTP/WS | [97 tests Python réussis](v3/clients-python.txt) | Python 3.12.16, Linux. Tests avec doubles déterministes, processeurs audio locaux et transports sur boucle locale selon le scénario. |
| SDK | [69 tests Node réussis](v3/clients-sdk.txt) | Node 24.24.0. Contrat du client, rendu, état, annulation et refus du micro. Les tests natifs utilisent des doubles. |
| Consultation en français | [Neuf appels Chromium](v3/host.json) sur trois séries, puis [trois appels de vérification](v3/host-recheck.json) | Modèles locaux, parole synthétique, SQLite en mémoire, deux comptes. Deux clients Python supplémentaires par exécution vérifient le PCM avec crédits simulés. [Méthode et latences du premier banc](clients.md). |
| Studio A/B et profils | [Deux scénarios navigateur réussis](v3/clients-studio.jsonl) | Chromium 158, Flite, voix d’entrée synthétique. Reconnaissance et dialogue remplacés par des doubles pour ces scénarios uniquement. |
| Préécoute Unity | [23 WAV en boucle locale et arrêt confirmé](v3/unity-protocol.json) | Client Python face au serveur réel. Les crédits sont simulés. Aucun binaire Unity compilé ou exécuté. |
| Compose et dépôt | Validation locale de `docker compose config --quiet`, vérification des différences Git | Pas de construction Docker ni de test GitHub Actions pour cette révision. |

Les **166 tests** correspondent exclusivement aux deux premières lignes. Les mesures de la série supplémentaire ne sont pas ajoutées aux médianes de la série initiale. En vérification finale, on observe 1 449 ms de la décision de fin de tour au premier signal du client isolé et 2 948 et 2 206 ms pour la paire. Aucune mesure de pression acoustique. Les résultats libres en trois langues et les essais de compatibilité antérieurs restent dans le [rapport initial](qualification-v3.md). Ils n’ont pas tous été rejoués pour ce complément.

## Vérification après correction du voyant du micro

Le 27 décembre 2026, le SDK et le serveur v1 ont reçu un [numéro de cycle de capture](sdk.md#confirmation-du-microphone). Un accusé de réception de l’ancien micro pouvait auparavant rallumer le voyant après le changement de périphérique. Le test retarde cet accusé jusqu’après l’envoi des premières trames du nouveau micro. Le voyant doit attendre le reçu du cycle courant. Les scénarios contrôlent également le retour de sourdine, la coupure manuelle et la reconnexion.

[Résultats et scénarios du correctif](v3/capture-epoch.json) · **99 tests Python et 74 tests Node réussis**. Ces 173 tests incluent ceux du premier passage. Les deux parcours du studio sur Chromium 158 ont réussi après relance. Pendant la première exécution, la préécoute avait dépassé le délai de 15 secondes sur une machine chargée. Le test et son délai sont restés identiques. Entrée synthétique et synthèse Flite, reconnaissance et génération de texte remplacées par des doubles.

La vérification ne démontre ni les performances du haut-parleur physique ni le changement de microphone sur téléphone. L’ancien serveur natif ne distingue pas tous les événements retardés. L’application hôte reste inchangée. Les chronométrages du rapport initial ne sont pas recalculés à partir de ces tests.

## Écoute et enregistrement du studio

Le navigateur a joué deux questions de synthèse en français. Nacre demande les plus grandes villes de France puis interrompt Siwis pour demander la capitale. Le navigateur a reçu le dernier bloc de la réponse sur Paris. Il a capturé en parallèle la page et le mixage d’entrée et de sortie. Chromium 158, Linux, machine partagée, interface de 430 pixels de large, Whisper, Qwen et Kokoro locaux, sans résultats partiels. Le navigateur a déclenché la deuxième phrase 720 ms après notification du premier signal de la réponse. Cette commande ne représente pas le début effectif de la seconde voix.

| Prise complète | Fils par moteur | Fin détectée → signal 1 | Fin détectée → signal 2 | Sortie |
|---|---:|---:|---:|---|
| A | 2 | 6 401 ms | 5 485 ms | Décalage variable du mixage, crête trop haute |
| B | 3 | 2 479 ms | 2 369 ms | Vidéo de démonstration, avant correction du texte |
| C | 3 | 11 335 ms | 22 721 ms | Affichage corrigé vérifié. Décalage et pertes pendant la capture |

Les [temps du navigateur](v3/capture-epoch.json) sont les écarts entre événements client. Ces trois captures ne constituent pas une mesure de capacité. La charge varie, les paramètres de capture diffèrent et des tentatives incomplètes avec des arrêts du navigateur, du serveur de modèles ou un délai de réponse dépassé sont exclues. Aucune conclusion causale sur le nombre de fils ou la modification de l’affichage. La prise C a livré le signal attendu, mais la page a mesuré 44,81 secondes pour 37,80 secondes de mixage. Ces écarts empêchent de valider la synchronisation sous charge.

La vidéo B dure environ 14 secondes. La piste audio n’a subi aucune coupe de silence. L’alignement utilise la corrélation des deux questions de référence, avec un décalage global d’environ 30 ms. Sur les deux questions les décalages estimés diffèrent de 15 ms. L’affichage est moins précis, avec 150 ms entre images capturées en médiane. Le compteur de l’appel commence avant l’enregistrement. Depuis la dernière trame d’entrée active, les deux délais sont de 3 000 et 2 896 ms. Le chronomètre n’inclut aucune mesure acoustique du matériel.

À l’écoute de B, les voix ont des timbres proches, la liste s’arrête au milieu d’un mot et les deux attentes sont perceptibles. Le texte a déjà affiché « Lyon, Marseille » avant que la voix ne puisse prononcer ces noms. Le studio regroupe désormais les fragments d’un même tour et marque toute la réponse interrompue. Il ne déduit pas le dernier mot entendu. Le test Chromium local vérifie cette présentation avec deux fragments et une interruption. La transcription « Quels sont les plus grandes villes » contient encore une faute d’accord.

## Corrections observables

- Les anciens tickets du studio ne liaient pas le mode. L’émission exige désormais le mode par défaut. Les essais négatifs couvrent changement de mode, substitution du texte d’aperçu, réemploi du ticket, changement de compte, révocation de l’accès au bot et refus de l’audio direct chez l’hôte.
- Le serveur hôte reçoit uniquement la transcription définitive pour une lecture. Une erreur de sa part ne passe pas au modèle de dialogue. Le retour après coupure est écarté même si l’hôte ignore l’annulation.
- L’ancien contrat natif n’annonce ni le mode ni une fin globale du tour. Le SDK renseigne son mode et permet, sur demande, un retour visuel après traitement des fragments. Le signal local de file vide peut survenir entre deux phrases. Il ne valide aucun acte et ne crée aucun accusé de fin du serveur.
- Dans Chromium 158, substituer une réponse HTTP dans le banc de refus du micro bloquait aussi l’ouverture du WebSocket local. Le serveur sert maintenant `/?noMic=1` avec une politique qui interdit le microphone. La page conserve son origine réelle. Les tests contrôlent l’en-tête, le refus, la préécoute, l’arrêt, le changement de voix puis la dictée dans une session autorisée. Une erreur de capture générique peut être précisée si le navigateur confirme le refus.

## Reproduction du complément

Suivre l’[installation Linux](../README.md#installation-locale-vérifiable-sans-docker) puis la [préparation Playwright](clients.md). Fermer les serveurs de démonstration avant le test de consultation.

```sh
python -W error -m unittest discover -v
node --test tests/sdk*.mjs
python -W error -m examples.unity.check_preview
python -W error -m tests.browser_studio_local
python -W error -m scripts.qualify_host --browser --rounds 3 --out /tmp/voix-clients-serie.json
python -W error -m scripts.qualify_host --browser --rounds 1 --out /tmp/voix-clients-controle.json
```

Les essais physiques, l’authentification de production, la continuité d’identité après changement d’appareil, le réseau d’un opérateur, les écritures dans un logiciel externe et le comparatif à l’aveugle restent ouverts. Le dépôt de l’application Ollobu n’est pas modifié dans ce complément.
