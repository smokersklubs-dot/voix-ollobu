# SDK Web Audio

[SDK des missions internes et exemple de branchement](v6/entreprises.md)

Le module ES `/sdk/voice.mjs` fonctionne sans paquet npm. Servir aussi `/sdk/companion.mjs` et `/sdk/audio-worklet.mjs` depuis la même origine, avec un type MIME JavaScript. Le client de démonstration complet est dans [studio.js](../demo/studio.js). Pour les applications déjà équipées d’Ollobu, voir [le plan d’intégration](integration.md).

## Appel local

Appeler `start()` dans le gestionnaire du geste de l’utilisateur. Le navigateur doit permettre HTTPS ou une boucle locale et l’utilisation du micro. Le champ `consent` reflète un choix positif de l’utilisateur. Cet accord porte sur la session, sans droit de clonage.

```js
import { VoiceClient } from '/sdk/voice.mjs';

let session;
document.querySelector('#start').onclick = async () => {
  if (session) return;
  const consent = document.querySelector('#consent').checked;
  const status = document.querySelector('#state');
  const current = new VoiceClient({
    botId: 'demo', mode: 'call', consent,
    key: document.querySelector('#key').value,
    lang: 'fr', voice: 'ff_siwis', speed: 1, style: 'warm',
    onEvent(e) {
      if (session !== current) return;
      if (e.type === 'suspended' || e.state === 'reconnecting') status.textContent = 'Reconnexion…';
      if (e.type === 'muted' || e.type === 'interrupted') status.textContent = 'Micro en pause';
      if (e.type === 'ready') status.textContent = 'Micro en vérification';
      if (e.type === 'listening') status.textContent = 'Micro confirmé';
      if (e.type === 'error') status.textContent = e.message;
      if (e.type === 'status' && e.state === 'closed') session = null;
    }
  });
  session = current;
  try { await current.start(); }
  catch (error) { status.textContent = error.message; }
};
document.querySelector('#interrupt').onclick = () => session?.interrupt();
document.querySelector('#stop').onclick = () => session?.close();
window.addEventListener('pagehide', () => session?.close());
```

L’exemple suppose une voix française activée sur le serveur. Interroger `GET /v1/voices` avant de proposer un identifiant. La clé de test saisie par l’opérateur reste en mémoire. Dans une intégration hébergée, remplacer l’option `key` par `getTicket(body, signal)`, une fonction asynchrone du serveur applicatif qui déduit le compte de la session connectée, valide son droit sur `body.botId` et retourne uniquement la chaîne du ticket éphémère. Le fournisseur doit respecter le signal d’annulation. Le SDK ne persiste aucun jeton. Garder les secrets de service hors du navigateur.

Les nouvelles demandes `POST /v1/tickets` et celles confiées à `getTicket` incluent `botId`, `consent: true`, `mode` et, pour l’audio direct uniquement, `direct: true`. Transmettre ces champs au service après contrôle de la session et des droits. Le mode du ticket doit correspondre au `hello` de la connexion. Un ticket vocal ne confère aucun droit d’écriture dans une autre application. La connexion native utilise toujours le cookie de l’hôte et ne demande aucun ticket du studio.

## Modes et commandes

| Commande ou option | Effet |
| --- | --- |
| `await client.start()` | Résolution sur `ready`. La confirmation du microphone arrive séparément avec `listening`. |
| `mode:'preview'`, puis `client.preview(texte)` | Préécoute sans demande de micro. Attendre `drained` et la preuve de rendu avant de valider la lecture. |
| `mode:'dictation'` | Réception de `partial` puis `draft`. Écrire dans un champ éditable. Le SDK n’envoie aucun brouillon au chat. |
| `client.interrupt()` | Purge du rendu, des décodages et des trames en attente. L’accusé `barge_in` autorise le tour suivant. |
| `client.mute(true)` ou `false` | Coupe ou rétablit la piste. Attendre une nouvelle confirmation de capture à la reprise. |
| `client.configure({lang,voice,speed,style,profile})` | Paramètres v1 pour la suite de l’échange. Les options omises restent inchangées. |
| `inputId`, `await client.setInput(id)` | Périphérique obtenu via `navigator.mediaDevices.enumerateDevices()`. Un remplacement actif coupe puis réarme la capture sur la même connexion. En v1, le tour est interrompu. |
| `outputId`, `await client.setOutput(id)` | Routage via `AudioContext.setSinkId` si disponible. Sinon, utiliser le sélecteur système. |
| `pauseWhenHidden` | Met la session en pause quand la page disparaît. Activé par défaut pour les navigateurs identifiés comme iOS, iPadOS ou Android. Un hôte peut le fixer explicitement. |
| `client.close()` | Ferme le socket, coupe les pistes, libère le contexte et annule les reprises. Créer un nouveau client pour chaque nouvel appel. |

