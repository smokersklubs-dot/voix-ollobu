# Intégration du micro dans l'application Ollobu

`client_micro.js` est le morceau navigateur du moteur vocal : il ouvre le
micro, détecte la parole, envoie l'audio au serveur vocal Ollobu et lit
la réponse à voix haute. Il ne dépend d'aucune bibliothèque.

Complète `INTEGRATION_OLLOBU.md` (contrat général) et
`GUIDE_DEPLOIEMENT_CPU_HTTPS.md` (serveur).

## Schéma du flux

```
Utilisateur
  | parle
  v
client_micro.js dans l'app Ollobu (navigateur)
  1. consentement demandé avant la première écoute
  2. getUserMedia : micro ouvert, indicateur d'écoute VISIBLE
  3. push-to-talk OU mains-libres (niveau sonore + silence de fin)
  4. si l'utilisateur reparle pendant la lecture : lecture coupée
  |
  | HTTPS obligatoire, en-tête X-Voix-Jeton : jeton du client
  | POST /dictee   (dictée : audio -> texte)
  | POST /appel    (appel compagnon : audio -> réponse)
  v
Serveur vocal Ollobu (serveur_vocal.py, derrière le reverse proxy HTTPS)
  |
  +--> Whisper (oreilles) : audio -> texte
  +--> Cerveau Qwen3 (appel) : texte -> réponse
  +--> Voix Piper / Voicebox : réponse -> audio (quand branchée)
  |
  | réponse JSON : texte / note (dictée)
  |                reponse / phrases_a_dire (appel)
  |                audio_url ou audio_base64 (si le serveur en fournit)
  v
client_micro.js : affiche le texte, lit la réponse
  (audio du serveur si présent, sinon voix du navigateur)
```

## Contrat d'intégration

### Ce que l'application fournit au client micro

```js
import { creerClientMicro } from "./client_micro.js";

const micro = creerClientMicro({
  // Adresse publique HTTPS du serveur vocal, sans barre finale.
  urlServeur: "https://voix.exemple.fr", // exemple, à remplacer

  // Jeton du client connecté, récupéré par l'application.
  // Jamais de clé en dur dans le code livré au navigateur.
  obtenirJeton: async () => jetonDeLaSessionDuClient,
  identifiantClient: identifiantDuClient, // optionnel, en-tête X-Ollobu-Client

  langue: "fr-FR",

  // Écran de consentement de l'app, avant la première écoute.
  demanderConsentement: async () => afficherEcranConsentement(),

  // Résultats et erreurs, messages déjà en français.
  surTexte: (texte) => remplirLeChamp(texte),        // dictée
  surReponse: (reponse) => afficher(reponse.reponse), // appel
  surErreur: (message) => afficherMessage(message),
  surEtat: (etat) => majBouton(etat), // ecoute/parole/envoi/lecture/arrete
});
```

Usage sans module d'import, en balise script :

```html
<script type="module" src="./client_micro.js"></script>
<script type="module">
  const micro = window.OllobuMicro.creerClientMicro({ /* même config */ });
</script>
```

### Les deux modes d'écoute

| Mode | Appel | Comportement |
|---|---|---|
| Push-to-talk | `micro.brancherBouton(bouton, "/appel")` ou `demarrerPushToTalk()` / `arreterPushToTalk()` | On appuie, on parle, on relâche : le segment part. Recommandé par défaut, le plus clair pour l'utilisateur. |
| Mains-libres | `micro.demarrerMainsLibres("/appel")` / `arreterMainsLibres()` | Écoute continue. Détection simple par niveau sonore : la parole démarre au-dessus du seuil, la phrase part après le silence de fin (1,2 s par défaut). |
| Dictée | mêmes méthodes avec `"/dictee"` | Le texte revient dans `surTexte`. |
| Arrêt net | `micro.arreterTout()` | Micro coupé, lecture coupée, indicateur masqué, rien n'est envoyé. |

