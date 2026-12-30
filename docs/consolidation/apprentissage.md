# Apprentissage vocal en entreprise

Le carnet reste personnel. Chaque compte gère ses observations et ses propositions pour un compagnon donné. Deux opérateurs du même atelier ne voient pas les carnets l’un de l’autre. Une correction s’applique uniquement à son compte, son compagnon, sa langue et son mode.

## Qui peut décider

Dans le [studio d’entreprise](../v6/entreprises.md), le serveur reprend le rôle configuré dans `Workspace`. À chaque décision, il vérifie l’entreprise, le compte, le compagnon et le rôle avant et après réception du corps de la requête. Si un lecteur devient opérateur entre ces vérifications, il doit soumettre une nouvelle décision. Le client ne fournit aucun rôle. Le consentement à l’apprentissage reste distinct de l’accès au microphone.

| Action sur son propre carnet | Lecteur `reader` | Opérateur `operator` |
| --- | --- | --- |
| Activer par consentement, consulter le bilan, donner son avis et signaler une correction | Oui | Oui |
| Refuser une proposition ou revenir à l’ancien réglage | Oui | Oui |
| Valider une proposition, lancer l’essai ou garder le réglage | Non | Oui |
| Retirer son consentement et effacer ses données | Oui | Oui |

Les [conditions de preuve et d’essai](../../APPRENTISSAGE.md) restent en vigueur. Passer au rôle de lecteur empêche toute nouvelle validation et toute conservation d’un essai. Les réglages déjà appliqués restent en place, avec retrait et effacement possibles. Pour retirer tous les réglages appris, choisir **Désactiver et effacer l’apprentissage**. L’opérateur ne peut pas appliquer une proposition chez un lecteur, même avec son identifiant.

Le studio autonome conserve les décisions individuelles. Un hôte personnalisé qui ne passe pas par `Workspace` maintient son propre contrôle d’accès et doit définir sa politique pour les comptes d’entreprise. Ce changement ne crée ni diffusion entre comptes, ni console de supervision des carnets privés.

## Contrat HTTP

Les réponses de `GET` et `POST /v1/learning/{bot}` indiquent le droit de décision dans `canDecide`, y compris quand le carnet est désactivé. Les champs `canApply` et `canKeep` tiennent aussi compte de ce droit. Le studio retire les commandes inaccessibles dès que le rapport est actualisé.

En cas d’envoi de `accept`, `apply` ou `keep` sans ce droit, le serveur répond **403** avant de chercher la proposition. Actualiser le carnet après ce refus. Un opérateur autorisé qui présente une proposition disparue ou étrangère à son compte reçoit **409**. Aucun accès à un autre compte n’est accordé.

## Vérification

Depuis la racine du dépôt, après installation des dépendances du studio, exécuter les suites suivantes.

```sh
python -W error -m unittest -v tests.test_learning_v5 tests.test_learning_roles tests.test_workspace tests.test_host
node --test tests/sdk-learning-roles.mjs
```

Le [test des rôles](../../tests/test_learning_roles.py) utilise quatre comptes de deux entreprises, de vraies connexions HTTP et WebSocket et SQLite sur disque. Un transcripteur de test fournit la même phrase à chaque compte. Les scénarios couvrent la révocation d’un droit pendant une requête, le redémarrage, la correction privée, le refus, le retrait et la suppression. Les [tests du studio](../../tests/sdk-learning-roles.mjs) vérifient les boutons et le refus côté serveur avec des réponses HTTP simulées dans Node.