Sur une perte temporaire du WebSocket après `ready`, le SDK réessaie après 0,5, 1, 2, 4 puis 8 secondes. En v1 chaque tentative demande un nouveau ticket. Une révocation, une autorisation refusée, un départ de page (`pagehide`) ou une fermeture volontaire arrêtent le client. La préécoute désactive la reconnexion par défaut.

### Interruptions mobiles et casque

Après `ready`, le SDK réagit au passage hors ligne, à la perte temporaire du micro, à la suspension du contexte audio et au masquage de la page si `pauseWhenHidden` est actif. Il désactive la piste, ferme le transport et abandonne le tour, les décodages et les trames en attente. L’événement `status` avec `state: 'reconnecting'` porte le motif initial `network`, `track`, `context` ou `background`. Les suspensions audio ou de page émettent aussi `suspended` puis `restored` avec leur champ `source`.

Si toutes les causes de pause disparaissent en moins de 30 secondes, une nouvelle session peut commencer immédiatement. Une sourdine volontaire reste active. Attendre `listening` avant tout voyant d’écoute, y compris après `restored`. La reprise n’est pas garantie après un gel du navigateur. Une interruption prolongée, une suspension avant `ready`, un refus de reprise par le système ou `autoReconnect: false` nécessitent de relancer l’appel. La poursuite d’un appel en arrière-plan dans une application native exige le contrôle de la session audio par l’hôte.

Un événement local `route` réinitialise la référence d’écho. Sa source indique une sélection (`input`, `output`), une notification de sortie (`sink`) ou un changement d’inventaire (`devices`, y compris un périphérique sans lien avec le son). Aucun identifiant n’est transmis aux observateurs. Une piste terminée ou la disparition détectée du périphérique choisi ferme l’appel. La sortie système par défaut peut basculer sans notification. La [recette mobile](device-check.md) comporte donc une vérification d’écoute au casque.

