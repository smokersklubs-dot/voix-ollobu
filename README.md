# Voix Ollobu · V21 en qualification

> **Périmètre de livraison — 31 décembre 2026.** La RTX 4060 personnelle et le trajet d’inférence via le PC ne sont plus des prérequis. La recette de référence utilise le CPU et, pour les essais séparés autorisés, des ressources GPU gratuites disponibles. Les anciens diagnostics et outils GPU sont conservés comme historique et compatibilité facultative, sans relance automatique ni validation artificielle. Les mesures de latence, les appareils physiques, la qualité des réponses et les protections restent exigés. La cible de 95 % de réponses utiles sous 800 ms n’est pas déclarée atteinte. Aucune campagne sur Contabo, dépense, fusion ou mise en production sans autorisation distincte.


[Comparer les 25 tours](docs/v21/qualification.md) · [Écouter les voix dans l’Atelier](docs/v21/qualification.md#vérifier-et-écouter) · [Émotions](docs/v21/emotions.md) · [Résultats V21](docs/v21/mesures/bilan.json) · [Diagnostic Windows](docs/v20/windows.md)

**Objectif de 95 % sous 800 ms non atteint.** Sur 25 tours français avec voix d’entrée synthétique, la V21 donne 21 réponses justes, dont 4 sous 800 ms. Le témoin en donne respectivement 17 et 4. La médiane V21 atteint 1 061 ms et le P95 2 062 ms. Les options de dialogue et d’intonation restent désactivées par défaut. Les téléphones physiques et le trajet vers le serveur autorisé restent à qualifier ; le GPU personnel est hors périmètre.

## V20 en qualification

[Comparer les six réglages](docs/v20/qualification.md) · [Écouter les échanges](docs/v20/qualification.md#écouter-les-réponses-en-privé) · [Tester son GPU Windows](docs/v20/windows.md) · [Parcours mobiles](docs/v20/mobile/qualification.md)

**L’objectif de 95 % sous 800 ms reste à atteindre.** Lors de cette campagne CPU, les six réglages ont chacun reçu les mêmes 16 questions en français. Le témoin obtient le meilleur résultat de rapidité utile, avec 3 succès sur 16. Les options de dialogue V19, seules ou combinées aux autres réglages V19, atteignent 12 réponses justes sur 16. Le profil de réponse directe V20 reste facultatif. Aucun des essais sur navigateur ne certifie le fonctionnement sur un téléphone physique.

## V19 en qualification

[Comparer les 82 rendus](docs/v19/qualification.md) · [Ouvrir l’Atelier](docs/v16/atelier.md) · [Tester son GPU Windows](docs/v19/pc.md) · [Résultats V19](docs/v19/bilan.json)

Sur le banc CPU avec Qwen3 1,7B et une entrée française synthétique, les réponses jugées justes passent de 27 à 33 sur 41. Les réponses utiles sous 800 ms reculent de 17 à 15 sur 41. **La cible de 95 % reste hors d’atteinte sur ce banc.** Les trois réglages restent facultatifs. Dans l’Atelier, ouvrir **Performances** pour comparer les délais et lire le rapport local du GPU.

## V18 en qualification

[Comparer les trois profils](docs/v18/qualification.md) · [Ouvrir l’Atelier](docs/v16/atelier.md) · [Calcul GPU](docs/v18/gpu.md) · [Relais PC et serveur](docs/v18/agent.md) · [Mesures cumulées](docs/v18/campagne.json)

**95 % de réponses utiles sous 800 ms reste l’objectif.** Sur 123 tours avec entrée vocale synthétique et rendu Chromium, le meilleur résultat CPU est de 16/41, soit 39 %. Les profils Qwen3 1,7B et 4B Instruct sont facultatifs. Le 0,6B reste le modèle initial. Le repli CPU est vérifié sur ce banc. La RTX 4060, le VPS distant et les téléphones physiques restent à tester.

## V17 en qualification

[Mesures avant et après](docs/v17/latence.md) · [Ouvrir l’Atelier](docs/v16/atelier.md) · [Bilan des deux passages](docs/v17/bilan.json)

Sur le banc CPU local, la médiane des réponses Qwen passe de 785 à 725,5 ms. **14 sur 24** commencent sous 800 ms. Le P90 reste à 1 080 ms et des erreurs de contenu subsistent. Dans l’Atelier, ouvrir **Performances** pour suivre les étapes du délai. Les deux options expérimentales sont désactivées par défaut. Ces mesures sur entrée synthétique excluent le réseau distant et les appareils physiques.

## V16 en qualification

[Atelier vocal interne et fichier autonome](docs/v16/atelier.md) · [Assistant Windows](scripts/windows/agent/README.md) · [Activation VPS et SDK](docs/v16/qualification.md) · [Mesures audio](docs/v16/audio.md) · [Comparaison Qwen3](docs/v16/comparatif.md)

**Pour essayer la V16**, extraire le dépôt complet et ouvrir `Install-Ollobu.cmd` sur Windows. Le formulaire propose la détection du matériel, le choix du modèle, l’installation audio facultative et l’association au studio. Le serveur vocal de test doit être configuré au préalable.

Le PC du client peut traiter la reconnaissance avec Whisper et la synthèse avec Kokoro en français ou en anglais. Le dialogue peut utiliser l’un des trois modèles locaux autorisés. L’audio nécessite un accord distinct pour chaque appel. Le serveur assure le relais et conserve les contrats précédents.

**Limites** — Le PC et le serveur ont été testés sur un même hôte Linux et le module audio sur Windows Server. Les temps de restitution ne satisfont pas la cible de 800 ms. Le pilote de la carte graphique, le réseau client, la distribution signée et les essais sur appareils physiques restent à valider.

## V15 en qualification

**Agent Windows facultatif pour le dialogue.** Un utilisateur peut associer son PC et consentir au calcul pour un appel. Le serveur conserve la reconnaissance, la synthèse et une génération de secours sur CPU. Le studio affiche le trajet des réponses et les délais de rendu séparément. Option inactive par défaut, réservée au dialogue Qwen local du pilote.

[Configuration du VPS et association](docs/v15/agent-windows.md) · [Menu Windows](scripts/windows/agent/README.md) · [Essais du repli et latence](docs/v15/latence.md)

**Mesures** — Sur le banc CPU avec entrée synthétique, 4 tours sur 16 passent sous 800 ms, pour une médiane de 1 025 ms. Les deux appels de quatre tours utilisent un substitut au calcul GPU et le vrai moteur vocal pour la reprise CPU. La RTX 4060, le réseau client et la sortie acoustique restent à mesurer.

## V9 à V14

[Installation des voix et résultats](docs/v9/qualification.md) · [Délais](docs/v11/qualification.md) · [Adaptateur Ollobu](docs/v12/integration-mobile.md) · [iPhone et Samsung](docs/v13/mobile.md) · [Usage par entreprise](docs/v14/commerce.md)

**Pilote privé sur CPU.** Le studio propose 32 langues en option. Les essais de synthèse ont produit 182 extraits. L’audit distingue 147 profils natifs de Kokoro et Kitten dans 14 langues, quatre mélanges et dix préréglages Supertonic. Aucun de ces nombres ne garantit un nombre de personnes distinctes ou des droits de revente. Les licences et les instructions de téléchargement sont dans le [guide des packs](docs/v9/qualification.md#activation-locale-et-licences).

**Limites actuelles.** Sur 32 phrases synthétiques, Whisper a rendu 32 brouillons dont 20 identiques après normalisation. La consultation rapide d’une commande passe sous 800 ms dans deux essais. La conversation libre reste au-dessus de la cible. Les profils mobiles de Chromium ne remplacent pas la recette sur téléphones physiques.

Le studio, le SDK et les routes Ollobu existants conservent leurs contrats. Les packs supplémentaires et les forfaits sont désactivés par défaut. Le worker privé et la page de test doivent rester hors exposition publique.

## Historique V8

[Rapport V8](docs/v8/qualification.md) · [Test iPhone et Samsung](docs/v8/mobile.md) · [Écoute comparative](docs/v8/intonation.md) · [Synchronisation des lèvres](docs/v8/visemes.md) · [Contrôles GitHub](docs/v8/ci.md)

## V4 à V6 consolidées sur la V8

[État de l’intégration et limites](docs/consolidation/qualification.md) · [Langues, voix libres et écoute hors ligne](docs/consolidation/langues.md) · [SDK privé](docs/consolidation/sdk.md) · [Apprentissage en entreprise](docs/consolidation/apprentissage.md) · [Réglage des niveaux](docs/consolidation/niveaux.md)

**Trois langues au studio et quatre langues supplémentaires en essai sur l’API privée.** Le banc a produit 66 extraits, dont deux mélanges. Whisper a retrouvé le texte de 53 extraits après normalisation. Une phrase par langue ne suffit pas à qualifier des appels clients.

**Objectif de 800 ms encore ouvert.** Sur les 16 tours de référence, dernier relevé à 920,5 ms de médiane et 3 départs sous 800 ms. Le relevé V8 précédent donnait 966 ms et 6 départs sous le seuil. Sur les 12 réponses Qwen de la nouvelle passe, la médiane vaut 1 105,5 ms. Les essais iPhone et Samsung sur matériel restent à faire.

Après [installation locale](#installation-locale-vérifiable-sans-docker) et ajout du pack Pico, ouvrir le studio sur le poste de test. Choisir **Appel**, **Français** et Amélie ou Théo. La ligne **Du micro à la voix rendue** inclut la détection du silence. Le profil rapide est facultatif. Pour un téléphone, suivre le [guide du banc HTTPS](docs/v8/mobile.md).

```sh
VOICE_LOW_LATENCY=1 VOICE_KITTEN_FR=pico WHISPER_THREADS=6 VOICE_LLM_THREADS=6 MODEL_THREADS=3 python appel_vocal.py --studio
```

## Références de la V7

[Dialogue local et résultats](docs/v7/qualification.md) · [Mise en route HTTPS](docs/v7/telephones.md) · [Expression](docs/v7/emotions.md) · [Repères phonétiques](docs/v7/visemes.md)

## Références de la V6

[Mesures et limites VOIX-13 à VOIX-22](docs/qualification-v6.md) · [Activer le suivi de commande et les missions](docs/v6/entreprises.md) · [Voix et animations](docs/v6/emotions.md) · [Recette mobile](docs/device-check.md) · [Pont Asterisk](docs/telephonie-v6.md)

Sur CPU chaud et dans Chromium, le premier mot du statut de commande commence en **468 ms de médiane** sur 16 consultations françaises synthétiques, contre 830 ms en référence. Le profil de dialogue ouvert avec Qwen reste au-dessus de 800 ms. Aucun essai acoustique sur appareil physique ne figure dans ces chiffres.

Le démarrage normal conserve la conversation libre. Pour essayer les tâches, utiliser le [profil de consultation](docs/v6/entreprises.md) et ouvrir **Commandes et missions**. La mémoire de commande est facultative. Une relance demande une confirmation distincte. Un appel interrompu ne peut pas valider une mission.

## Fonctions conservées de la V5

[Apprentissage en sept étapes](APPRENTISSAGE.md) · [Banc V5](docs/qualification-v5.md) · [Essai sur deux comptes](docs/dictee-v5.md) · [Lexique packaging FR, EN, ZH](docs/lexique-packaging.md)

Le studio peut proposer une correction, conserver la décision et lancer un essai réversible par compte, compagnon, langue et mode. Dans **Accès au studio**, ouvrir **Gérer l’apprentissage facultatif**. Le suivi est désactivé au départ. Le simulateur historique et son ancien JSON partagé ne fournissent aucune observation au studio. Les prototypes de [réglage fin](NIVEAU3_REGLAGE_FIN.md) et de [gestion des voix](NIVEAU4_VOIX_CLIENT.md) restent hors du circuit réel.

[Qualification VOIX-13 à VOIX-15](docs/qualification-v4.md) · [15 profils français et licences](docs/kitten-fr.md) · [Interface d’Ollobu](docs/integration.md)

La référence V4 affiche les sept étapes du tour, permet de comparer Amélie et Théo, et met la lecture en pause localement quand on reprend la parole. Sur trois essais français par version, la médiane entre la dernière trame active et le premier signal logiciel passe de 2 510 à 1 851 ms. La référence V4 dépassait donc le seuil de 800 ms. Version de test sur CPU Linux x86-64.

Cette branche réunit le travail de la [V3](docs/qualification-v3.md) et les ajouts du simulateur de `main`. Pour un appel avec modèles locaux, démarrer **uniquement le studio** comme indiqué ci-dessous. Sans argument, `python appel_vocal.py` lance un scénario texte, micro fermé. Le [guide du simulateur](#historique-du-simulateur), les routes historiques du port 8770 et le registre de langues décrivent des prototypes séparés des preuves audio. Ne pas exposer ces prototypes ni démarrer la pile historique en parallèle.

**Dans Ollobu, conserver le circuit d’appel de l’application.** Le serveur existant utilise directement les points d’inférence Whisper et Kokoro. Le studio sert à tester les moteurs sans ouvrir une seconde conversation dans l’application. Les agents, permissions, budgets, approbations et historiques d’Ollobu restent chez Ollobu.

## Intégration dans une application cliente

Le [parcours de suivi de commande](docs/clients.md) connecte le moteur à une application SQLite de démonstration. Deux comptes posent la même question au même bot et reçoivent chacun leur propre réponse vocale. Les tickets sont liés au mode par défaut. Les clients qui utilisent directement la route `POST /v1/tickets` doivent désormais préciser `mode`. Le SDK fourni le transmet.

| Objectif | Point de départ |
|---|---|
| Comparer les capacités des assistants | [Muse, Grok Bot, ChatGPT et les dots, Claude, Gemini, ElevenLabs et variantes](docs/comparatif.md) |
| Étudier la distribution et les intégrations | [Composants GitHub, WebRTC, SIP, actions et droits](docs/outils.md) |
| Tester une application cliente | [Exemple de consultation et mesures sur un et deux comptes](docs/clients.md) |
| Préécouter depuis Unity | [Exemple C# et limites de qualification](docs/unity.md) |
| Vérifier les essais clients V3 | [Essais après publication de la V3](docs/qualification-clients.md) |

## Première ouverture

Pour installer cette version depuis GitHub, récupérer la branche de revue puis suivre [le démarrage avec Docker](#essayer-sur-un-poste-avec-docker) ou [la procédure Linux](#installation-locale-vérifiable-sans-docker).

```sh
git clone --branch codex/voix-v6-13-22 --single-branch https://github.com/smokersklubs-dot/voix-ollobu.git
cd voix-ollobu
```

Le dépôt contient les sources, les tests et les rapports du banc synthétique. Le studio fonctionne en local. Les clés, les bases des comptes, les modèles et les enregistrements restent hors Git. Pour produire les 39 extraits à partir des modèles vérifiés, suivre [la procédure du catalogue](docs/voix.md#reproduire-les-extraits). Les anciens [lanceurs Windows](docs/windows.md) sont réservés à l’import d’une archive privée et ne sont pas nécessaires ici.

## Parler et comparer les voix

Le [studio](docs/studio.md) conserve les 37 voix Kokoro, deux mélanges et huit références de secours. Le pack Pico en ajoute quatre en français. Avec les trois packs, on dispose de quinze profils français supplémentaires. Les voix précédemment sélectionnées restent inchangées.

Après le démarrage, choisir **Écoute A/B** puis **Comparer Amélie et Théo**. En **Conversation**, choisir le français et sélectionner la voix souhaitée. Poser une question, interrompre la réponse, puis dire « répète » pour réécouter la dernière réponse complète disponible. Le test court « Est-ce que tu m’entends ? » vérifie le canal audio. Le modèle conversationnel de laboratoire peut inventer des informations. Une commande, un prix ou un envoi doivent être vérifiés dans l’application concernée.

Le [mode audio direct](docs/direct.md) est une expérience locale en anglais, sans mémoire entre les tours. Il requiert une préparation distincte. Le dialogue continu multilingue s’appuie sur Whisper, Qwen et Kokoro ou Kitten en français.

Le studio inclut une seconde couleur de voix française, Nacre. Elle combine deux profils du modèle public Kokoro. Le choix de style règle le débit et les pauses ainsi que la consigne de conversation du studio. Le moteur de dialogue du produit reste celui d’Ollobu. Les prises de parole anticipées sont traitées dans le SDK et le studio. Les applications raccordées uniquement aux points d’inférence reçoivent la diction française et les voix, avec leurs propres règles de tour de parole.

## Essayer sur un poste avec Docker

Prérequis de construction : Python 3.12, Docker avec Compose et BuildKit, conteneurs Linux x86-64, CPU avec AVX2 conseillé. Les commandes de préparation téléchargent les paquets et environ 1,10 Go de modèles publics sans clé d’API. Prévoir de la place supplémentaire pour les compilations. Les poids sont contrôlés par SHA-256 et restent hors Git. Aucune saisie réelle de microphone avant la mise en route et l’accord dans l’interface.

Dans le dossier contenant ce README, exécuter les trois premières commandes une fois. Sous Windows, remplacer `python` par `py -3.12` si nécessaire.

```sh
python -m scripts.init
python -m scripts.models
python -m scripts.kitten_fr --pack pico
VOICE_KITTEN_FR=pico docker compose config --quiet
VOICE_KITTEN_FR=pico docker compose up --build
```

Ouvrir [le studio local](http://127.0.0.1:8765) ou [la page qui interdit le microphone](http://127.0.0.1:8765/?noMic=1) pour une écoute A/B sans capture. Retrouver la valeur du compte `studio` dans le fichier local `.env` et coller uniquement la valeur de sa clé dans le studio. Garder cette clé privée. Utiliser un identifiant de compagnon de test comme `demo`. L’initialisation refuse d’écraser un compte existant. La compilation de llama.cpp peut prendre plusieurs minutes. Les modèles sont préchargés au démarrage. La recette détaillée ci-dessous a été exécutée directement sous Linux, la configuration Compose a été validée séparément.

1. Cocher l’autorisation. Dans **Écoute A/B**, essayer Siwis et Nacre sur le même texte, puis Heart et Michael en anglais. Le micro reste fermé en préécoute.
2. Dans **Conversation**, autoriser le micro, attendre la confirmation de réception, demander « Quelle est la capitale de la France ? » et parler pendant la réponse. Vérifier l’arrêt du premier tour et l’absence de légende tardive. Commencer au casque.
3. Dans **Dictée**, dicter puis éditer le brouillon. Il n’existe aucune commande d’envoi au chat dans ce mode. Copier le texte avant de fermer la page ou de changer de compte.
4. Essayer le changement de langue entre deux tours. Les réglages de voix, style, langue et débit d’appel sont stockés par compte et compagnon. Les identifiants du studio sont indépendants des comptes réels.
5. Pour arrêter le studio, utiliser Ctrl+C puis `docker compose down`. Le volume des préférences est conservé. Pour les effacer, utiliser le bouton dédié du studio avant l’arrêt. Voir [sauvegarde et restauration](docs/sauvegarde.md).

## Installation locale vérifiable sans Docker

Sous Linux avec Python 3.12, Git, GCC et G++, Make, libgomp, libseccomp2, FFmpeg compilé avec Flite et un système de fichiers /proc. La procédure utilise un environnement virtuel. Elle conserve le modèle de conversation sur le CPU et n’engage aucun abonnement. Pour un poste Windows ou macOS, utiliser des conteneurs Linux ou un serveur de test Linux. Les navigateurs distants nécessitent une origine HTTPS autorisée et une passerelle privée.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
export CC=gcc CXX=g++ CMAKE_BUILD_PARALLEL_LEVEL=3
export CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_OPENMP=ON"
python -m pip install --no-binary=llama-cpp-python -r requirements-models.txt -c constraints-linux.txt
python -m pip check
python -m scripts.init
python -m scripts.models
python -m scripts.kitten_fr --pack pico
VOICE_KITTEN_FR=pico python appel_vocal.py --studio
```

Ouvrir [le studio local](http://127.0.0.1:8765) et utiliser la clé du compte de test générée dans `.env`. Si le compte existe déjà, omettre `scripts.init`. Le lanceur démarre les deux processus sur la boucle locale, attend les modèles et termine les deux à la fermeture. Le fichier `.env` attendu par le lanceur contient uniquement la ligne générée. Pour un hébergement contrôlé avec plusieurs comptes, configurer directement les variables des services, en utilisant une clé aléatoire distincte par compte. Ne jamais publier le port 8766. Le studio de démonstration n’est pas destiné à une exposition publique.

## Répéter les contrôles

Le répertoire des sources reste le dossier de travail. Utiliser Node 24 pour le SDK. Les tests de compatibilité supplémentaires demandent une copie d’Ollobu comme indiqué dans le [guide de raccordement](docs/integration.md).

```sh
python -W error -m unittest discover -v
node --test tests/sdk*.mjs
python -m scripts.models --benchmark
python -m scripts.qualify
python -m scripts.auto
python -m scripts.duplex
python -m pip install playwright==1.62.0
python -m playwright install chromium
python -m scripts.acceptance --pico --out essai-synthetique/serie-1.json
python -m tests.browser_call_trace
python -m tests.browser_learning
python -m tests.browser_duplex_delay
python -m tests.browser_echo
python -m tests.browser_companion
python -m tests.browser_studio_local
python -m scripts.listen_call --pico --out essai-synthetique/appel
```

Arrêter les services locaux avant `duplex`, `acceptance` et `listen_call`. Ces trois scripts démarrent seuls leur environnement de test, utilisent des clés temporaires, puis ferment les processus. Pour un Chromium déjà disponible, définir `CHROMIUM_PATH`. Les scripts de mesure réécrivent leurs rapports JSON, conserver une copie des preuves de référence pour une comparaison. Le script `listen_call` enregistre uniquement les trois scénarios synthétiques fournis, jamais le micro physique. Choisir un répertoire neuf à chaque essai. La CI GitHub, à déclenchement manuel, vérifie le code sans téléchargement de poids lors des tests et sans déploiement.

## Repères

| Besoin | Document |
|---|---|
| Architecture, dépendances, isolation, variables | [Architecture](docs/architecture.md) |
| HTTP, flux WebSocket et erreurs | [API v1](docs/api.md) |
| Module JavaScript, AudioWorklet, animation | [SDK](docs/sdk.md) |
| Voix, licences, style et écoute | [Catalogue](docs/voix.md) |
| Interfaces d’Ollobu, correctif micro et plateformes | [Intégration](docs/integration.md) |
| Tests physiques et export des preuves | [Guide appareils](docs/device-check.md) |
| Modèle audio anglais intégré en option | [Mode direct](docs/direct.md) |
| Réglages des modèles, tests CPU et GPU | [Calcul local](docs/calcul-local.md) |
| Résultats les plus récents | [Qualification V5](docs/qualification-v5.md) |
| Mesures de réactivité | [Qualification V4](docs/qualification-v4.md) |
| Banc de référence | [Qualification V3](docs/qualification-v3.md) |
| Mesures, limites et plan de réception | [Banc V2](docs/qualification-v2.md) et [référence V1](docs/qualification.md) |

Aucune licence générale de redistribution de ce dépôt n’est accordée ici. Les dépendances et poids conservent leurs licences respectives.

## Historique du simulateur

<details>
<summary>Notice originale du prototype, à lire séparément du guide V5</summary>

# Voix Ollobu — le moteur vocal de Bernard

Le moteur vocal personnel de Bernard, pour son outil généraliste et son
travail en packaging personnalisé entre la France et la Chine.

```
Bernard parle
    |
Micro et détection de parole
    |
Oreilles : Whisper (français et chinois)
    |
Cerveau : modèle IA
    |
Découpage en phrases : parler dès la première phrase
    |
Voix : Piper, Kokoro ou service neuronal
    |
Bernard entend, et peut interrompre en parlant
```

La formule : **oreilles + cerveau + voix + faible latence = conversation**.

## Ce qui est dedans

- `moteur_vocal.py` : chef d'orchestre vocal testé — découpage en
  phrases, profils de voix France et Chine, cache audio, détection de
  parole, interruption, journal de latence
- `serveur_vocal.py` : petite API HTTP pour brancher l'outil de Bernard
  sur le moteur, avec jeton secret hors du code
- `appel_vocal.py` : boucle d'appel complète — écouter, comprendre,
  répondre, parler, être interrompu — avec simulation sans micro,
  clients Whisper et voix locale, historique et latences
- `docker-compose.vocal.yml` : oreilles Whisper et voix Piper en local,
  dans le même esprit que la pile vocale de `grok-sklubs`
- `GUIDE_MOTEUR_VOCAL.md` : le guide complet, les 7 pièces, les trois
  chemins de voix, le clonage de sa propre voix, la feuille de route
- `voicebox.py` et `INTEGRATION_VOICEBOX.md` : brancher Voicebox,
  studio vocal open source local, comme voix et oreilles du moteur
- `dictee.py` : vocal vers texte, dictée, transcription nettoyée, notes
- `compagnon.py` : appel vocal avec le compagnon, ton bot généraliste
- `clients.py` et `ARCHITECTURE_CLIENTS.md` : moteur interne sur
  serveur, pour tous les clients, espaces isolés, jetons révocables
- `langues.py`, `qualite.py`, `INTEGRATION_OLLOBU.md` : toutes les
  langues, contrôles qualité, contrat d'intégration application Ollobu
- `apprentissage.py` et `APPRENTISSAGE.md` : auto-amélioration pointue,
  observations, corrections, propositions validées par Bernard
- `vocabulaire.py` : vocabulaire packaging France-Chine branché aux
  oreilles Whisper et aux prononciations de la voix, niveau 2
- `reglage_fin.py` et `NIVEAU3_REGLAGE_FIN.md` : niveau 3 préparé,
  phrases validées par langue, mesures avant/après, retour arrière
- `voix_client.py` et `NIVEAU4_VOIX_CLIENT.md` : niveau 4 préparé,
  registre de test, suivi des versions et retrait des métadonnées
- `cerveau_local.py` et `CHOIX_MODELE_IA.md` décrivent le modèle local facultatif du simulateur historique. Sans `MODELE_LOCAL_URL`, les réponses sont explicitement simulées.
- `comptes.py` : plans, quotas mensuels dictée/appel, usage par
  client isolé, export facturation prêt (aucun paiement branché),
  journal d'audit sans secret
- `consentements.py` : consentements voix/dictée/appel/apprentissage
  versionnés, révocables, exportables, suppression complète bornée
- `phrases_test.py` : 90 phrases de test réelles, 6 par langue pour
  les 15 langues prêtes, contrôles d'écriture et notation
- `latence.py` : harnais de mesure oreilles/cerveau/voix/serveur,
  simulation intégrée, `--reel` à lancer sur le serveur CPU
- `client_micro.js` et `INTEGRATION_MICRO.md` : micro navigateur,
  push-to-talk et mains-libres, indicateur d'écoute obligatoire
- `GUIDE_DEPLOIEMENT_CPU_HTTPS.md` : déploiement serveur CPU 16 Go,
  pare-feu, Caddy HTTPS, sauvegarde, retour arrière
- `serveur_vocal.py` branché clients : jeton personnel par client,
  quotas comptés, consentements vérifiés, audio transcrit par
  Whisper si `WHISPER_URL` est défini
- tests : `test_moteur_vocal.py`, `test_comptes_consentements.py`,
  `test_latence_phrases.py`, `test_client_micro.py`,
  `test_serveur_ollobu.py`

## Essayer

```bash
python3 test_moteur_vocal.py
python3 test_serveur_ollobu.py
python3 latence.py --simulation
python3 appel_vocal.py
python3 -c "from moteur_vocal import MoteurVocal; print(MoteurVocal().etat())"
```

Serveur vocal, jeton hors du code :

```bash
VOIX_JETON=un-long-secret python3 serveur_vocal.py
```

Oreilles et voix locales :

```bash
docker compose -f docker-compose.vocal.yml up -d
```

Puis définir hors du code :

```bash
VOICE_STT_URL=http://localhost:8080
VOICE_TTS_URL=http://localhost:5000
```

Ou le service neuronal très naturel, clé hors du code et hors du chat :

```bash
VOIX_API_CLE=...
VOIX_NOM=...
```

## Règles

- Aucune clé, aucun secret dans le code, la mémoire ou les journaux
- Ne jamais faire dire de secrets à la voix
- Cloner uniquement sa propre voix, ou une voix avec accord clair
- Les enregistrements appartiennent à Bernard, effaçables sur demande
- Indiquer clairement quand le micro écoute

</details>

### V23 — comparaison expérimentale CPU

[MiniCPM5 Q4/Q8, Qwen et recette VPS isolée de 150 tours](docs/v23-cpu-models.md). Aucun changement du modèle par défaut.

### V24 — expérimentation CPU à faible latence

[Comparaison MiniCPM5 Q4 et LFM2.5, réglages Whisper et protocole V24](docs/v24-cpu-latency.md). Aucun score qualifiant nouveau à ce stade.
