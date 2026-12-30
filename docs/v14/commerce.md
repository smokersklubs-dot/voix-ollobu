# V14 · Autoriser et mesurer l’usage par entreprise

Le [bureau de commandes](../v6/entreprises.md) accepte un forfait facultatif par entreprise. Le serveur contrôle les accès et les plafonds. Le relevé sert au suivi interne. Il ne prélève aucun paiement et ne constitue pas une facture.

## Activer le pilote

Sur le serveur, configurer les comptes selon le [guide du SDK privé](../consolidation/sdk.md). Chaque clé de service reste côté serveur. Un client utilise un ticket éphémère. Le client ne choisit ni son entreprise ni son forfait.

Voici un exemple pour un compte fictif déjà défini sous le nom `studio` dans le coffre de clés. L’échéance est le 1er janvier 2028 à 00 h 00 UTC. Utiliser une base de test sur un volume persistant.

```sh
export VOICE_WORKSPACE_JSON='{"studio":{"tenant":"atelier","bot":"demo","role":"operator","order":"O1","status":"packed","daily_calls":50,"plan":{"modes":["call","dictation","preview"],"expires_at":1830297600,"max_parallel":2,"monthly_sessions":500,"monthly_input_seconds":36000,"monthly_preview_chars":4000}}}'
python -m scripts.studio
```

Le même réglage est accepté en [Compose](../../compose.yaml). Redémarrer le service après modification. Un changement de plafond conserve les consommations déjà inscrites. Une limite plus basse peut donc donner un solde nul jusqu’au mois suivant.

- Donner un même `plan` et un même `daily_calls` à tous les membres d’une entreprise. Un champ inconnu, une valeur invalide ou deux forfaits différents dans la même entreprise empêchent le démarrage.
- Les trois plafonds mensuels sont des entiers de 0 à 10¹². Zéro ferme la capacité correspondante. `max_parallel` vaut de 1 à 100 000. `expires_at` est une échéance Unix en secondes. Les modes choisis sont distincts.
- Omettre complètement `plan` conserve le comportement V6. **Ne pas supprimer le forfait pour suspendre un client.** Retirer l’autorisation d’émettre des tickets chez l’hôte et appeler la [révocation](../consolidation/sdk.md) pour chaque compte concerné. Au redémarrage, utiliser une échéance passée ou retirer les accès dans la configuration.

## Que consomme une connexion ?

Les plafonds mensuels sont partagés par les membres d’une entreprise. Le jour et le mois suivent le calendrier UTC. Chaque accès au WebSocket doit passer par les vérifications existantes de consentement, de ticket et de compagnon.

| Limite | Unité et moment du contrôle |
| --- | --- |
| `daily_calls` | Décompte V6 d’un ticket de type appel lors de son émission. Un ticket expiré ou non utilisé reste compté. |
| `max_parallel` | Sessions simultanées dans un seul processus. La limite existante de deux connexions par compte reste en vigueur. |
| `monthly_sessions` | Une admission WebSocket réussie, après validation du mode et de la configuration, avant le message `ready`. Une reconnexion admise compte de nouveau. Un ticket seul ne consomme aucune session mensuelle. Une coupure après admission ne l’annule pas. |
| `monthly_input_seconds` | Une unité avant le premier échantillon de chaque seconde entamée de PCM16 mono à 16 kHz, par session. Un paquet de 20 ms isolé consomme une seconde. Les silences transmis sont inclus. Un micro coupé, une préécoute ou un paquet mal formé ne consomment aucune seconde. Le reliquat expire à la fermeture ou au changement de mois. |
| `monthly_preview_chars` | Nombre de points de code Unicode après suppression des blancs aux extrémités, sur chaque demande de préécoute admise. Une demande trop longue pour le solde est refusée en entier. Une interruption ou un échec ultérieur de la synthèse ne rembourse pas la demande. |

