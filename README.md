# Voix-Ollobu · V3

Moteur vocal local et studio de qualification. Version de test pour essais sur CPU Linux x86-64. Le [rapport de qualification V3](docs/qualification-v3.md) sépare les résultats audio, le navigateur, les contrats d’Ollobu et les essais matériels à effectuer.

**Dans Ollobu, conserver le circuit d’appel de l’application.** Le serveur existant utilise directement les points d’inférence Whisper et Kokoro. Le studio sert à tester les moteurs sans ouvrir une seconde conversation dans l’application. Les agents, permissions, budgets, approbations et historiques d’Ollobu restent chez Ollobu.

## Intégration dans une application cliente

Le [parcours de suivi de commande](docs/clients.md) connecte le moteur à une application SQLite de démonstration. Deux comptes posent la même question au même bot et reçoivent chacun leur propre réponse vocale. Les tickets sont liés au mode par défaut. Les clients qui utilisent directement la route `POST /v1/tickets` doivent désormais préciser `mode`. Le SDK fourni le transmet.

| Objectif | Point de départ |
|---|---|
| Comparer les capacités des assistants | [Muse, Grok Bot, ChatGPT et les dots, Claude, Gemini, ElevenLabs et variantes](docs/comparatif.md) |
| Étudier la distribution et les intégrations | [Composants GitHub, WebRTC, SIP, actions et droits](docs/outils.md) |
| Tester une application cliente | [Exemple de consultation et mesures sur un et deux comptes](docs/clients.md) |
| Préécouter depuis Unity | [Exemple C# et limites de qualification](docs/unity.md) |
| Vérifier la dernière révision | [Essais après publication de la V3](docs/qualification-clients.md) |

## Première ouverture

Pour installer cette version depuis GitHub, récupérer la branche de revue puis suivre [le démarrage avec Docker](#essayer-sur-un-poste-avec-docker) ou [la procédure Linux](#installation-locale-vérifiable-sans-docker).

```sh
git clone --branch codex/voix-locale --single-branch https://github.com/smokersklubs-dot/voix-ollobu.git
cd voix-ollobu
```

Le dépôt contient les sources, les tests et les rapports du banc synthétique. Le studio fonctionne en local. Les clés, les bases des comptes, les modèles et les enregistrements restent hors Git. Pour produire les 39 extraits à partir des modèles vérifiés, suivre [la procédure du catalogue](docs/voix.md#reproduire-les-extraits). Les anciens [lanceurs Windows](docs/windows.md) sont réservés à l’import d’une archive privée et ne sont pas nécessaires ici.

Si vous disposez de l’archive de livraison séparée, ouvrir `ecoute/Ollobu-Ecoute-V3.html` dans Chrome pour écouter les enregistrements sans installation, puis comparer les 39 extraits. Les silences et les chevauchements de la conversation sont conservés. Le studio interactif demande le service local décrit ci-dessous.

## Dialoguer en V3

Le [studio](docs/studio.md) regroupe 37 voix Kokoro, deux mélanges et huit références de secours. Le catalogue comporte deux timbres neuronaux français, 29 anglais et huit mandarin, mélanges inclus. Utiliser le casque au premier essai. Poser une question, interrompre la réponse, puis dire « répète » pour réécouter la dernière réponse complète disponible. Le test court « Est-ce que tu m’entends ? » vérifie le canal audio. Le modèle de conversation reste un petit modèle de laboratoire qui peut inventer des informations.

Le [mode audio direct](docs/direct.md) est une expérience locale en anglais, sans mémoire entre les tours. Il requiert une préparation distincte. Le dialogue continu multilingue s’appuie sur Whisper, Qwen et Kokoro.

Le studio inclut une seconde couleur de voix française, Nacre. Elle combine deux profils du modèle public Kokoro. Le choix de style règle le débit et les pauses ainsi que la consigne de conversation du studio. Le moteur de dialogue du produit reste celui d’Ollobu. Les prises de parole anticipées sont traitées dans le SDK et le studio. Les applications raccordées uniquement aux points d’inférence reçoivent la diction française et les voix, avec leurs propres règles de tour de parole.

## Essayer sur un poste avec Docker

Prérequis de construction : Python 3.12, Docker avec Compose et BuildKit, conteneurs Linux x86-64, CPU avec AVX2 conseillé. Les commandes de préparation téléchargent les paquets et environ 1,10 Go de modèles publics sans clé d’API. Prévoir de la place supplémentaire pour les compilations. Les poids sont contrôlés par SHA-256 et restent hors Git. Aucune saisie réelle de microphone avant la mise en route et l’accord dans l’interface.

Dans le dossier contenant ce README, exécuter les deux premières commandes une fois. Sous Windows, remplacer `python` par `py -3.12` si nécessaire.

```sh
python -m scripts.init
python -m scripts.models
docker compose config --quiet
docker compose up --build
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
python -m scripts.studio
```

Si le compte existe déjà, omettre `scripts.init`. Le lanceur démarre les deux processus sur la boucle locale, attend les modèles et termine les deux à la fermeture. Le fichier `.env` attendu par le lanceur contient uniquement la ligne générée. Pour un hébergement contrôlé avec plusieurs comptes, configurer directement les variables des services, en utilisant une clé aléatoire distincte par compte. Ne jamais publier le port 8766. Le studio de démonstration n’est pas destiné à une exposition publique.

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
python -m scripts.acceptance
python -m tests.browser_echo
python -m tests.browser_companion
python -m tests.browser_studio_local
python -m scripts.listen_call --out essai-synthetique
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
| Résultats les plus récents | [Qualification V3](docs/qualification-v3.md) |
| Mesures, limites et plan de réception | [Banc V2](docs/qualification-v2.md) et [référence V1](docs/qualification.md) |

Aucune licence générale de redistribution de ce dépôt n’est accordée ici. Les dépendances et poids conservent leurs licences respectives.
