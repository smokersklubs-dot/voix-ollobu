# Contrat HTTP et WebSocket v1

[SDK Web privé et révocation du compte](consolidation/sdk.md) · [Droits de décision du carnet](consolidation/apprentissage.md) · [Langues supplémentaires de l’inférence privée](consolidation/langues.md)


[API du bureau de commandes, consentement, permissions et quotas](v6/entreprises.md)

## Studio sur la boucle locale

Utiliser la même origine pour la page et le socket. Les données JSON sont en UTF-8. Les requêtes protégées portent l’en-tête `Authorization: Bearer <clé locale>`. La clé permanente ne circule jamais dans une URL. En intégration hébergée, un serveur de confiance doit émettre les tickets en vérifiant lui-même la session, le compte et l’accès au compagnon. L’application Ollobu utilise ses propres cookies et ses propres autorisations.

| Méthode et route | Autorisation | Résultat |
|---|---|---|
| `GET /healthz` | Locale | État du processus et version |
| `GET /v1/voices` | Locale | `voices[]`, `stt`, `llm`, `direct`. Une voix disponible indique un moteur détecté ou configuré. Seule une préécoute aboutie prouve une synthèse |
| `POST /v1/tickets` | Clé et consentement | Entrée `{"botId":"demo","consent":true,"mode":"call"}`. Sortie `{ticket,account,preferences}`. Durée de 30 secondes, une utilisation |
| `GET /v1/me/{botId}` | Clé | Réglages du compte et du compagnon, ou objet vide |
| `GET /v1/learning/{botId}`, `POST /v1/learning/{botId}` | Clé | [Suivi facultatif et décisions](#apprentissage-facultatif) |
| `DELETE /v1/me` | Clé | Effacement des préférences et des carnets du compte, invalidation de ses tickets et fermeture des sessions. La clé de configuration subsiste |
| `GET /v1/metrics` | Clé | Connexions courantes et compteurs du compte depuis le lancement, sans contenu vocal |
| `GET /v1/voice/{botId}` | Ticket dans le premier message | Passage en WebSocket, texte JSON et binaires audio |

Les erreurs HTTP 400, 401, 403 et 429 signalent respectivement un format invalide, une clé absente ou invalide, un consentement ou une origine refusés, et un dépassement de quota. L’identifiant du compagnon tient sur 1 à 80 caractères ASCII alphanumériques, tirets et tirets bas. Le studio ne résout jamais cet identifiant en agent réel.

### Portée des tickets

L’application hôte authentifie la personne et contrôle ses droits avant de demander un ticket au moteur. Le navigateur ou Unity reçoit uniquement la valeur de `ticket`. Une nouvelle émission est nécessaire après une reconnexion. La clé de service donne accès aux fonctions de gestion du compte et reste sur le serveur.

- `mode` lie la session à `call`, `dictation` ou `preview`. Pour le mode expérimental d’audio direct, autoriser aussi `direct: true` à l’émission. Le client ne peut pas changer ces choix dans son message d’ouverture. Un désaccord ferme le socket avec 4403 et consomme le ticket.
- Un ticket `preview` peut aussi fixer un `text` non vide de 360 caractères au plus. Le serveur compare le condensat du texte UTF-8 exact, espaces compris. La première demande autorisée épuise ce droit. Une substitution ou une répétition ferme le socket avec 4403. Les paramètres de timbre et de style restent réglables. Filtrer les voix par contrat dans la passerelle si nécessaire.
- Le mode est obligatoire par défaut, y compris dans Compose et `scripts.studio`. Seule une instance démarrée avec `VOICE_REQUIRE_SCOPE=0` et sans hôte accepte aussi les anciens tickets locaux sans mode, plus permissifs. Réserver cette compatibilité aux essais. Un hôte de lecture connecté exige toujours le mode et interdit l’audio direct.
- L’[exemple de consultation](clients.md) utilise `llm="host"`. Seul le tour définitif ordinaire de l’appel appelle `VoiceHost.read`. Aucun droit d’écriture n’est associé à ce ticket. La métrique `hostMs` est le temps cumulé depuis la décision de fin de tour à la réception de la réponse applicative. En cas d’échec, `call.hostFailed` ou `call.timeout` ne révèlent pas les détails internes.

### Ouverture

Après le passage en WebSocket, envoyer dans les six secondes un seul message de ce type.

```json
{"type":"hello","ticket":"<ticket>","sampleRate":16000,"mode":"call","lang":"fr","voice":"ff_siwis","speed":1,"style":"warm"}
```

Le mode est fixé pour la connexion. Les langues sont `fr`, `en`, `zh` et `auto`. Les variantes régionales sont ramenées au code principal. Le débit est compris entre 0,7 et 1,4. Les styles `neutral`, `warm`, `calm` et `lively` modulent le rythme et, selon le moteur, la hauteur, le niveau et les pauses. Ce réglage ne constitue pas un contrôle neuronal complet d’une émotion.

Le serveur répond par `ready` avec `callId`, `mode`, `stt`, `tts`, `llm`, `voice`, `captureAck:true`, `captureEpoch:0` et `manualAck:true`. En appel et dictée, envoyer ensuite des blocs binaires PCM16 signé little-endian mono 16 kHz, idéalement 640 octets toutes les 20 ms, sans entête WAV. Le serveur accepte les multiples de deux octets jusqu’à 6 400 octets par bloc. Il répond `capture_ready` puis `listening` avec le cycle courant après la première trame valide hors sourdine. Le [SDK](sdk.md#confirmation-du-microphone) produit une seule confirmation locale.

Lorsque `ready.captureEpoch` vaut zéro, le client peut numéroter les commandes `mute` et `interrupt` avec le champ `captureEpoch`. Chaque numéro fourni doit être un entier strictement supérieur au précédent et inférieur à 2⁵³. Un numéro invalide ferme la connexion avec le code 4400. Par exemple, après une coupure du micro au cycle 1 puis une reprise au cycle 2, attendre `capture_ready` du cycle 2. Le champ `ack` de `barge_in` acquitte séparément l’interruption. Le cycle repart de zéro sur une nouvelle connexion. Les clients v1 antérieurs peuvent omettre ce champ.

### Échanges

| Sens | Événement | Traitement |
|---|---|---|
| Client vers serveur | `configure` avec une partie de `lang,voice,speed,style,profile` | Réglages validés, réponse `configured`. Une proposition déjà produite termine avec sa voix |
| Client vers serveur | `preview` avec `text` | Mode `preview` uniquement, 1 à 360 caractères, aucun micro et aucun dialogue |
| Client vers serveur | `mute` avec `on`, `interrupt` | Interruption immédiate côté SDK, corrélation de l’entier `ack` par `barge_in`. La sourdine coupe la capture |
| Client vers serveur | `rendered` puis `played` avec `id` | Premier bloc traité, puis dernier échantillon de ce WAV. Un crédit par WAV, libération dans l’ordre |
| Client vers serveur | `bye` | Fermeture, annulation et libération du micro |
| Serveur vers client | `vad` | `speaking` et `sampleMs` sur l’horloge PCM de capture, `pauseMs` à la fin du tour |
| Serveur vers client | `partial`, `final`, `draft`, `reply` | Hypothèse provisoire, transcription d’appel, brouillon de dictée, proposition de réponse. Les hypothèses ne partent jamais au modèle de dialogue |
| Serveur vers client | `audio` | `id,text,mime,ms,voice,phonemes` puis exactement une trame binaire WAV PCM16 mono. Légende une fois par proposition |
| Serveur vers client | `barge_in` | Annuler décodages, audio en attente, visèmes et texte provisoire du tour précédent |
| Serveur vers client | `metrics` | Millisecondes cumulées depuis la décision de fin de tour ou la demande d’aperçu. Les étapes absentes ne sont pas déduites |
| Serveur vers client | `drained` | Tous les WAV ont reçu leur crédit de fin. `renderConfirmed` précise si un rendu a aussi été signalé |
| Serveur vers client | `notice` | `key` et, en cas de repli, `provider` et `voice`. Consulter le message avant de relancer une action |

Chaque événement de session porte un numéro `turn` monotone et un `atMs` issu de l’horloge monotone du serveur. Un nouveau socket démarre une autre chronologie. Ne jamais soustraire l’horloge du serveur de celle du client. L’événement SDK `signal` provient exclusivement du graphe de rendu local. Les lettres IPA éventuellement présentes dans `phonemes` sont accompagnées d’un `startMs` relatif au WAV. Le serveur hôte peut fournir une piste `visemes` version 1 validée. Les annonces de rendu d’un client ne constituent pas une preuve de facturation.

Les principaux codes de fermeture sont 4400 pour un message incorrect, 4401 pour un ticket absent, expiré ou consommé, 4403 pour une révocation, 4408 pour une inactivité, 4409 pour un STT absent et 4429 pour une limite dépassée. Le SDK tente une reprise bornée sur les fermetures réseau temporaires avec un ticket neuf. Les erreurs `call.sttFailed`, `call.llmFailed`, `call.ttsFailed`, `call.timeout`, `call.noSpeech`, `call.rateLimited` et `call.fallback` n’exposent aucun message brut de fournisseur.

### Compléments V2

Le champ `style` d’une réplique indique la consigne retenue au début de la prise. Un changement confirmé pendant le tour prend effet au tour suivant. Les valeurs sont `neutral`, `warm`, `calm` et `lively`. La réponse d’aperçu utilise le style choisi à son lancement. Le texte dicté reste indépendant du style.

Dans les métriques d’un appel, `pauseMs` mesure la période silencieuse comptée avant la décision. `sttWorkMs` et `sttOverlapMs`, lorsqu’ils existent, indiquent respectivement la durée d’une transcription anticipée réutilisée et sa part effectuée avant la décision. `sttMs` est le délai restant après cette décision. Il peut s’arrondir à zéro si la transcription est déjà prête. Le SDK chronomètre séparément la sortie. Le studio calcule aussi `inputToSignalMs` sur l’horloge du navigateur.

## Interface privée des modèles

Cette surface est réservée au réseau d’inférence. Elle rejette les requêtes avec un en-tête Origin. Les chemins reproduisent les contrats consommés par Ollobu. Ils ne constituent pas une implémentation complète d’une API tierce.

| Route | Entrée | Sortie |
|---|---|---|
| `GET /health` | Aucune | Processus et indicateurs de chargement par décodeur, synthèse et dialogue |
| `POST /inference` | Multipart, champ `file` WAV PCM16 mono 16 kHz, `language`, jusqu’à 60 s au format canonique. Le studio balise les demandes provisoires avec `X-Ollobu-Partial: 1` | Objet `text,language`. Chaque requête est décodée sans contexte antérieur |
| `GET /v1/audio/voices` | Aucune | Voix neuronales simples proposées et voix par défaut |
| `POST /v1/audio/speech` | `input,voice,speed,response_format,stream`. 1 à 1 000 caractères | WAV ou PCM16 LE mono 24 kHz. En flux PCM, le calcul se fait par propositions sur les entrées longues |
| `POST /v1/chat/completions` | Historique borné de messages texte, uniquement si Qwen est activé | Fragments SSE `choices[0].delta.content` puis `[DONE]`. Le modèle, la limite de tokens et l’absence d’outils sont imposés par le serveur |


Le catalogue interne annonce `ff_nacre` pour respecter la convention du client Kokoro d’Ollobu. Le serveur accepte également l’identifiant du studio `fr-nacre`. Pour le français, la route de synthèse applique la diction à l’entrée. Le studio envoie `X-Ollobu-Diction: ready` après ce traitement pour éviter de répéter les transformations. Ce champ ne confère aucun privilège.

### Extensions V3

Le champ optionnel `profile` de `hello` et de `configure` accepte `auto`, `bright`, `calm`, `focused` et `gentle`. Le profil explicite règle le comportement visuel et les consignes du dialogue local. Les consignes associées sont respectivement le style courant, dynamique, calme, neutre et chaleureux. Le style de diction reste indépendant de ce choix. Le champ est persistant pour le compte et le compagnon. Les anciennes sauvegardes sans profil sont acceptées.

Après `final`, le studio peut émettre `control` et un `name` parmi `contact`, `stop`, `repeat`, `help`, `identity`. Cette décision ne déclenche aucun outil. Une commande doit correspondre à la totalité de la phrase normalisée, dans la langue du tour. Une interruption vocale courte et explicite peut ainsi laisser le silence. Les réponses aux commandes ne sont pas ajoutées à la mémoire. Une répétition reprend les dernières propositions entièrement acquittées, dans la limite de 400 caractères. Le chronomètre `controlMs` remplace `firstTokenMs` pour ces commandes prédéfinies. La dictée ne passe jamais dans ce routeur.

Le mode audio direct exige `direct:true`, `mode:"call"`, `lang:"en"` dans le premier message et le service local explicitement configuré. Le SDK accepte les mêmes options. Il garde les mêmes événements de transport, de rendu et de coupure. Pas de sous-titres ni d’historique. La voix est fixe, `configure` est refusé. Ne jamais substituer le dialogue textuel après un échec. La diffusion commence seulement après le retour de la réponse complète du modèle. La durée d’entrée maximale est de 12 secondes avec le silence et la marge de détection. Les codes `call.directFailed` et `call.directLong` signalent un calcul impossible ou une entrée trop longue.

Sur le réseau d’inférence interne uniquement, `POST /internal/direct` échange un WAV canonique mono PCM16 16 kHz contre un WAV mono PCM16 24 kHz. Une seule inférence simultanée, échec explicite si le moteur est occupé. La variable serveur `VOICE_DIRECT_URL` définit la base locale, `VOICE_DIRECT_DIR` sur le worker active la route avec des poids séparés. Le catalogue indique la configuration de la passerelle. Exiger un essai d’inférence et le reçu du lecteur pour la qualification réelle.

## Pilote V4, compatibilité de la version 1

Le champ `voice` accepte notamment `ff_amelie` et `fm_theo` avec `lang: "fr"` si le [pack Pico](kitten-fr.md) est actif. Les anciennes voix restent disponibles. Pour le serveur Ollobu, réutiliser le service privé existant sur son réseau de confiance, avec `GET /v1/audio/voices` et `POST /v1/audio/speech`. Le catalogue n’est pas une preuve de lecture.

Un même tour peut produire plusieurs messages `metrics`. Fusionner les propriétés présentes par tour et par session. Un premier relevé peut arriver dès `firstTokenMs`, avant le premier fragment prononçable ou la synthèse. La présence d’un relevé intermédiaire ne clôt jamais le tour.

| Champ facultatif | Interprétation en millisecondes |
|---|---|
| `sttQueueMs`, `sttComputeMs` | Attente et exécution chez le fournisseur de transcription. Ce travail peut commencer pendant la pause. Ne pas additionner ces durées au délai résiduel `sttMs`. |
| `firstReplyMs` | Première partie de réponse destinée à être prononcée, depuis la fin de tour détectée. |
| `replyToAudioMs` | Différence entre `firstAudioMs` et `firstReplyMs` du même tour. |
| `inputToSignalMs` | Calcul local du studio, de la dernière trame micro active au premier signal dans le graphe. Ce champ ne provient pas de l’API du serveur. |

Lorsque la file de transcription est occupée, le service de modèles peut omettre un résultat provisoire. Il conserve les demandes finales. Un événement `ready` établit le contrat de session. Attendre la confirmation de réception audio avant d’afficher que le microphone est écouté.

## Apprentissage facultatif

Les deux opérations `GET` et `POST /v1/learning/{botId}` utilisent le même compte Bearer que le studio. L’application hôte peut restreindre le compagnon au moyen de `VoiceHost.allows`. Un ticket vocal ne permet pas de lire le carnet ou de valider une décision. L’API accepte uniquement les actions et les champs ci-dessous. Elle n’accepte aucun texte de dictée, prix, réglage de partage, nom de fichier ou désignation de compte dans le corps.

| Action JSON | Effet |
|---|---|
| `{"action":"enable"}` | Activer le suivi des prochains tours du compte et du compagnon après un consentement distinct. Un second envoi conserve le carnet. |
| `{"action":"feedback","id":"<tour>","satisfied":true}` | Enregistrer l’avis positif ou négatif pour un tour. |
| `{"action":"feedback","id":"<tour>","correction":"dupont"}` | Choisir le code proposé dans `recent[].candidates`. Avis et correction peuvent être envoyés ensemble. Le code `incorrect` signale une substitution automatique erronée, s’il est proposé. |
| `{"action":"accept","id":"<proposition>"}` | Valider une proposition sans la lancer. Les diagnostics de langue et de lenteur de dictée restent à tester hors ligne. |
| `{"action":"reject","id":"<proposition>"}` | Refuser et conserver la décision. |
| `{"action":"apply","id":"<proposition>"}` | Lancer un essai validé et mémoriser le bilan de référence. Un seul essai actif par compte et compagnon. |
| `{"action":"keep","id":"<proposition>"}` | Conserver la règle testée si cinq tours comparables ont été mesurés. |
| `{"action":"rollback","id":"<proposition>"}` | Retirer une règle en essai ou gardée. |
| `{"action":"erase"}` | Révoquer le consentement, effacer le carnet et les réglages par langue. La préférence générale reste disponible. |

Chaque opération réussie renvoie le même objet que `GET`. Hors consentement, les tableaux sont vides. `scope` désigne le compagnon de l’utilisateur authentifié.

```json
{"enabled":false,"scope":"atelier","weekly":[],"monthly":[],"proposals":[],"recent":[]}
```

- `recent` liste au plus dix observations avec `id`, heure UTC `at`, `lang`, `mode`, `satisfied`, `correction`, `candidates`, `applied`, `latencyMs` et `editable`. L’identifiant opaque correspond au champ facultatif `learningId` des événements `draft` et `final`. Le serveur le génère seulement pour une transcription finale éligible. Un changement de révision invalide les retours du tour précédent. Les aperçus et le mode audio direct sont exclus.
- `weekly` et `monthly` regroupent les observations des 7 et 30 derniers jours par langue et mode. Chaque groupe contient `turns`, `corrections`, `ratings`, `positive`, `measured` et `latencyMs` (moyenne des valeurs disponibles, sinon `null`). Un avis absent ne compte ni comme positif ni comme négatif.
- `proposals` expose `id`, `kind`, `label`, `lang`, `mode`, `proofs`, `status`, les groupes `before` et `after`, le drapeau de retrait `automatic` et les actions actuellement permises `canApply`, `canKeep`, `canRollback`. États possibles `pending`, `accepted`, `rejected`, `trial`, `kept`, `rolled_back`. La proposition peut disparaître si les preuves expirent avant décision.
- `GET /v1/me/{botId}?lang=fr` demande les réglages par langue. Les choix `en`, `zh` et `auto` sont aussi permis. Sans réglage par langue, la réponse reprend la dernière préférence générale. `DELETE /v1/me` révoque les sessions, efface les préférences et tous les carnets actifs du compte.

Les conflits de phase, votes déjà soumis, codes non proposés pour ce tour et identifiants absents du périmètre retournent HTTP 409. Relire le carnet avant de décider. Les paramètres inconnus ou mal formés retournent 400. La limite du carnet est de 120 demandes par compte et par minute. Les diagnostics n’exécutent aucun script distant. Voir les [critères de retrait](../APPRENTISSAGE.md).
