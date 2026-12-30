# Intégrer le SDK Web privé

Le paquet `@ollobu/voice-web` réemploie le [lecteur v1](../sdk.md). Il suffit à une application qui n’a pas encore de lecteur. Pour un appel déjà ouvert par Ollobu, conserver le lecteur et le cookie natifs. Le [plan d’intégration de l’hôte](../integration.md) précise les contrats à préserver.

## Préparer l’archive

Depuis la racine du dépôt avec npm disponible, créer une archive locale dans un répertoire privé.

```sh
out=$(mktemp -d)
npm pack ./sdk --offline --ignore-scripts --pack-destination "$out"
```

Dans le projet Web consommateur, en conservant la variable `out` du même terminal, installer l’archive obtenue.

```sh
npm install --offline --ignore-scripts "$out/ollobu-voice-web-0.1.0-preview.1.tgz"
```

Le [manifeste](../../sdk/package.json) énumère les fichiers du paquet et les points d’entrée autorisés. Aucune dépendance d’exécution npm, aucun modèle et aucune clé ne sont embarqués. Le réglage `private` empêche la publication npm ordinaire. Le dépôt ne donne pas de droit général de redistribution. Toute vente devra couvrir séparément les droits sur le code et sur les voix retenues.

## Monter la route de ticket

L’[exemple aiohttp](../../examples/private_sdk/broker.py) s’intègre au serveur de l’application déjà doté d’une session utilisateur authentifiée. L’application fournit un seul adaptateur asynchrone, `authorize(request, bot_id, mode)`. Il vérifie la session, le compte et l’autorisation d’utiliser ce compagnon dans ce mode à chaque requête. Il retourne la clé du compte lue dans le coffre de l’hôte ou `None` si l’accès est refusé. Ne jamais choisir le compte à partir du JSON du navigateur. Le test [deux comptes](../../tests/test_private_sdk.py) montre un adaptateur local avec identités fictives.

```python
from examples.private_sdk.broker import install_ticket_broker

revoke = install_ticket_broker(
    app,
    origin="https://app.example.test",
    engine="http://127.0.0.1:8765",
    authorize=authorize,
)
```

Renseigner les deux origines sans chemin ni barre finale depuis la configuration du serveur. L’exemple exige HTTPS hors boucle locale. Il demande une origine de navigateur exacte, un JSON non compressé avec longueur annoncée de 1 024 octets au maximum et un consentement booléen positif. Conserver les protections de session et de requête de l’hôte, le cookie sécurisé inaccessible au JavaScript et les limites de débit par compte.

La passerelle publique doit conserver `Origin` et acheminer le WebSocket `/v1/voice/{botId}` vers le studio privé. Ajouter l’origine de l’application dans `VOICE_ORIGINS`. Filtrer les en-têtes de session applicative avant ce relais. Seuls le serveur applicatif et le studio échangent la clé du compte. Prévoir une attribution cohérente au même processus pour l’émission du ticket et l’ouverture WebSocket, car les tickets du studio restent en mémoire.

| Étape | Contrat |
| --- | --- |
| Application | `POST /api/voice/ticket` avec `{"botId":"atelier","mode":"call","consent":true}` et cookie de session de même origine |
| Serveur applicatif | Vérification des droits puis appel privé à `POST /v1/tickets` avec la clé du compte. Délai de six secondes pour la requête complète, sans redirection |
| Retour | `{"ticket":"…"}` uniquement, durée de validité de 30 secondes, usage unique. Réponse `Cache-Control: no-store` |
| Lecteur | Envoi du ticket dans le premier message `hello` du WebSocket. Nouveau ticket à chaque reconnexion. Aucun mot de passe, compte ni ticket dans une URL |

L’exemple couvre les modes `call`, `dictation` et `preview`. Il refuse le mode direct, les paramètres d’identité, le texte libre dans le ticket et les champs inconnus. Le ticket de préécoute couvre la session et permet plusieurs textes. Pour limiter l’autorisation à un seul texte, utiliser le mécanisme de préécoute lié au texte du contrat v1. Le ticket vocal ne donne aucun droit de mission ou de gestion du carnet. Les routes de gestion nécessitent leurs propres contrôles serveur.

## Démarrer depuis le navigateur

Utiliser l’[exemple de démarrage](../../sdk/README.md). Avec les modules sources servis directement par le studio, importer `VoiceClient` et `createTicketProvider` depuis `/sdk/index.mjs`. En application empaquetée, vérifier que le serveur délivre le worklet au bon type MIME et à l’emplacement résolu par le lecteur. La synthèse et la capture doivent être testées après compilation de l’application cible.

Le client borne à huit secondes une demande de ticket, y compris si un fournisseur tiers ignore le signal d’annulation. Fermer explicitement le client au changement de compte, à la déconnexion ou au retrait du consentement. Un refus ou un quota arrête la tentative. Un incident réseau sur un appel déjà établi applique le calendrier de reconnexion v1. Le retrait applicatif bloque les nouveaux tickets. Pour fermer les appels en cours et annuler les tickets existants, exécuter aussi la procédure ci-dessous.

## Révoquer les sessions à la déconnexion

Le serveur de l’application conserve le callback `revoke` renvoyé par `install_ticket_broker`. À la déconnexion, retrouver d’abord dans le coffre la clé du compte rattaché à la session. Retirer les droits de ce compte dans le système consulté par `authorize`, puis appeler `await revoke(key)` depuis le serveur. Le navigateur doit également fermer son lecteur pour libérer immédiatement son microphone. Le callback lève une exception si le service ne confirme pas la révocation. Dans ce cas, conserver le refus de nouveaux tickets et réessayer depuis le serveur avant d’annoncer la fermeture.

L’API privée accepte `POST /v1/me/revoke`, sans corps ni paramètres, avec `Authorization: Bearer <clé du compte>`. La réponse HTTP 200 contient `{"revoked":true}`. L’effet couvre **tous les appareils et compagnons du compte**. Une nouvelle demande de révocation est possible. Le service clôt les WebSockets avec le code 4403 et invalide les tickets inutilisés. Un tel ticket présenté ensuite ferme le socket avec 4401. Une émission encore occupée à lire son corps de requête reçoit HTTP 409. Les préférences, carnets et compteurs de quota sont conservés. Une trame déjà rendue ne peut pas être retirée.

La clé serveur longue durée demeure valide. Pour la désactiver ou la remplacer, intervenir aussi sur la configuration du service. L’effacement des données reste une opération distincte, `DELETE /v1/me`.

Le callback coordonne également les demandes déjà en attente chez l’hôte. Il rejette une décision d’autorisation antérieure à la révocation et attend la fin de toute émission déjà engagée vers le moteur avant d’en annuler le ticket. Un appel direct à l’API du studio ne voit pas ces requêtes encore chez l’hôte. Le verrou et les compteurs d’exemple sont locaux à une instance du courtier et à un processus du moteur. Pour plusieurs instances, distribuer cette coordination et confirmer la révocation sur chaque instance concernée.

## Vérifier hors ligne

```sh
python -W error -m unittest -v tests.test_private_sdk
node --test tests/sdk-private.mjs tests/sdk-package.mjs
```

Le premier test utilise des serveurs HTTP locaux et de véritables tickets et WebSockets v1. Les voix et l’identification de session sont contrôlées pour ces vérifications de droits. Les tests Node couvrent les annulations, les délais, la reconnexion, les erreurs, le contenu de l’archive et son installation dans une application temporaire. Ces contrôles ne qualifient ni le système d’identité de l’application finale, ni le matériel audio des clients.
