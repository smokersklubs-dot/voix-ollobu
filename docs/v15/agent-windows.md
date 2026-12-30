# Utiliser son propre PC pour le dialogue vocal

Le serveur garde l’appel ouvert. Le client qui le souhaite peut faire calculer les réponses de Qwen sur son propre PC Windows. Il peut aussi continuer à appeler quand son PC dort. Le micro et la lecture restent sur le terminal d’appel. Whisper, les outils locaux, la synthèse et la gestion du tour restent sur le serveur vocal.

**État du pilote** — L’agent est facultatif et désactivé à l’installation. Un compte peut avoir un PC associé et une seule génération distante en cours. Plusieurs clients peuvent chacun associer leur matériel. Chaque personne a besoin de son propre compte vocal et de sa propre session Windows. Une clé de compte partagée supprimerait cette séparation. Le serveur ne prête jamais une carte graphique à un autre compte.

## Installer le service en préproduction

1. Reprendre le [studio et les modèles existants](../../README.md). Conserver le modèle CPU chargé sur le serveur et vérifier un appel complet avant d’ajouter l’agent. La reprise suppose que le service vocal et le moteur CPU restent disponibles.
2. Sur un serveur de test, ajouter les variables suivantes au fichier privé de configuration du studio. Remplacer le domaine fictif par l’origine HTTPS exacte de la page, sans chemin ni barre finale. Conserver les clés dans le coffre du serveur. Laisser `VOICE_WORKSPACE_JSON` vide pour le pilote vocal autonome.

   ```dotenv
   VOICE_PC_AGENT=1
   VOICE_ORIGINS=https://voix.example.org
   VOICE_LOW_LATENCY=1
   VOICE_QWEN_COMPACT=0
   ```

3. Reconstruire le studio et les modèles avec `docker compose up -d --build` dans cette installation de test. Vérifier `docker compose ps` et le champ `pcAgent: true` de `GET /v1/voices`. Ne pas exposer le worker ni le port d’Ollama. Le serveur vocal reste sur la boucle locale derrière le frontal HTTPS.
4. Le frontal de confiance doit relayer les mises à niveau WebSocket pour `/v1/voice/*` et `/v1/pc/ws`, conserver l’en-tête Authorization et refuser les accès en clair. Ne pas injecter de cookie ou d’Origin sur les routes natives de l’agent. Prévoir un délai d’inactivité supérieur à 30 s. Désactiver les journaux de corps et de secrets, le cache et les redirections sur ces routes. Le studio de test est à réserver aux utilisateurs autorisés.
5. Avec le lanceur Python, passer les mêmes variables à `python -m scripts.studio`. Conserver une seule instance de la passerelle. Les sockets actifs, compteurs et invitations sont en mémoire. Plusieurs réplicas nécessiteraient un registre partagé de connexions et de révocations.

Une passerelle avec un hôte métier ou un autre modèle ne propose pas cette option. Le chemin de dialogue local attend le modèle `qwen3:0.6b`. Ni les dictées, ni la préécoute, ni le modèle audio direct, ni l’exécution des missions ne passent par le PC.

## Associer le PC d'un client

