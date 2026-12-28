# V16 · Qualification du calcul vocal sur PC

**Décision pour le pilote** — Conserver le serveur de secours et la sélection explicite par client. Les essais valident le transport du son. La cible de 800 ms en conversation libre et l’utilisation d’une carte graphique physique restent à démontrer.

[Installer sur Windows](../../scripts/windows/agent/README.md) · [Dépendances et voix](audio.md) · [Comparatif de dialogue](comparatif.md) · [Configuration VPS de base](../v15/agent-windows.md)

## Activer le pilote

Le studio de test, son relais HTTPS et les moteurs du serveur restent nécessaires. Conserver les clés côté serveur et sélectionner l’origine exacte de son studio.

```dotenv
VOICE_PC_AGENT=1
VOICE_PC_AUDIO=1
VOICE_ORIGINS=https://voix.example.org
VOICE_LOW_LATENCY=1
```

Sous Windows, extraire tout le dépôt, lancer `Install-Ollobu.cmd` et suivre le formulaire. Le programme utilise Python 3.12 x64 et vérifie Ollama pour le dialogue. L’audio seul peut fonctionner sans Ollama. Choisir le pack CPU pour la première vérification, associer le compte via le code temporaire puis démarrer l’agent. Les réglages du PC se changent après arrêt. Sur le studio, ouvrir **Utiliser mon PC Windows**, actualiser puis cocher les autorisations voulues pour cet appel. Le serveur ne sollicite le PC que pour les fonctions qu’il annonce.

## Contrat et protection des données

Les deux fonctionnalités restent désactivées côté serveur par défaut. Activer le module audio sur le PC ne vaut pas accord pour un appel. Le SDK et le serveur acceptent le booléen facultatif `pcAudio` sur `POST /v1/tickets`, uniquement avec un `pcId` valide pour un appel standard du propriétaire. La portée du ticket est figée. L’identifiant d’appareil et le consentement ne passent pas dans les trames micro. Les anciens clients qui autorisaient le dialogue conservent le dialogue seul. Un compte différent, la dictée, la préécoute, l’audio direct, le transport natif historique et l’hôte métier ne peuvent pas activer ce chemin.

```js
const client = new VoiceClient({
  botId, mode: 'call', lang: 'fr', voice: 'ff_siwis',
  consent: accordMicro === true, getTicket, onEvent,
  ...(accordDialogue === true && appareil?.paired
    ? { pcId: appareil.pcId, ...(accordAudioPC === true ? {pcAudio: true} : {}) }
    : {})
});
```

Le courtier `getTicket` conserve le contrat V15. Il doit vérifier les droits et l’accord de l’utilisateur authentifié avant de transmettre les champs. `GET /v1/voices` indique si la passerelle accepte `pcAudio`. `GET /v1/pc` renvoie `services` pour les fonctions audio disponibles et `model` pour le dialogue chargé. Le champ `ready` concerne le dialogue. Une liste de services non vide avec `ready=false` est donc possible. Les nouveaux évènements de mesure exposent `pcSTT`, `pcTTS` et, pour une réponse de dialogue sur PC, `pcModel`. Les valeurs des routes ont le même sens que `pcRoute` en V15. La première tentative par étape est conservée pour le rendu. Les compteurs de tentatives peuvent inclure des calculs anticipés annulés.

L’agent n’accepte que des opérations prédéfinies sur sa connexion sortante. Il ne peut pas soumettre un travail pour un autre client. Les codes et les empreintes n’apparaissent pas dans les rapports de test. La transcription est un extrait borné de voix, éventuellement préparé pendant la pause de fin, transmis avec l’accord du compte. Les résultats incertains, incomplets, trop longs, d’une autre langue ou d’une autre requête sont écartés. Les transcriptions partielles ordinaires et les tours avec lexique spécialisé restent sur le serveur. Les trames de synthèse du PC ne rejoignent pas le cache du service. Le réglage des niveaux, les pauses et la mise en paquets restent partagés avec le chemin vocal existant. Ce chemin Kokoro ne fournit pas de phonèmes mesurés.