Le nombre d’unités ne prouve ni la qualité du son ni sa lecture physique. Le pilote ne mesure pas le nombre de caractères des réponses en appel, le temps GPU, les jetons LLM ou le tarif d’un opérateur téléphonique. Une session qui traverse minuit le dernier jour du mois garde sa date d’admission et utilise le nouveau budget pour les prochaines entrées.

## Lire les relevés

Depuis le serveur de l’application, utiliser le jeton du compte opérateur dans l’en-tête `Authorization: Bearer …`. Le serveur détermine le périmètre à partir du compte et du compagnon. Les paramètres de requête et les corps de requête sont refusés.

| Route | Réponse |
| --- | --- |
| `GET /v1/usage/{bot}` | Pour le mois courant, `periodStart`, `periodEnd` exclusif, `expiresAt`, `expired`, `modes` et les compteurs `sessions`, `inputSecondsStarted`, `previewCharacters`, `concurrent`. Chaque compteur expose `used`, `limit` et `remaining`. |
| `GET /v1/usage/{bot}/previous` | Pour le dernier mois civil clos, bornes temporelles et trois totaux entiers hors simultanéité. Le plafond actuel n’est pas appliqué rétroactivement. Sans ligne disponible, le serveur répond 404. |

Les dates sont exprimées en secondes Unix. Seul un opérateur du même espace peut lire les agrégats, y compris si le forfait est expiré. Un accès sans identité reçoit 401. Un lecteur ou un compte hors périmètre reçoit 403. Un forfait absent donne 404.

Un accès vocal expiré ou un mode interdit donne 403, un plafond atteint 429 et un stockage indisponible 503. Sur le WebSocket les codes correspondants sont 4403, 4429 et 4409. Une seconde vérification lors de l’admission protège contre deux tickets émis avant l’épuisement du solde. Un refus de quota ne doit déclencher ni connexion automatique avec un autre compte ni achat.

## Persistance, suppression et limites

Le fichier annexe `.desk.db` contient dans `traffic` uniquement l’identifiant d’entreprise, le mois et les trois compteurs. Aucune clé, référence de commande, identité personnelle, transcription ou piste audio n’y est stockée. Une ligne agrégée peut néanmoins renseigner sur un membre d’une entreprise très petite. Elle reste confidentielle. `DELETE /v1/me` révoque les sessions et efface les données personnelles du compte. Le total de l’entreprise subsiste. Les lignes plus anciennes que le mois précédent sont purgées au démarrage puis toutes les heures.

Le budget est inscrit dans SQLite avant de céder la main au transport. Le nombre de connexions simultanées est local au processus et repart à zéro au redémarrage. Utiliser un seul processus par espace pour ce pilote. Ne pas partager le fichier SQLite entre des machines. Les copies de préférences existantes excluent le fichier annexe. Une offre payante exige une source contractuelle de droits, une procédure de sauvegarde cohérente des compteurs et des suppressions, un rapprochement avec la facturation, des essais de charge et une coordination des quotas sur toutes les répliques. Le service d’inférence privé et les hôtes qui ne passent pas par `Workspace` ne relèvent pas de ces compteurs.

## Vérification reproductible

```sh
python -W error -m unittest -v tests.test_metering tests.test_workspace tests.test_learning_roles tests.test_private_sdk tests.test_service
python -m tests.browser_metering
```

Les 11 [tests dédiés](../../tests/test_metering.py) utilisent de vraies connexions locales HTTP et WebSocket et une base SQLite temporaire. Ils couvrent notamment les admissions concurrentes, les limites, le changement de mois, la suppression, la relance, le refus d’accès au stockage et l’expiration. Leurs fournisseurs audio sont contrôlés.

Le [test navigateur](../../tests/browser_metering.py) utilise deux contextes Chromium, le SDK, le courtier de tickets et les synthèses locales FFmpeg/Flite sur deux comptes de deux entreprises. Avec les [mesures du banc](commerce.json), les deux lectures ont été confirmées, respectivement 9 et 10 fragments. Les relevés contiennent 19 et 26 caractères. Chaque demande de ticket supplémentaire reçoit 429. Ce test n’utilise aucun micro et ne vérifie aucun téléphone physique.