1. Sur Windows, suivre le [guide du lanceur](../../scripts/windows/agent/README.md). Extraire le dépôt complet, ouvrir `scripts\windows\agent\Ollobu.cmd`, choisir **1** pour installer puis **2** pour télécharger le modèle si nécessaire. Python 3.12 x64 et Ollama sont nécessaires. Laisser Ollama sur `127.0.0.1:11434`. Activer `OLLAMA_NO_CLOUD=1` dans son environnement et redémarrer Ollama. Aucune ouverture de port entrant sur le PC.
2. Facultatif, choisir **11** avant toute association, agent arrêté. Le test réveille le modèle, pose six questions publiques en français, anglais et chinois et affiche le premier texte et la réponse complète. Le test ne lit ni le micro ni le lien de compte. Il ne communique qu’avec Ollama local. Les résultats restent à l’écran. Une erreur de modèle ou de mémoire graphique n’est pas comptée comme un succès. Le budget de 550 ms doit aussi couvrir le transport dans un appel réel.
3. Dans le studio vocal sécurisé, en mode **Appel**, saisir la clé de son propre compte. Déplier **Utiliser mon PC Windows** et choisir **Créer un code**. Le code expire en trois minutes, sert une fois et remplace toute invitation précédente du compte. Ne jamais le poster dans une conversation ou dans GitHub.
4. Choisir **3** sur Windows. Saisir l’origine HTTPS du studio, un nom court comme `Bureau` et le code dans l’invite masquée. Choisir **4** pour démarrer, ou **7** pour autoriser le lancement aux prochaines ouvertures de session. Le PC n’a besoin d’aucune clé du compte vocal ou du VPS.
5. Dans le studio, choisir **Actualiser**. Vérifier le nom du PC. Cocher l’autorisation pour le prochain appel, puis l’autorisation audio. Une association seule ne transmet aucune conversation. L’autorisation s’applique à cet appel, y compris ses reconnexions, puis la case redevient vide.
6. Pour retirer l’accès, utiliser **Révoquer ce PC** en dehors de l’appel puis **9** sur le PC. Si l’appareil est perdu, la révocation serveur suffit pour bloquer sa reconnexion. Si la dissociation locale a eu lieu hors connexion, révoquer également le lien côté serveur.

L’agent n’envoie ni son nom de machine ni le modèle de carte. Il vérifie la présence de la version autorisée dans les modèles locaux et la résidence intégrale déclarée en mémoire graphique avant de se rendre disponible. Un pilote incompatible, un modèle modifié, une carte saturée ou l’absence de GPU laissent le calcul au serveur. Cette déclaration d’Ollama ne constitue pas une attestation matérielle. Une RTX 4060 et les autres GPU restent à qualifier sur les PC concernés.

## Ce qui circule et comment le repli fonctionne

Le PC ouvre lui-même la connexion sécurisée sortante. Il reçoit des messages de dialogue incluant la consigne de style et de langue, la question, éventuellement un brouillon de transcription, et au plus six messages de contexte. Le texte peut contenir ce que l’utilisateur a prononcé, même des informations sensibles. Ne pas activer ce mode sur un PC partagé ou non maîtrisé. Le protocole ne propose ni exécution de commande, ni lecture de fichiers, ni navigation, ni accès aux outils du compte. Les sorties distantes sont traitées comme du texte à dire.

| Situation | Comportement |
| --- | --- |
| Appel sans autorisation ou sans association | Chemin serveur habituel |
| PC arrêté, déjà occupé ou sans signal de disponibilité récent | CPU immédiatement, sans attendre la reconnexion |
| PC disponible | Le PC démarre. Le CPU démarre aussi après 85 ms si le PC n’a pas déjà répondu |
| Premier texte CPU reçu avant la réponse complète du PC | La réponse CPU continue. L’agent reçoit une annulation |
| PC silencieux pendant 550 ms | Le serveur abandonne la tentative distante et laisse le CPU poursuivre. Pause de 3 s avant de solliciter à nouveau ce PC |
| PC déconnecté pendant le calcul | La génération CPU prend la suite. Tout fragment distant incomplet est écarté |
| Interruption de l’utilisateur | Abandon du tour et annulation des calculs. Une réponse tardive ne s’ajoute pas au tour suivant |

Le PC renvoie une réponse complète afin que deux générations différentes ne se mélangent jamais. Cette décision pénalise les réponses longues. Le CPU peut gagner même quand le GPU fonctionne. Il y a un surcoût CPU pendant les calculs en parallèle. Le seuil de 550 ms concerne l’attente du PC, sans garantie de temps de reprise total. Un PC revenu en ligne peut être utilisé au prochain tour éligible. L’agent retente sa connexion avec un délai croissant de 1 à 30 s et une petite variation aléatoire.

## API et intégration à Ollobu

| Route | Autorisation et effet |
| --- | --- |
| `GET /v1/pc` | Clé du compte. État de son PC, identifiant opaque, disponibilité, occupation, expiration et compteurs de tentatives |
| `POST /v1/pc/pair` | Clé du compte, sans corps. Renvoie `code` et `expiresIn`. Refus si un PC est déjà associé |
| `DELETE /v1/pc` | Clé du compte. Annule l’invitation et retire l’appareil |
| `POST /v1/pc/link` | Code à usage unique en Bearer et corps JSON `{"name":"Bureau"}`. Retourne `pcId`, `token` et `expires` |
| `GET /v1/pc/ws` | Jeton de l’appareil en Bearer. WebSocket natif, sans URL de rappel |
| `DELETE /v1/pc/link` | Jeton de l’appareil en Bearer. Dissociation |
| `POST /v1/tickets` | Contrat existant. Ajouter `pcId` uniquement pour un appel autorisé du même compte |