## Délais et repli

| Étape | Départ du calcul CPU concurrent | Limite de la tentative PC |
| --- | ---: | ---: |
| Reconnaissance | 50 ms | 650 ms |
| Dialogue | 85 ms | 550 ms |
| Synthèse | 50 ms | 1 500 ms |

Ces durées commencent à l’envoi de chaque demande. Si le PC est déjà indisponible, le chemin du serveur commence sans délai volontaire. Si le serveur produit le premier résultat exploitable, l’agent est annulé. Quand le PC gagne, sa réponse est déjà complète. La limite du PC n’est pas un délai de rendu. Le calcul concurrent peut augmenter la charge du serveur. L’annulation d’une requête native déjà lancée ne garantit pas l’arrêt immédiat du calcul. Le module refuse de mettre de nouveaux extraits en attente derrière lui.

## Essai de bout en bout avec poids réels

[Relevé JSON](rendu.json) · [Scénario Chromium](../../tests/browser_pc_audio.py)

Même signal synthétique « Quelle est la capitale du Japon ? » joué dans quatre appels indépendants. Les quatre réponses ont été « Tokyo » avec une fin de lecture confirmée. L’agent et le serveur ont utilisé la même machine Linux en boucle locale. Whisper et Kokoro sont chargés de chaque côté. Le dialogue provient du Qwen3 0,6B Q8 du serveur. Le PC n’annonce aucun GPU.

| Essai | Reconnaissance | Synthèse | Texte final | Première réponse texte | Premier signal utile du rendu |
| --- | --- | --- | ---: | ---: | ---: |
| Audio PC non autorisé | Serveur | Serveur | 431 ms | 1 771 ms | 2 390 ms |
| Audio PC autorisé | PC | PC | 443 ms | 1 488 ms | 2 030 ms |
| PC déconnecté | Serveur | Serveur | 416 ms | 1 091 ms | 1 683 ms |
| PC revenu | Serveur, PC occupé | PC | 443 ms | 1 963 ms | 2 680 ms |

Les colonnes de temps partent du dernier signal vocal d’entrée. Le premier signal utile correspond au seuil d’énergie mesuré par Web Audio. Il ne constitue pas une mesure acoustique. La variation entre essais ne permet pas de conclure à un gain de vitesse. Aucun de ces quatre tours ne satisfait la cible. Le [test V15](../v15/latence.md) complète ces mesures avec une coupure et une reconnexion pendant un seul appel.

Les premiers essais de cohabitation des deux piles de modèles ont échoué sur un banc partagé sous pression mémoire. Une tentative de transcription a échoué et Chromium a ensuite perdu sa page de rendu. Un essai diagnostique sans Qwen n’a pas produit de réponse. Le banc final utilise Whisper Base, le contexte compact de Qwen et `VOICE_ONNX_ARENA=0` pour réduire la mémoire retenue par les sessions ONNX. Ces réglages du banc ne modifient pas les valeurs par défaut du produit.

Pour reproduire, utiliser les [prérequis du banc de conversation](../v15/latence.md) et les signaux synthétiques du même corpus.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=3 MKL_NUM_THREADS=1 MALLOC_ARENA_MAX=2
python -m tests.browser_pc_audio ../essais/v7/stimuli --out ../essais/v16/rendu.json
```

Les [essais natifs du module audio](audio.md) testent distinctement l’installation, la production de son et la transcription sur Windows et Linux. Pour qualifier une RTX 4060, comparer sur le poste du client les modèles chargés avec le choix 16, puis mesurer des appels sur la véritable liaison au VPS, avec et sans audio PC. Vérifier la première réponse correcte, les interruptions, la reprise après veille et la stabilité avec plusieurs utilisateurs. Ne pas attribuer une latence au GPU si la réponse vient du serveur.
