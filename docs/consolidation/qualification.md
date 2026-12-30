# Voix-Ollobu · Bilan V4 à V6 sur la branche V8

**28 décembre 2026 · Intégration pilote possible, vente et mise en production à qualifier.** La branche de la [PR #4](https://github.com/smokersklubs-dot/voix-ollobu/pull/4) conserve le moteur V8, le lecteur, les profils et les contrats de l’hôte. Aucun modèle n’a été entraîné, aucune voix privée clonée et aucun service payant appelé.

[Écouter et comparer les langues](langues.md) · [Volume des voix](niveaux.md) · [Apprentissage et rôles](apprentissage.md) · [Installer le SDK](sdk.md) · [Banc iPhone et Samsung](../v8/mobile.md)

## Ce que l’on peut intégrer aujourd’hui

| Lot | Changement vérifié | Limite |
| --- | --- | --- |
| V4 · voix | 15 profils français Kitten. Sur deux phrases hors étalonnage, l’écart de volume entre voix passe de 10 à 3 LU et de 10 à 2,7 LU. Même longueur du signal. | L’égalité de niveau ne garantit ni naturel ni émotions justes. |
| V5 · apprentissage | L’opérateur peut valider sa propre règle. Le lecteur garde le refus, le retour arrière et l’effacement. Rôle contrôlé par le serveur. | Une règle validée concerne un seul carnet. Les évaluations de satisfaction du banc sont simulées. |
| V6 · intégration | Paquet Web privé installable hors ligne, émission de tickets courts à usage unique et révocation du compte, sans clé longue dans le navigateur. | L’exemple couvre un courtier et un processus vocal. La coordination des répliques reste à développer. |
| Langues | 66 profils synthétisés et réécoutables. 53 textes identiques après normalisation sur une phrase par langue. | FR, EN et mandarin au studio. ES, IT, PT-BR et HI sont optionnels sur le service d’inférence. |
| Compagnons | Les événements du lecteur et les protections du silence V8 sont conservés. Le gain ne décale pas les repères. | [Les visèmes](../v8/visemes.md) restent à comparer au mouvement des personnages dans les applications finales. |

### Intégration à l’application

Les [adaptateurs existants](adaptateurs.json) ont été chargés depuis sept modules TypeScript de l’application, avec Node 24, sur la boucle locale. Le test a lu 54 profils, demandé un WAV et un flux pour Amélie et Théo, fermé un consommateur, réutilisé le serveur et retranscrit les mots de la même phrase avec Whisper Small Q5_1. Le premier fragment est arrivé en 437 et 219 ms. Ces deux chiffres mesurent uniquement la demande de synthèse jusqu’à la réception du premier fragment. Le test ne lance pas l’application complète. Le dépôt contient les empreintes des modules exécutés, sans copie de leur source.

Dans l’hôte, garder le lecteur Ollobu déjà en place et ses adaptateurs d’inférence. Pour une application tierce dépourvue de lecteur, suivre le [guide du paquet](sdk.md). La publication npm est désactivée. Le contrôle [dans Chromium](navigateur.json) a reçu, rendu et confirmé 11 fragments Flite et 12 fragments Théo. La fermeture lors du retrait d’accès renvoie 4403, le rejeu du ticket 4401 et la nouvelle demande 403. Retirer d’abord le droit chez l’hôte puis appeler `await revoke(key)`. Ce retrait déconnecte tout le compte, préserve ses données et ne remplace pas la rotation de la clé de service.

[Deux comptes](host-multi.json) ont reçu des statuts différents pour une même question synthétique avec un stockage de test SQLite. [Quatre demandes de suivi](commandes.json) ont obtenu le statut attendu, en 890, 511, 612 et 1 179 ms jusqu’au début du rendu. Le test exerce des données locales et une mission de test. Aucun ordre réel n’a été émis.

### Compréhension et confidentialité

La [dictée d’essai](dictee.json) utilise une boucle WebSocket, Siwis, Amélie et Whisper. Trois corrections simulées avant et zéro pendant l’essai sur trois répétitions, y compris après redémarrage. Le second compte conserve « du pont ». Le pont au sens littéral est préservé. La règle reconnaît le contexte « dorure » ou « dorures » sans modifier le nombre grammatical, le prix ou la quantité. Une passe de développement avait donné le pluriel. Sur le dernier essai les deux signaux ont donné le singulier. La transcription reste modifiable et distincte de l’appel.

Dans l’appel de contrôle Siwis → Whisper → Qwen → Théo, le rendu a été confirmé à 2 882,9 ms selon la mesure propre à ce scénario, puis l’avis de test a été effacé. Les procédures reproductibles sont dans [l’apprentissage](apprentissage.md) et les [tests du SDK](sdk.md).

## Latence en dialogue

| Série | Tours | Médiane | P90 | Départs sous 800 ms |
| --- | ---: | ---: | ---: | ---: |
| [Référence V7](../v7/conversation.json) | 16 | 1 295 ms | 2 010 ms | 3 |
| [Relevé V8 précédent](../v8/conversation.json) | 16 | 966 ms | 1 721 ms | 6 |
| [Nouveau relevé](conversation.json) | 16 | 920,5 ms | 1 750 ms | 3 |
| Dont génération Qwen | 12 | 1 105,5 ms | 1 750 ms | 1 |
| Ensemble hors demandes de précision | 14 | 981 ms | 1 750 ms | 2 |

Même corpus synthétique, versions et paramètres contrôlés par [le comparateur](../../scripts/score_v8.py). Sur Linux, Chromium 158 mesure les notifications de niveau entre la dernière activité d’entrée et le premier rendu logiciel significatif, silence de fin compris. Les 16 lectures ont été confirmées, avec un maximum de 2 130 ms. La médiane est inférieure de 45,5 ms au relevé V8, le P90 augmente et moins de tours passent sous le seuil. Une seule passe sur CPU partagé ne permet pas d’attribuer cette variation au réglage de niveau.

**Le critère strict échoue** avec le code 2 et [require800Met à faux](bilan.json). Une clarification rapide ne compte pas comme une réponse utile. La qualité sémantique pose aussi problème. Le petit modèle a attribué *Les Misérables* à Émile Zola au lieu de Victor Hugo et le transcripteur a mal découpé « plat typique ». Le service de dialogue de démonstration ne doit pas prendre de décision commerciale.

Avec un retard injecté de 320 ms et des fournisseurs contrôlés, l’interruption locale a suspendu le lecteur en 42 ms après le premier événement d’entrée. La confirmation distante est arrivée à 384 ms. Aucune sortie résiduelle mesurée entre 110 ms et cette confirmation. Ce cas ne mesure pas un haut-parleur physique ni l’annulation d’écho en salle.

## Reproduire et décider

Le [premier passage GitHub](https://github.com/smokersklubs-dot/voix-ollobu/actions/runs/52261942665) a réussi, avec un test dépendant d’un modèle omis sur le runner. En local, les 269 tests Python, y compris ce scénario, et les 130 tests Node de ce passage ont réussi. Les essais de modèles ci-dessus sont distincts de la CI hébergée. Les rapports contiennent des phrases synthétiques de test et aucune captation d’utilisateur.

```sh
python -W error -m unittest discover -v
node --test tests/sdk*.mjs
python -m tests.browser_private_sdk
SDK_MODELS=1 python -m tests.browser_private_sdk
python -m tests.browser_duplex_delay
python -m tests.browser_echo
python -m tests.browser_learning_call
python -m scripts.learning_demo --out /tmp/voix-dictee.json
python -m scripts.qualify_host --browser --rounds 2 --out /tmp/voix-hote.json
MISSION_TEST=1 STATUS_PAIRS=2 STATUS_REPORT=/tmp/voix-statut.json python -m tests.browser_status
python -m tests.browser_telephones
python -m scripts.score_v8 docs/v7/conversation.json docs/consolidation/conversation.json --require-800
```

Pour exécuter les adaptateurs, passer à `python -m scripts.check_ollobu` le chemin d’une copie locale de confiance de l’hôte avec son arborescence `server/src`. Node exécute ses modules. Pour rejouer la mesure de dialogue, reprendre le [protocole V8](../v8/qualification.md) en choisissant une nouvelle destination `DIALOGUE_REPORT`. Pour le studio hors ligne, voir le [générateur](langues.md). Les vues mobiles et les deux profils Chromium du banc Web ne prouvent aucun essai sur matériel réel.

### Conditions restantes avant vente

1. Raccorder le vrai service de dialogue et l’identité de préproduction. Vérifier autorisations et confirmations sur les outils métier, annulation et absence de texte tardif. Prévoir des essais de charge, rotation des secrets, déconnexion sur plusieurs instances et restauration.
2. Mesurer des conversations nouvelles et des réseaux variables par langue. Vérifier délai de réponse utile, compréhension des nombres, bruit, accents et préférences humaines à l’aveugle. Tester les variantes d’intonation et les visèmes sur les personnages existants.
3. [Associer les appareils](../v8/mobile.md) puis récupérer les deux bilans exportés. Vérifier Safari, Chrome, puis les applications natives, les permissions refusées, l’écho, Bluetooth, les coupures réseau, le verrouillage et la reprise. Aucun téléphone physique n’a été utilisé ici.
4. Si la téléphonie publique est retenue, qualifier le [pont Asterisk](../telephonie-v6.md) avec un opérateur autorisé. Aucun appel vers un numéro réel n’a été effectué.
5. Finaliser les droits sur chaque composant distribué, les conditions commerciales, la suppression des données et le contrat de support. Le statut de cette branche reste expérimental.
