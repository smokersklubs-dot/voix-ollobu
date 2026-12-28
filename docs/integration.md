# Raccordement à Ollobu

## Cartographie vérifiée

Référence lue sur une copie de `smokersklubs-dot/grok-sklubs`, commit [49309ac441f136f1df6e8ee113b522d4697bbbe7](https://github.com/smokersklubs-dot/grok-sklubs/tree/49309ac441f136f1df6e8ee113b522d4697bbbe7). La copie de travail contient aussi des changements en cours. Les contrôles distinguent le contenu Git de la version modifiée. Aucune modification du dépôt applicatif dans ce lot.

| Point d’entrée existant | Rôle conservé | Ce que fournit Voix-Ollobu |
| --- | --- | --- |
| `web/src/lib/voice.ts` et `mobile/src/voice/serverCall.ts` | Un micro, un socket, un lecteur, commandes d’arrêt | Même contrat audio et test de compatibilité |
| `server/src/voice/session.ts` | `/api/voice/:botId`, cookie, origine, droits sur le compagnon, budget, publication à l’agent et contrôle des approbations | Aucun accès direct au compte ni à l’agent depuis le moteur d’inférence |
| `server/src/voice/providers.ts`, `sttqueue.ts`, `whisper-context.ts` | Sélection STT, priorité aux fins de tour, paramètres et nettoyage | `POST /inference` sur réseau interne |
| `server/src/voice/kokoro.ts`, `pcmstream.ts`, `speechqueue.ts` | Sélection TTS, lecture ordonnée, crédit de lecture, abandon des WAV périmés | `GET /v1/audio/voices` et `POST /v1/audio/speech` |
| `server/src/voice/transcribe.ts`, `web/src/lib/dictation.ts` | Dictée autorisée, validée et limitée, distincte de l’appel | Même STT. Le résultat alimente le brouillon uniquement |
| `server/src/clientshared/companionVisemes.ts`, `server/src/voice/visemeAligner.ts` | Vocabulaire de bouche, validation d’une piste et éventuel alignement acoustique | Le [SDK](sdk.md) lit les pistes compatibles sur le temps rendu. Aucun dessin remplacé |

Le banc `/v1/voice/:botId` est isolé pour les mesures et la préécoute. **Dans Ollobu, garder le socket applicatif et connecter uniquement les fournisseurs d’inférence.** Les tickets et comptes de test du banc restent hors du produit. Le LLM du banc et ses réponses de diagnostic ne doivent jamais soumettre de commande, créer une seconde conversation ou remplacer le contrôle d’accès d’Ollobu.

## Essai de raccordement en environnement isolé

1. Relever le commit cible, les valeurs précédentes des fournisseurs et le choix de voix de deux comptes de test. Vérifier la préproduction, les droits sur les voix, la mémoire et l’absence de bascule vers une API facturable.
2. Préparer les modèles selon le guide de ce dépôt, démarrer `python -m engine.inference` sur l’interface de boucle locale. Si l’application se trouve dans un autre conteneur, utiliser un réseau interne dédié avec filtrage des pairs autorisés, définir `MODELS_BIND` en conséquence et remplacer le nom d’hôte ci-dessous par le nom DNS du service. Le port 8766 est un port d’inférence privé, dépourvu de gestion de comptes. Ne jamais le publier sur Internet ni le transmettre au navigateur.
3. Définir les variables suivantes **dans le serveur applicatif Ollobu**, pour une exécution sur le même hôte. Ces adresses sont des bases sans chemin. Le processus d’inférence lui-même n’a besoin d’aucune de ces trois variables.

```dotenv
VOICE_STT_PROVIDER=whisper-cpp
VOICE_STT_URL=http://127.0.0.1:8766
VOICE_KOKORO_URL=http://127.0.0.1:8766
```

4. Sélectionner `whisper-cpp` et `kokoro` pour le compte de test dans les réglages existants. Vérifier les éventuelles surcharges par utilisateur, les voix privées de chaque compagnon et les modes temps réel qui court-circuitent ces fournisseurs. Ne jamais utiliser un champ d’URL libre côté utilisateur pour viser le réseau interne. La variable générale `VOICE_TTS_PROVIDER` de la version examinée vise Piper ou un serveur compatible OpenAI. Le point d’entrée Kokoro est indépendant.
5. Contrôler `GET /health`, puis charger réellement les modèles avec les essais ci-dessous. L’initialisation est différée. Vérifier la présence de la voix retenue dans `GET /v1/audio/voices`. Le catalogue de la démo peut afficher davantage de moteurs locaux que le point d’entrée Kokoro. Utiliser uniquement les identifiants que le fournisseur renvoie et dont les droits sont validés.
6. Tester une dictée via `POST /api/voice/transcribe?bot=<id>&lang=fr-FR` avec WAV mono PCM16 16 kHz. Vérifier le texte éditable et l’absence totale de soumission au chat. Tester ensuite l’appel et l’interruption, y compris pendant une réponse de l’agent, sans déclencher d’action réelle. Contrôler les événements, les coûts, les refus d’accès entre comptes et le redémarrage.
7. Pour revenir en arrière, fermer les appels, restaurer les configurations précédentes sur le serveur et les comptes de test, redémarrer ce serveur de test et confirmer le retour des anciens fournisseurs. Aucune migration des conversations, des personnages ou des identifiants d’Ollobu.

## Détail des contrats

Le client applicatif envoie `hello` puis des blocs PCM mono signés little-endian 16 kHz. Le service d’inférence reçoit le WAV reconstruit dans le champ multipart `file` avec `language`, `response_format=json`, `temperature` et `no_context=true`. La réponse contient `text`. Le moteur ne doit jamais réutiliser le contexte du précédent locuteur.

Les requêtes Kokoro contiennent `model`, `input`, `voice`, `speed` facultatif, `response_format` et `stream`. Le mode fichier retourne un WAV. Le mode PCM retourne du mono signé little-endian 24 kHz. L’adaptateur Ollobu peut alors encapsuler les fragments en WAV indépendants, 50 ms pour le premier puis 200 ms. Ce découpage ne garantit pas que le modèle ONNX sache produire le premier son avant d’avoir synthétisé toute la phrase. Mesurer séparément la génération et le transport.

Un en-tête `audio` précède chaque binaire. L’acquittement `played` libère le crédit uniquement à la fin de la lecture de ce fragment. Le banc ajoute `rendered` pour le premier bloc rendu. L’application examinée ne connaît pas cet accusé. Réutiliser ses propres mesures natives et introduire toute nouvelle capacité par négociation. Les timings IPA du banc ne traversent pas un flux PCM brut. Conserver l’aligneur local validé sur le WAV lorsqu’il existe ou n’utiliser que l’énergie réelle.

## Vérification exécutable avec le code source original

Sur un poste de confiance possédant déjà une copie complète du dépôt applicatif, avec Node 24, Git récent, FFmpeg compilé avec Flite et l’environnement Python du projet activé, lancer depuis la racine de Voix-Ollobu. Le serveur local destiné à l’essai doit être lancé séparément. Le test lit les modules TypeScript en mémoire, sans les ajouter au dépôt, sans toucher à la copie originale et sans récupération Git à la demande.

```sh
export OLLOBU_CHECKOUT=/chemin/local/grok-sklubs
export OLLOBU_REV=49309ac441f136f1df6e8ee113b522d4697bbbe7
export OLLOBU_TEST_STT_URL=http://127.0.0.1:8766
node --test --test-name-pattern=ServerCall tests/ollobu-mobile.mjs
```

Le test branche la vraie classe mobile `ServerCall` sur la vraie classe Python `Session` par un canal de messages local. Le port audio simulé injecte de la parole Flite RMS synthétique, contrôle les WAV Flite SLT, interrompt le premier tour, renvoie un ancien événement de lecture et vérifie le tour suivant. La VAD fonctionne sur le PCM et Whisper reçoit les véritables échantillons si l’URL STT est fournie. Sans cette variable, le texte est imposé et le rapport mentionne `fixture`. Le dialogue utilise les règles locales. L’authentification réseau, le matériel natif, les enceintes et les actions d’Ollobu sont hors de ce périmètre.

Pour éprouver également les vrais clients TypeScript `kokoroVoices`, `kokoroTts`, `kokoroTtsStream`, `whisperFields` et `whisperText`, utiliser le processus d’inférence local avec télémétrie désactivée, sans accès sortant. Le banc de test refuse les adresses autres que la boucle locale IPv4. Les deux tests sont explicitement ignorés lorsque leurs prérequis externes manquent.

```sh
export OLLOBU_TEST_MODELS_URL=http://127.0.0.1:8766
node --test tests/ollobu-mobile.mjs
OLLOBU_REV=worktree node --test tests/ollobu-mobile.mjs
```

### Résultat de l’essai de compatibilité mobile du 27 décembre 2026

| Source de `mobile/src/voice/serverCall.ts` | Écoute avant confirmation | Sortie sur le port simulé avec Whisper base |
| --- | --- | --- |
| Commit de référence, blob `9c03d3f716db00e589ef2645c9c9b7a480951257` | Oui, défaut observé | 16 WAV dont 1 interrompu et 15 acquittés |
| Copie modifiée, blob `83a837ecc1fe983ba07090c8619da60e57b7ba0c` | Non, lorsque le serveur déclare `captureAck:true` | 16 WAV dont 1 interrompu et 15 acquittés |

Une signature identique de fichier ne certifie pas l’ensemble de la copie de travail. Cette seconde ligne n’est attribuée à aucune branche publiée. Ces résultats vérifient les échanges de données, sans mesure de sortie physique.

**Défaut à corriger avant activation.** Dans le commit de référence, le client web et le client mobile affichent l’écoute dès `ready`. La copie modifiée du mobile sait attendre un `capture_ready` si la capacité est déclarée. Le serveur `server/src/voice/session.ts` de la référence et celui de la copie examinée ne l’annoncent pas. Modifier les deux extrémités dans Ollobu lors du raccordement, maintenir le statut de connexion jusqu’au premier PCM valide reçu et recommencer après mise en sourdine ou reconnexion. La seule modification des URL des fournisseurs ne corrige pas cette indication. Le SDK v1 applique déjà cette règle. Avec `native:true` il utilise le premier événement VAD positif comme preuve minimale sur les serveurs anciens.

## Recette par plateforme avant ouverture

| Cible | Permission et chemin à conserver | Contrôles sur appareil |
| --- | --- | --- |
| Web | HTTPS ou localhost, geste initial, accès micro limité à l’origine du client | Refus, retrait, micro USB, casque, sélection de sortie lorsque disponible, onglet masqué, fermeture de toutes les pistes |
| iPhone | Module Swift existant et demande d’autorisation native. Vérifier le texte d’usage du micro dans le binaire. Respecter `SKLUBOTVoicePreview` et `iosPreviewEnabled` | Refus puis autorisation, appel entrant, haut-parleur, changement Bluetooth, interruption par le système. Garder la version publique désactivée jusqu’à validation |
| Android | Module Kotlin existant, `RECORD_AUDIO`, routage, service au premier plan de type microphone déclaré dans le manifeste | Refus, verrouillage, notification, perte de focus, Bluetooth et libération du service à la fin |
| Windows | Client web ou conteneur applicatif existant, autorisations microphone du système et de l’origine approuvée | Refus système, casque USB, bascule de périphérique, mise en veille, reprise, absence de capture résiduelle |
| macOS | Client web ou conteneur signé, autorisation système et texte d’usage du micro dans l’application distribuée | Refus puis réouverture, routage, veille, changement de sortie, fermeture, binaire signé |

Ne pas faire fonctionner le nouveau lecteur à côté du lecteur Ollobu sur le même appel. Pour une intégration web qui ne possède aucun lecteur, `new VoiceClient({native:true, mode:'call', botId, consent:true, lang:'fr-FR', onEvent})` utilise le cookie de même origine et `/api/voice/:botId`. Ce mode n’émet ni ticket de démonstration ni commande de préécoute. Avant tout essai natif, confirmer les fournisseurs locaux et la politique de coût du compte Ollobu.

## Correctif facultatif de confirmation du micro

Le générateur [prepare_capture_patch.py](../scripts/prepare_capture_patch.py) lit exclusivement les cinq objets Git vérifiés du commit `49309ac441f136f1df6e8ee113b522d4697bbbe7`. Il construit le diff en mémoire et l’écrit sur la sortie standard. Il ne consulte pas les fichiers modifiés du chantier en cours. Aucun accès réseau, aucune modification du dépôt source, aucune fusion. Le diff contient le contexte privé d’Ollobu. Le conserver hors Git et des journaux partagés. Sur une copie locale autorisée et complète, définir `OLLOBU_CHECKOUT` comme indiqué ci-dessus puis exécuter les commandes dans un terminal privé.

```sh
umask 077
review_dir="$(mktemp -d)"
python3 scripts/prepare_capture_patch.py --checkout "$OLLOBU_CHECKOUT" > "$review_dir/capture.patch"
git apply --stat "$review_dir/capture.patch"
OLLOBU_CHECKOUT="$OLLOBU_CHECKOUT" node --test tests/ollobu-capture.mjs
```

Le test nécessite TypeScript résolu depuis `mobile/package.json` dans le dépôt source. Il applique le correctif à cinq **copies temporaires** de la révision de référence et les supprime en fin de test. Chaque fichier TypeScript ou TSX est transpilé, puis le test exerce les fonctions modifiées avec des dépendances inertes.

| Fichier Ollobu | Comportement proposé |
| --- | --- |
| `server/src/voice/session.ts` | Déclarer `captureAck:true` en mode classique et temps réel. Émettre `capture_ready` après réception d’une première trame PCM non vide, de taille paire et admissible, hors sourdine, après contrôle des droits. |
| `mobile/src/voice/serverCall.ts` | Ne confirmer qu’après envoi de PCM et accusé correspondant au cycle du micro. Recommencer à la reconnexion et à la reprise. |
| `web/src/lib/voice.ts` | Même règle, y compris au remplacement du microphone. Refuser les accusés d’un ancien cycle grâce à `captureEpoch`. |
| `web/src/components/CallBar.tsx` | Afficher la connexion et laisser le halo au repos jusqu’à la preuve de réception. |
| `mobile/src/components/CallPanel.tsx` | Distinguer une connexion ouverte et un microphone confirmé dans le libellé de l’appel serveur. |

Avec un serveur antérieur sans capacité annoncée, les clients modifiés attendent une détection de parole positive après l’envoi de PCM. Une trame silencieuse peut légitimement confirmer le transport du micro. Elle ne démontre ni présence d’une voix ni intelligibilité.

Le contrôle du 27 décembre 2026 a réussi avec TypeScript 6.0.3. Les branches classique et temps réel du gestionnaire ont été exécutées sur doubles locaux, sans connexion à un fournisseur temps réel. Les deux clients ont rejeté l’accusé prématuré, puis celui du cycle précédent après reprise. Les deux libellés et le halo web ont été vérifiés. Ce contrôle ne remplace ni la vérification des types du dépôt complet, ni les suites web et mobile, ni une recette sur téléphone. Réconcilier le diff avec le candidat actif avant toute application. Ne pas écraser les travaux simultanés sur les visèmes et les appels.

## Changements V2

Le client TypeScript de référence vérifie les identifiants Kokoro au format langue, genre, souligné et nom. Le nouveau timbre Nacre est donc annoncé sous `ff_nacre` par la route des modèles. Le studio utilise son identifiant `fr-nacre`. Le serveur traite les deux identifiants avec le même réglage. Le client original a récupéré le catalogue et décodé le WAV français de cette variante au cours du [test d’intégration](v2/compatibility.txt). Le choix automatique des compagnons n’a pas été modifié. Vérifier la sélection manuelle et la sauvegarde dans chaque client avant la diffusion.

| Capacité | État du raccordement |
|---|---|
| Reconnaissance, synthèse française et diction | Contrats HTTP existants, clients TypeScript originaux testés |
| Anticipation et marge de pause | Studio Voix-Ollobu. Le serveur historique garde sa propre détection. Évaluer son adaptation sur une branche dédiée, sans ajouter de second socket |
| Filtre de retour direct | SDK Web Audio v1. Le client historique reste inchangé. Comparer les enregistrements à partir du même matériel avant de porter le filtre |
| Résultats d’agents | [Adaptateur du SDK](sdk.md) testé contre le catalogue local. Conserver les vérifications de droits, l’annulation des tâches et les outils du serveur applicatif |
| Personnalité et historique | Le studio teste les consignes, le style et les confirmations de lecture. En intégration, la mémoire et le profil d’Ollobu font autorité |

## Candidat V3 et travaux simultanés

Les clients de l’application et le studio utilisent déjà les mêmes contrats d’inférence. Les tests de compatibilité supplémentaires comparent le commit de référence et les fichiers locaux en cours de travail. La copie Web en cours annonçait encore l’écoute à la réception de `ready`. La copie mobile avait déjà un état `capturePending`, mais autorisait une reprise sans nouveau PCM. Le serveur classique et le pont temps réel devaient émettre un reçu correspondant à la génération active du micro. Le générateur maintient les deux versions du correctif. Aucune opération Git n’est réalisée sur l’application.

La commande suivante crée le diff de la copie de travail uniquement si les cinq empreintes correspondent. Enlever `--worktree` pour la révision Git historique. Toute nouvelle différence doit faire l’objet d’une réconciliation. Pour la revue, générer le fichier dans un dossier privé hors dépôt, à partir de la racine de Voix-Ollobu.

```sh
python -m scripts.prepare_capture_patch --checkout "$OLLOBU_CHECKOUT" --worktree > ../capture-candidate.patch
git -C "$OLLOBU_CHECKOUT" apply --check < ../capture-candidate.patch
OLLOBU_REV=worktree node --test tests/ollobu-capture.mjs tests/ollobu-companion.mjs
```

Le pilote du SDK utilise les identifiants de compagnon et les données de mouvement de l’application. Le contrôle compare les deux catalogues de 177 identifiants et vérifie les poses sur des pistes de test. L’identifiant indique le personnage à conserver. Il ne justifie aucune régénération des dessins. L’animation de démonstration isolée visualise les événements du SDK. L’application continue d’employer son propre rendu.

Pour le raccordement des tâches, l’application doit fournir à `agentResults` la promesse du moteur d’agent existant, ses droits, le compte authentifié, l’identifiant du compagnon et l’appel. Seul un résultat autorisé peut être transmis au client. La validation des actions et la facturation restent sur le serveur d’Ollobu. Le mode direct expérimental du studio ne doit pas recevoir l’autorité d’exécuter ou de déléguer des actions.

Avant toute fusion, évaluer sur la branche cible les tests mobiles qui supposent une activation immédiate, le typage complet du serveur, du web et du mobile et le comportement de la sortie native. Réaliser les tests sur appareils réels. Pour revenir en arrière, restaurer les fournisseurs précédents et retirer le correctif comme une seule modification sur la branche de revue. Les voix et préférences privées d’Ollobu ne sont pas migrées par ce dépôt.

Les attentes historiques de `mobile/__tests__/voice.test.ts` ont fait l’objet d’un second correctif. Générer son diff avec `python -m scripts.prepare_mobile_tests --checkout "$OLLOBU_CHECKOUT"`. L’option `--test` applique ce correctif et celui de capture sur des copies temporaires vérifiées puis exécute la suite ciblée avec les dépendances Jest existantes. L’empreinte du fichier de départ est `52aca9f275a737940abfe680bc099cb9441cca0a`. Les 38 tests passent sur cette copie. L’ancienne attente d’une écoute immédiate a été remplacée par une vérification d’attente, puis un reçu valide ou une détection de parole sur l’ancien protocole. Voir [le relevé](v3/jest.txt).

## Intégration de l’apprentissage V5

Le [studio](../APPRENTISSAGE.md) teste la boucle de décision. Le dépôt de l’application reste inchangé. Pour conserver un seul circuit d’appel, faire porter la décision au serveur authentifié d’Ollobu et garder le WebSocket existant.

1. Associer l’espace de travail, l’utilisateur et le compagnon à une portée interne opaque vérifiée côté serveur. Les clés locales du studio représentent des comptes de test. Une clé partagée par une entreprise entière ne permet pas d’isoler ses utilisateurs. Vérifier les droits de lecture, de retour, de décision et de suppression dans l’application avant de déléguer une opération.
2. À chaque début de parole, prendre la révision du carnet et le mode. Transmettre uniquement l’identifiant du [lexique autorisé](lexique-packaging.md) au fournisseur local si la langue explicite convient. Détruire l’état provisoire lors d’une interruption, d’un changement d’identité ou d’une révocation.
3. Corriger la transcription **finale** admissible une seule fois avant affichage, après vérification de la révision. Conserver la dictée dans l’éditeur sans envoi. Pour un appel, conserver les outils, l’historique, les confirmations et la validation métier dans Ollobu. Une correction de nom ne sélectionne aucun client et ne valide aucune opération.
4. Signaler le premier rendu Web Audio à partir du lecteur actif. Sur les appareils natifs, attendre une preuve fournie par le lecteur de l’application. Si elle manque, laisser le délai vide. Les seuls appels HTTP au fournisseur d’inférence ne donnent pas accès au signal de sortie.
5. Acheminer les [décisions explicites](api.md#apprentissage-facultatif) par le serveur de confiance. Ne jamais autoriser le modèle de dialogue à approuver ses propres propositions. Exécuter les contrôles de deux comptes et le test de révocation avant un pilote multi-utilisateur.

La version actuelle ne fournit pas de service de décision multi-entreprises directement déployé. Les routes de contrôle par clé restent réservées à un environnement privé de test.