Réglages possibles dans la configuration : `seuilParole` (défaut 0,02),
`silenceFinMs` (défaut 1200), `dureeMaxMs` (défaut 60000),
`lireReponses` (défaut vrai), `elementIndicateur` (élément maison pour
l'indicateur, texte toujours visible).

### Ce qui part vers le serveur

```http
POST /appel            (ou POST /dictee)
Content-Type: application/json
X-Voix-Jeton: <jeton du client, fourni par l'application>
X-Ollobu-Client: <identifiant du client, si fourni>

{
  "audio_base64": "<audio du segment, encodé en base64>",
  "format_audio": "audio/webm;codecs=opus",
  "langue": "fr-FR",
  "texte": ""
}
```

Format audio selon le navigateur : WebM/Opus le plus souvent, MP4 sur
Safari. Le serveur doit accepter les deux (Whisper les décode).

Réponses attendues, formes déjà produites par `serveur_vocal.py` :

- `/dictee` : `{ "texte": "...", "note": "..." }`
- `/appel` : `{ "reponse": "...", "phrases_a_dire": ["...", "..."] }`
  plus, quand la voix serveur sera branchée, `audio_url` ou
  `audio_base64` + `format_audio`, que le client lira en priorité.

### État honnête du branchement serveur

Aujourd'hui, `serveur_vocal.py` attend `{"texte": "..."}` sur `/dictee`
et `/appel` : il ne décode pas encore `audio_base64` et n'appelle pas
encore Whisper sur ces routes. Le client micro envoie donc déjà le bon
contrat, mais il reste, côté serveur, à :

1. décoder `audio_base64`, le passer à Whisper (oreilles),
2. injecter la transcription dans le champ `texte` existant,
3. renvoyer la transcription dans la réponse (utile à afficher),
4. plus tard, joindre l'audio de la réponse (`audio_url`/`audio_base64`).

En attendant, `micro.envoyerTexte(texte, "/appel")` permet à l'app
d'envoyer une transcription déjà obtenue par un autre moyen.

## Permissions et règles non négociables

- **HTTPS obligatoire pour le micro.** Les navigateurs refusent
  `getUserMedia` hors contexte sécurisé. Seule exception : `localhost`
  pendant le développement. Le client vérifie et explique en français.
- **Consentement avant la première écoute.** Sans fonction
  `demanderConsentement` (ou `consentementDonne: true` si l'app l'a déjà
  recueilli et conservé), le micro ne s'ouvre pas. L'écran de
  consentement doit dire : ce qui est écouté, quand, où part l'audio,
  combien de temps il est conservé, comment retirer l'accord.
- **Indicateur d'écoute visible obligatoire.** Dès que le micro est
  ouvert, un bandeau « Micro en écoute — Ollobu vous entend » s'affiche.
  La configuration ne peut pas le désactiver ; l'app peut seulement
  fournir son propre élément (`elementIndicateur`), le texte reste.
  L'indicateur disparaît quand les pistes micro sont coupées.
- **Jamais de clé en dur.** Aucun jeton, aucun secret dans
  `client_micro.js`. L'application passe le jeton du client connecté
  via `obtenirJeton`. Un jeton client est révocable (voir
  `clients.py`) ; ce n'est pas la clé maître du serveur.
- **Interruption.** Si l'utilisateur reparle pendant la lecture d'une
  réponse, la lecture est coupée (seuil plus haut pendant la lecture,
  annulation d'écho demandée au navigateur, pour ne pas se couper
  soi-même avec le haut-parleur).
- **Erreurs en français.** Micro refusé, micro introuvable, micro
  occupé, HTTPS requis, serveur injoignable, jeton refusé, délai
  dépassé : chaque cas a un message clair, sans jargon, via `surErreur`.
- **Arrêt toujours possible.** `arreterTout()` coupe réellement les
  pistes du micro (le voyant du navigateur s'éteint), pas seulement
  l'enregistrement.

## Ce qui reste à faire côté application

### Web / PWA

- [ ] Écran de consentement et conservation de l'accord par client
- [ ] Bouton push-to-talk et bascule mains-libres dans l'interface,
      états visuels branchés sur `surEtat`
- [ ] Affichage de la transcription et de la réponse, historique
- [ ] Servir l'app et le serveur vocal en HTTPS (voir le guide)
- [ ] Tests réels navigateur : Chrome, Edge, Firefox, Safari
      (format audio MP4), mobile Android et iOS
- [ ] Réglage du seuil de parole selon les environnements bruyants

### Application native (iOS / Android), si Ollobu en a une

`client_micro.js` ne couvre que le navigateur. En natif, il reste :

- [ ] Permission micro système (iOS : `NSMicrophoneUsageDescription`
      en français ; Android : `RECORD_AUDIO`) + écran de consentement
      équivalent, avant la première demande système
- [ ] Capture audio native (AVAudioEngine / AudioRecord), même contrat
      d'envoi HTTPS + `X-Voix-Jeton` vers `/dictee` et `/appel`
- [ ] Indicateur d'écoute visible dans l'app, en plus du voyant système
- [ ] Session audio : haut-parleur/écouteurs, interruptions (appel
      téléphonique entrant), arrière-plan seulement si justifié et
      déclaré aux stores
- [ ] Détection de parole et interruption de lecture équivalentes,
      annulation d'écho native
- [ ] Déclarations stores : usage du micro, données vocales, conservation

### Hors périmètre de ce chantier

Mot de réveil (« Ollobu »), annulation d'écho avancée, réduction de
bruit poussée : prévus dans `INTEGRATION_OLLOBU.md`, pas dans ce client.
La détection de parole ici est volontairement simple (niveau sonore) :
suffisante pour démarrer, à mesurer en conditions réelles.
