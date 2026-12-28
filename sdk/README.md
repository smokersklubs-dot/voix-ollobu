# SDK Web privé Ollobu

Paquet de préversion, contrat vocal v1. Le paquet n’accorde aucune licence générale de redistribution. Il contient le lecteur Web Audio, le module AudioWorklet et les adaptateurs de l’interface. Les poids des modèles et les clés du serveur restent hors du paquet.

Installer l’archive locale avec `npm install --offline --ignore-scripts ./ollobu-voice-web-0.1.0-preview.1.tgz`. L’installation ne requiert aucune dépendance d’exécution supplémentaire. Le navigateur doit charger les modules ES et le fichier `audio-worklet.mjs` depuis une origine autorisée. Avec un assembleur, conserver la résolution du worklet relative à `import.meta.url`.

```js
import { VoiceClient, createTicketProvider } from '@ollobu/voice-web';

let call;
startButton.onclick = async () => {
  if (call || !consent.checked) return;
  let errorMessage = '';
  const client = new VoiceClient({
    botId: 'atelier', consent: true, mode: 'call', lang: 'fr',
    voice: 'ff_amelie', getTicket: createTicketProvider(),
    onEvent(event) {
      if (call !== client) return;
      if (event.type === 'status' && event.state === 'connecting') statusLabel.textContent = 'Connexion…';
      if (event.type === 'status' && event.state === 'reconnecting') statusLabel.textContent = 'Reconnexion…';
      if (event.type === 'suspended' || event.type === 'muted') statusLabel.textContent = 'Micro en pause';
      if (event.type === 'ready') statusLabel.textContent = 'Vérification du micro…';
      if (event.type === 'listening') statusLabel.textContent = 'Micro confirmé';
      if (event.type === 'error') errorMessage = event.message;
      if (event.type === 'status' && event.state === 'closed') {
        statusLabel.textContent = errorMessage || 'Déconnecté';
        call = null;
      }
    }
  });
  call = client;
  try { await client.start(); }
  catch (error) {
    if (!call && error.code !== 'cancelled') statusLabel.textContent = error.message;
  }
};
stopButton.onclick = () => call?.close();
consent.onchange = () => { if (!consent.checked) call?.close(); };
```

L’application doit fournir les contrôles du formulaire, vérifier la disponibilité de la voix via `GET /v1/voices`, puis fermer la session au retrait du consentement ou au changement de compte. Afficher l’état réel reçu du lecteur pendant les coupures, les changements de périphérique et les reprises. L’exemple abrégé ne décrit que le démarrage.

Le fournisseur utilise `POST /api/voice/ticket` et le cookie de session de l’application. Le serveur détermine le compte et contrôle son accès à ce compagnon et à ce mode. Il répond uniquement avec `{"ticket":"…"}`. Le serveur doit aussi acheminer le WebSocket `/v1/voice/{botId}` vers le studio privé. Le parcours natif Ollobu existant conserve son propre WebSocket et son authentification. Ne pas démarrer deux lecteurs sur un même appel.

Le dépôt fournit l’exemple serveur dans `examples/private_sdk/broker.py` et le guide dans `docs/consolidation/sdk.md`.