Les contrats navigateur de référence sont les [états du contexte audio](https://developer.mozilla.org/en-US/docs/Web/API/BaseAudioContext/state), la [perte temporaire de piste](https://developer.mozilla.org/en-US/docs/Web/API/MediaStreamTrack/mute_event), la [fin de piste](https://developer.mozilla.org/en-US/docs/Web/API/MediaStreamTrack/ended_event), les [modifications de l’inventaire](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/devicechange_event) et les [notifications de sortie](https://developer.mozilla.org/en-US/docs/Web/API/AudioContext/sinkchange_event).

### Confirmation du microphone

Afficher la vérification à `ready` et à chaque reprise. Éteindre le voyant d’écoute sur `muted`, `interrupted`, reconnexion ou fermeture. Le rallumer uniquement sur l’événement local `listening`. Une trame silencieuse valide peut confirmer le transport. Elle ne démontre ni parole intelligible ni bon placement du micro.

| Serveur | Preuve acceptée par le SDK après émission d’une trame du cycle actif |
|---|---|
| [v1 avec cycles](api.md) | `ready.captureEpoch` vaut zéro. Seul `capture_ready` portant le numéro courant confirme le micro. Une commande `mute` ou `interrupt` fait avancer ce numéro. |
| [Ollobu natif avec le correctif proposé](integration.md) | `ready.captureAck:true` annonce le reçu. Le SDK démarre au cycle zéro et transmet le cycle sur chaque `mute`. Après une interruption manuelle, il réarme le micro actif par `mute` avec `on:false` une fois l’interruption acquittée. |
| v1 antérieur sans numéro de cycle | Le SDK attend la fin de l’interruption manuelle avant de reprendre l’envoi, puis accepte les anciens événements `capture_ready` ou `listening`. |
| Ollobu natif sans `captureAck` | Le premier début de parole `vad` après émission de PCM sert d’indice. Un utilisateur silencieux peut rester en attente. |

Le numéro de cycle appartient à la connexion. Les messages d’un socket remplacé et les trames locales d’un micro remplacé sont écartés. Avec les cycles négociés, un reçu antérieur, incomplet ou dupliqué et un simple début de parole ne confirment pas la reprise. Les anciens protocoles sans numéro ne permettent pas de distinguer tous les événements retardés sur la même connexion.

Les [tests du SDK](../tests/sdk-client.mjs) injectent les accusés retardés sur des doubles de transport et de périphériques. Les [tests du service](../tests/test_service.py) contrôlent le WebSocket v1 en boucle locale. Ces essais ne modifient pas le serveur Ollobu et ne couvrent pas les périphériques physiques.

## Horloges, interruptions et compagnon

- `atMs` mesure la réception par le fil JavaScript local avec `performance.now()`. `serverAtMs`, lorsqu’il existe, garde l’horodatage monotone du serveur. Ces deux origines sont indépendantes.
- La capture demande suppression du bruit, annulation d’écho et gain automatique. Le navigateur décide de leur disponibilité. Un filtre FIR à phase fractionnaire prépare le PCM mono 16 kHz, 16 bits little-endian, en trames de 20 ms. À 16 kHz, les valeurs passent directement. Le niveau d’entrée ne doit jamais animer la bouche du compagnon.
- L’AudioWorklet atténue la sortie après trois blocs entrants consécutifs au-dessus de 0,04 RMS pendant la lecture. Le serveur confirme l’interruption vocale. Une commande manuelle invalide immédiatement la file. En v1, son identifiant `ack` distingue le retour d’une interruption simultanée par la voix. Sans accusé sous 5 s, le client se ferme.
- `rendered` signale le premier bloc du WAV écrit dans la sortie du graphe Web Audio. `played` suit le dernier échantillon de ce WAV. Leurs `contextTime` sont des secondes de l’horloge de rendu. Le travail de décodage, la réception réseau et les légendes ne déclenchent aucun acquittement de lecture.
- `rendered.latencyMs` est renseigné sur le premier fragment après réception de la fin de parole ou après la commande de préécoute. Cette durée inclut la remise de l’événement au fil JavaScript. Le premier bloc peut contenir du silence. Aucun de ces indicateurs ne certifie la sortie haut-parleur, la latence Bluetooth ou la perception humaine.
- L’événement `signal` identifie séparément le premier échantillon dont l’amplitude absolue atteint 1/32 768 après réglage du gain. Son `contextTime` est la position de cet échantillon sur l’horloge du graphe. Son `latencyMs` correspond à la réception de cette preuve par JavaScript depuis le repère du tour. Une sortie entièrement silencieuse ne déclenche aucun événement `signal`.
- Les événements `level` avec `source:'output'` contiennent le RMS mesuré après atténuation, la position en millisecondes du WAV, son id et le visème éventuel. Le champ `viseme` vaut `null` si la piste du fournisseur est absente ou invalide. Les événements `phoneme` proviennent uniquement des temps fournis dans le WAV associé, par exemple les marqueurs IPA eSpeak. Dans le transport, le champ `viseme` reste réservé à la piste fournie. Le pilote facultatif identifie séparément ses indices de forme.
- `companionOutput({level,viseme,speaking,listening,hearing})` retourne une fonction à laquelle transmettre les événements. Fournir des callbacks limités au compagnon actif, par exemple la fonction retournée par `VisemeChannel.begin(botId)` pour `viseme`. Le visage est remis au repos sur arrêt, interruption ou après 220 ms sans mesure. Les poses et personnages appartiennent à Ollobu.

## Tests

```sh
node --test tests/sdk*.mjs
```

Les tests Node 24 couvrent les trames 16/44,1/48/96 kHz, le filtrage, le passage entre blocs, la coupure du micro, le décodage tardif, les accusés, la reconnexion et les deux transports. Les doubles de périphériques ne qualifient aucun appareil. Les essais navigateur et l’interopérabilité native sont décrits séparément.

## Réduction locale des interruptions dues à un retour de haut-parleur

Cette protection complète l’annulation d’écho demandée au navigateur. Elle intervient dans le SDK pour les appels `mode:'call'` du banc v1. Elle est inactive en dictée, en préécoute et avec `native:true`. Aucune modification des applications installées. Pour établir une référence sur le même poste, construire une session avec `echoGuard:false` puis une autre avec `echoGuard:true`, sans changer le volume ni le placement du micro.

L’AudioWorklet garde un historique glissant de 4 096 échantillons de sortie à 16 kHz, soit 256 ms, après réglage du gain. Il compare le microphone à ce qui a déjà été écrit dans le graphe audio. Il ignore les WAV en file d’attente. La mémoire de référence est propre à l’appel et réinitialisée sur interruption, reconnexion, changement de route, changement de microphone, mise en sourdine ou fermeture.

Pour chaque trame de 20 ms, le traitement réessaie le dernier retard trouvé et recherche au besoin un autre retard entre 8 et 220 ms. Un premier balayage sur 16 points propose un candidat. Les 320 échantillons servent ensuite à vérifier la corrélation centrée et à ajuster le gain. La soustraction exige une corrélation au carré d’au moins 0,975, une référence suffisamment forte, un gain absolu de 0,015 à 1,35 et un résidu prévisible de 0,010 RMS au maximum, sur l’échelle normalisée. En cas de doute la trame d’origine est intégralement conservée. Quand la correspondance est forte, le traitement soustrait la seule composante corrélée et conserve le résidu, y compris les petites attaques brèves. Les trames gardent leur longueur et leur cadence. Le niveau d’entrée affiché et le détecteur d’interruption utilisent le signal transmis après ce traitement.

L’événement local `level` avec `source:'input'` porte `echoDelayMs`. Ce champ vaut `null` lorsqu’aucune correction n’est appliquée. Une valeur numérique indique le décalage sélectionné par corrélation sur la trame, en millisecondes. Il s’agit d’une estimation du retard de la copie du son, sans mesure de la distance au haut-parleur. Aucune information supplémentaire n’est envoyée par WebSocket. La détection serveur demeure responsable de l’interruption vocale.

### Vérification reproductible

Les essais Node nécessitent Python 3 et FFmpeg compilé avec Flite. L’essai navigateur distinct demande Playwright pour Python et Chromium. Le serveur éphémère ne dessert que la boucle locale et interdit le microphone. La commande suivante utilise le navigateur de Playwright. Définir `CHROMIUM_PATH` pour indiquer un exécutable local différent.

```sh
node --test tests/sdk*.mjs
python3 -m tests.browser_echo
```

Le test navigateur a fait passer deux voix synthétiques locales dans le véritable AudioWorklet de Chromium 141.0.7390.37 en contexte hors ligne à 48 kHz. Un nœud de délai renvoie la sortie SLT vers l’entrée après 80 ms, avec un gain de 0,56. Le second signal RMS est injecté à 900 ms. Le détecteur Python `engine.audio.Endpoint` traite les 300 trames de 20 ms de chaque scénario. Les temps sont les positions dans le signal synthétique, sans délai réseau ni horloge murale.

| Scénario de 6 s | Trames corrigées | Début de parole selon le détecteur |
| --- | ---: | --- |
| Retour de la voix SLT, protection désactivée | 0 | 400 ms, faux départ |
| Même retour, protection activée | 141 | Aucun |
| Voix RMS seule, protection désactivée | 0 | 1 220 ms |
| Retour SLT et voix RMS superposée, protection activée | 91 | 1 220 ms |

La suite Node couvre également des retards de 8 à 217 ms à 16, 44,1, 48 et 96 kHz, une inversion de polarité, une attaque brève, une double parole conservée échantillon par échantillon, une entrée indépendante et la purge de la référence. Les deux bancs utilisent des échantillons synthétiques. Le résultat ne mesure aucune performance sur haut-parleur physique.

Cette méthode vise une copie directe retardée du signal. Une pièce réverbérante, le déplacement de l’appareil, la compression, des horloges désynchronisées, un retard long ou plusieurs réflexions peuvent empêcher la détection. Des signaux indépendants exceptionnellement semblables peuvent aussi être confondus. Il reste à qualifier le comportement acoustique et la charge temps réel sur chaque appareil, avec et sans casque, plusieurs volumes et des voix humaines autorisées. Cette vérification doit mesurer séparément les faux départs et les interruptions volontaires manquées.

## Résultats de tâches pendant l’appel

Le module `sdk/agent-results.mjs` reçoit le résultat d’une tâche que l’application hôte a déjà autorisée. Il ne consulte pas de compte tiers et ne lance aucune action métier. Un appel possède une instance, un compte, un compagnon et un identifiant de session. Le moteur de permissions d’Ollobu vérifie l’accès réel. Le contrôle des identifiants dans le SDK réduit les erreurs de routage côté interface.

```js
import { agentResults } from '/sdk/agent-results.mjs';

export function connectResults(account, botId, showText) {
  const sink = agentResults({
    account, botId,
    onResult: ({ text }) => showText(text),
    onUnavailable: () => showText('Le résultat est indisponible.')
  });
  return {
    onEvent: event => sink.observe(event),
    attach: (callId, id, summaryPromise) =>
      sink.attach({account, botId, callId, id}, summaryPromise),
    cancel: id => sink.cancel(id),
    close: () => sink.close()
  };
}
```

Transmettre tous les événements d’un seul `VoiceClient` dès le premier `ready`. Le SDK renseigne `botId`, `native` et `mode` à partir de la configuration de ce client. Un mode contradictoire à la connexion provoque la fermeture. La liaison attend `mode: "call"`, un `callId` valide et une preuve de réception du microphone. Le compte et le compagnon associés à `ready`, lorsqu’ils sont présents, doivent correspondre à ceux de la liaison. Aucune livraison dans la dictée ou les préécoutes. Utiliser uniquement des promesses de résumés destinés à l’affichage et les insérer via `textContent`. Ne pas interpréter le résultat comme une instruction.

Sur le transport v1, après un début de parole, les résultats attendent `drained.renderConfirmed === true` puis une fenêtre de calme de 350 ms par défaut. Un bloc silencieux seul ne suffit pas. Limite de quatre résultats en attente, 256 identifiants par session et 500 caractères par résumé. Une interruption, un changement de session ou la perte du micro invalident les notifications en attente. L’expiration par défaut est de 45 s. L’application hôte reste responsable d’un travail qu’elle a lancé et d’une éventuelle annulation côté serveur. Un retour `false` de `attach` signifie que la promesse reste entièrement à la charge de l’appelant. Après `close()`, créer une nouvelle liaison.

### Affichage facultatif dans un appel Ollobu natif

Le serveur natif historique envoie un identifiant d’appel et des WAV. Il ne certifie pas la fin de la réponse entière. Par défaut, `attach` renvoie `false` en natif. Pour permettre un affichage silencieux, ajouter explicitement le rappel `onNativeVisual` à la construction de la liaison. Le compte provient de la session applicative authentifiée. Garder le résultat dans une zone sans synthèse vocale ni annonce automatique.

```js
const sink = agentResults({
  account, botId,
  onResult: ({text}) => { panel.textContent = text; },
  onNativeVisual: ({text, evidence}) => {
    if (evidence === 'localQueueEmpty') panel.textContent = text ?? 'Résultat indisponible.';
  }
});
```

Le client émet `outputPending` dès la réception d’un en-tête WAV natif. Après une transcription `final`, la liaison exige cet en-tête, le `rendered` du fragment et son `played` avec `queueEmpty: true`. Le dernier échantillon de ce fragment a alors atteint le graphe Web Audio et aucun en-tête, décodage ou fragment reçu ne reste en attente. Une pause est encore nécessaire. Chaque nouvel en-tête invalide cette preuve. La prise de parole suivante, une interruption, une mise en sourdine, un incident ou la fermeture annulent les résultats en attente.

Un autre fragment peut encore arriver du serveur après une pause entre deux phrases. L’indice `localQueueEmpty` ne prouve ni la fin du tour, ni la sortie physique, ni le succès de la tâche. Il ne déclenche jamais `onResult`, `onUnavailable` ou un événement `drained` synthétique. Garder le comportement par défaut si une fin de réponse certaine est exigée. Le protocole natif devra alors fournir une confirmation explicite.

Le test `python -m scripts.listen_call --out essai-synthetique` associe une requête locale de catalogue à chaque prise de parole. Il vérifie que la notification est rendue après la fin de la réponse, et qu’une interruption ne laisse pas remonter le premier résultat. Le délai de calme de ce test est de 90 ms. La notification est présentée par rappel applicatif. Aucune synthèse distincte n’est lancée.

## Pilote du compagnon et identité

Le [pilote](../sdk/companion-driver.mjs) consomme les événements du lecteur existant. Chaque appel possède son propre pilote et un seul producteur de son. Le studio présente un portrait procédural indépendant. Dans Ollobu, le manifeste de l’hôte reste l’autorité sur le personnage, les dessins approuvés et les tâches prioritaires.

```js
import { createCompanionDriver } from '/sdk/companion-driver.mjs';
import { createOllobuPose } from '/sdk/ollobu-companion.mjs';

export function linkPortrait({botId, characterId, animation, approvedRig,
    validateVisemeRig, motion, visemes, profile, reducedMotion, priorities, draw}) {
  const pose = createOllobuPose({
    botId, characterId, animation, approvedRig, validateVisemeRig, reducedMotion
  });
  const driver = createCompanionDriver({
    botId, profile, reducedMotion, motion, visemes,
    onFrame(frame) { draw(pose(frame, priorities()), frame); }
  });
  return {
    onEvent: driver.handle,
    setProfile: driver.setProfile,
    dispose: driver.dispose
  };
}
```

- Fournir le module hôte `companionAnimation` à `animation`. `characterId` est l’identité graphique. `botId` borne l’appel. Les instances `PlaybackMotionChannel` et `VisemeChannel` sont facultatives. Les passer au pilote uniquement si celui-ci est leur producteur désigné. Leur méthode `begin(botId)` invalide le précédent émetteur. Garder les canaux natifs existants lorsque le lecteur Ollobu les nourrit déjà.
- Retourner depuis `priorities()` les clés `hostState` et `locked`. Une demande d’approbation, une autre tâche ou une animation prioritaire peut verrouiller le portrait. Si `pose` retourne `null`, libérer la superposition et laisser le portrait à l’hôte. Vérifier les droits, la disponibilité et l’approbation de toutes les images avant de fournir `approvedRig`. La validation des neuf chemins par l’hôte ne prouve aucune licence. En leur absence, le pilote cherche une boucle d’expression déjà inscrite pour cette identité. Une boucle de parole représente l’état général et ne reproduit aucun mouvement labial précis.
- L’événement `ready.account` de la version de laboratoire provient directement de la délivrance authentifiée du ticket. Il est absent avec un ticket chaîne fourni par l’hôte ou un socket natif. L’hôte possède alors son propre contexte d’identité. Aucune identité ni clé dans la recette locale.
- Les profils `focused`, `calm`, `bright` et `gentle` modulent l’ouverture, la cadence du regard, le clignement et l’expression. `auto` choisit une variante stable par identifiant dans le pilote seul. Le studio résout d’abord `auto` d’après le style vocal. Le paramètre v1 `profile` est enregistré par compte et compagnon lors d’un appel ou d’une dictée. Une préécoute laisse les préférences intactes. Passer le profil résolu à `setProfile` lors d’un changement. L’animation reste indépendante des pouvoirs et des décisions du compagnon.
- `onFrame` reçoit dès la construction une pose au repos, puis `state`, `expression`, `level`, `mouthOpen` et `blink` normalisés, `gazeX` et `gazeY` entre −1 et 1, `profile`, `botId`, `id`, `turn`, `viseme`, `contextTime` en secondes et `evidence`. Les états possibles sont `idle`, `listening`, `hearing`, `thinking`, `speaking` et `interrupted`. Le micro et les textes ne déclenchent aucune ouverture de bouche. `reducedMotion` supprime les mouvements du regard et le clignement générés. Libérer le pilote sur fin d’appel et avant tout changement d’identité.

| `evidence` | Ce que le pilote a réellement reçu | Portée |
| --- | --- | --- |
| `acoustic` | Piste de visèmes fournie pour le WAV, validée structurellement et recoupée avec sa durée décodée | Le contrat Ollobu spécifie un alignement acoustique. Le SDK ne peut pas démontrer indépendamment la provenance ou la précision du fournisseur. |
| `phoneme` | Marqueur IPA horodaté par le synthétiseur dans le fragment courant | Une forme estimée pendant au plus 180 ms. Aucune émission sur le canal natif des visèmes. |
| `energy` | Niveau RMS de sortie du graphe Web Audio après atténuation | L’amplitude anime la mâchoire sans forme ni transcription supposée. |
| `none` | Silence, repos ou absence de preuve utilisable | Bouche au repos. |

Le pilote vérifie le fragment rendu et l’ordre des tours. Il refuse les mesures de sortie de plus de 220 ms quand l’âge est disponible. L’âge `renderAgeMs` mesure le retard de traitement sur l’horloge du graphe par rapport à `contextEndTime`. Le regard et l’expression sont des choix visuels calculés à partir de cette chronologie. La fermeture intervient au silence, à l’interruption, à la perte de session ou par expiration de la dernière mesure. Une perception de synchronisation reste à vérifier sur la sortie audio réelle.

### Vérification des contrats

Depuis une copie autorisée contenant aussi les modules du chantier visuel, lancer les commandes suivantes. Le premier essai fonctionne avec la révision Git de référence seule. Le second contrôle également les modules de travail et échoue si les empreintes des fichiers vérifiés changent.

```sh
export OLLOBU_CHECKOUT=/chemin/local/grok-sklubs
node --test tests/ollobu-companion.mjs
OLLOBU_REV=worktree node --test tests/ollobu-companion.mjs
python -m tests.browser_companion
```

Le [test des contrats](../tests/ollobu-companion.mjs) compare les empreintes Git, transforme les modules TypeScript en copies temporaires, puis les supprime. Il a retrouvé 177 identités dans le manifeste au commit `49309ac441f136f1df6e8ee113b522d4697bbbe7` et 177 dans la copie de travail modifiée. Les modules de mouvement, de présence et de visèmes proviennent de cette dernière. Les trois contrôles ont réussi, dont 451 positions d’une piste simulée de neuf formes et l’isolation des émetteurs lors du remplacement d’un appel. Aucun dessin chargé, aucune modification du dépôt d’origine. Ces essais ne mesurent aucune précision d’alignement sur une vraie voix.

L’[essai de navigateur](../tests/browser_companion.py) nécessite les dépendances Python de la voix locale, eSpeak avec marqueurs IPA, Playwright, Chromium et FFmpeg avec Flite. Il crée un serveur éphémère en boucle locale et une base en mémoire. Deux exécutions sous Chromium 141.0.7390.37 avec microphone simulé et transcription imposée ont vérifié la persistance du profil calme puis enjoué, l’isolation de deux comptes et deux compagnons et l’absence de modification par la préécoute. Les 14 fragments eSpeak français ont atteint le rendu et la fin, avec 49 mises à jour portant un indice phonétique et 33 par énergie. Les 9 fragments Flite anglais ont donné 69 mises à jour par énergie. Aucune piste acoustique fournie. Le nombre de mises à jour varie avec le traitement du navigateur. Sur les deux exécutions, les signaux reçus par JavaScript se situaient à 88 et 118 ms de la fin VAD pour l’appel, et à 130 et 155 ms de la commande de préécoute. Ces temps incluent le transport local et utilisent une transcription imposée. Ils excluent l’écoute matérielle. Voir la [recette sur appareil](device-check.md).

## Reprise de parole en V4

En appel Web Audio, `localBargeIn` est actif par défaut. Le réglage `localBargeIn: false` permet de mesurer le comportement sans pause anticipée. Il conserve les interruptions confirmées par le serveur. La fonction est inactive en dictée, en préécoute et avec une sortie native.

Le SDK émet localement `playbackPaused` et, en cas de reprise, `playbackResumed`. Ces événements portent `turn`, `id`, `contextTime`, `positionMs` et `reason: "overlap"`. Geler la bouche et les sous-titres à la position de lecture. Garder la capture active. À la reprise, utiliser la même position. Sur `barge_in`, annuler les animations de l’ancien tour et supprimer sa file. Une pause confirmée par le serveur ne reçoit pas de reprise. Les événements du lecteur restent locaux et ne sont pas à renvoyer sur le WebSocket.

L’exemple [des sept étapes du studio](../demo/call-trace.mjs) distingue connexion, audio confirmé, texte, lecture et fin de file. Un graphe logiciel ne prouve pas une émission acoustique. Ne jamais présenter le premier échantillon comme le premier mot utile ou comme un visème mesuré.