Le serveur de l’application doit résoudre le compte depuis la session authentifiée. Ne jamais embarquer de clé de compte dans un client distribué. Un courtier qui utilise le SDK doit transmettre le champ facultatif après validation du consentement et du propriétaire. La passerelle refuse les associations étrangères et les remplacements automatiques de PC.

```js
import { VoiceClient } from '/sdk/voice.mjs';

export function appel({ botId, voix, accordAudio, accordPC, pc, getTicket, onEvent }) {
  return new VoiceClient({
    botId, mode: 'call', lang: 'fr', voice: voix,
    consent: accordAudio === true, getTicket, onEvent,
    ...(accordPC === true && pc?.paired ? {pcId: pc.pcId} : {})
  });
}
```

`getTicket(body, signal)` renvoie une chaîne de ticket à usage unique. L’application lance ensuite `await client.start()` depuis une action utilisateur. Le SDK conserve le choix sur les reconnexions de cette session. L’ancien transport natif et la page de qualification téléphonique ne proposent pas cette option. Les évènements `metrics.pcRoute` valent `answer`, `offline`, `busy`, `unavailable`, `cpu_first` ou `timeout`. Un calcul local déterministe peut n’avoir aucune route PC.

Le jeton de liaison est conservé sous DPAPI pour l’utilisateur Windows. Le serveur conserve des empreintes et le nom choisi dans une base séparée `*.pc.db`. Le lien expire au bout de 30 jours. Il est invalidé lors de la suppression, de la révocation du compte ou d’un changement de sa clé au redémarrage. La sauvegarde des préférences n’embarque pas ces liens. Après une restauration, refaire l’association.

## Vérifier sur le vrai matériel

- Comparer sur les mêmes questions et le même réseau les trois états **PC prêt**, **PC arrêté**, **PC de retour**. Commencer par « Quelle est la capitale du Japon ? » puis des questions ouvertes. Essayer aussi une interruption en pleine phrase et un arrêt au milieu d’une demande. Vérifier dans le studio que le trajet affiché correspond à la réponse reçue.
- Le panneau sépare les réponses PC et les replis serveur. Il recompte uniquement les tours autorisés avec trajet identifié, énergie de sortie et fin de lecture confirmée. Il conserve en mémoire les distributions de la page, remises à zéro lors du changement de compte ou du rechargement. Comparer les médianes, le P90, le nombre de tours sous 800 ms et les tours non mesurés. Vérifier séparément le sens de chaque réponse.
- Le temps est calculé entre la dernière activité micro et la première énergie du rendu Web Audio. Une mesure acoustique sur haut-parleur exige une capture externe synchronisée. Ni un test de modèle seul ni un marqueur simulé ne démontrent la latence d’une conversation.
- Les [mesures CPU et limites](latence.md) et les [quatre tours de contrôle](pc-reprise.json) sont reproductibles localement. Une vérification sur un autre PC, le VPS réel, un téléphone physique ou un réseau grand public reste indépendante.

## Dépendances

Le client Python utilise [aiohttp](https://github.com/aio-libs/aiohttp) sous Apache-2.0. Le moteur [Ollama](https://github.com/ollama/ollama) est installé séparément. Le [modèle Qwen3 0.6B](https://huggingface.co/Qwen/Qwen3-0.6B) est sous Apache-2.0. La version [Ollama Q4_K_M](https://ollama.com/library/qwen3:0.6b) vérifiée par empreinte est distincte du Q8 du banc CPU. Les réponses peuvent différer. Le dépôt ne contient pas les poids. Une mise à jour de l’empreinte demande un nouvel essai. Voir [Windows](https://docs.ollama.com/windows), [modèles chargés](https://docs.ollama.com/api/ps), [configuration locale](https://docs.ollama.com/faq) et [protection Windows](https://learn.microsoft.com/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata).
