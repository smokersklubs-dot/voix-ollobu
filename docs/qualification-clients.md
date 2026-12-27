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
