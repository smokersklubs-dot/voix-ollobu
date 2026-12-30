# Catalogue et écoute

[Inventaire par langue, 66 essais et pistes de voix libres](consolidation/langues.md) · [Niveaux des 15 voix Kitten](consolidation/niveaux.md)

Le catalogue JSON est exposé par `GET /v1/voices`. Chaque entrée contient un identifiant stable, un nom, une langue, un timbre, un fournisseur, une licence et le champ `available`. Ce champ indique la détection d’un moteur ou la configuration d’une adresse privée. Seule une préécoute confirme que le moteur peut servir cette voix. Les identifiants Kokoro reprennent ceux de `server/src/voice/kokoro.ts` dans Ollobu.

| Identifiants | Langue et rendu | Conditions |
|---|---|---|
| `espeak-fr-f`, `espeak-fr-m` | Français de France, variantes F3 et M3 | CPU, eSpeak NG |
| `espeak-en-f`, `espeak-en-m` | Anglais américain, F3 et M3 | CPU, eSpeak NG |
| `espeak-zh-f`, `espeak-zh-m` | Mandarin, F3 et M3 | CPU, eSpeak NG |
| `flite-slt`, `flite-rms` | Anglais américain, timbre féminin et masculin | CPU, Linux avec FFmpeg et filtre Flite |
| `fr-nacre` | Français, variation plus grave de Siwis | Kokoro intégré, profil pondéré local, identifiant Ollobu `ff_nacre` |
| `ff_siwis` | Français, féminin | Kokoro, serveur local |
| `af_heart`, `af_alloy`, `af_aoede`, `af_bella`, `af_jessica`, `af_kore`, `af_nicole`, `af_nova`, `af_river`, `af_sarah`, `af_sky` | Anglais américain, féminin | Kokoro, serveur local |
| `am_michael`, `am_adam`, `am_echo`, `am_eric`, `am_fenrir`, `am_liam`, `am_onyx`, `am_puck`, `am_santa` | Anglais américain, masculin | Kokoro, serveur local |
| `bf_alice`, `bf_emma`, `bf_isabella`, `bf_lily` | Anglais britannique, féminin | Kokoro, serveur local |
| `bm_daniel`, `bm_fable`, `bm_george`, `bm_lewis` | Anglais britannique, masculin | Kokoro, serveur local |
| `zf_xiaobei`, `zf_xiaoni`, `zf_xiaoxiao`, `zf_xiaoyi` | Mandarin, féminin | Kokoro, serveur local |
| `zm_yunxi`, `zm_yunjian`, `zm_yunxia`, `zm_yunyang` | Mandarin, masculin | Kokoro, serveur local |
| `mix-amber` | Anglais américain, mélange féminin Heart et Bella, poids 2 et 1 | Serveur acceptant la syntaxe pondérée, `VOICE_KOKORO_MIX=1` |

Les variantes F3 et M3 modifient un synthétiseur à formants. Ce sont deux timbres synthétiques. Aucun échantillon de voix privée, entraînement ou clonage n’est nécessaire. Le service refuse les identifiants inconnus. Pour ajouter une personne réelle, exiger son autorisation explicite, l’usage prévu, l’étendue territoriale et temporelle, une preuve de droits sur les enregistrements et une procédure de retrait. L’import de clones reste désactivé.

## V3 · 37 voix du pack et deux mélanges

L’inventaire retenu couvre 37 des 54 entrées de `voices-v1.0.bin`. Pour les 28 voix anglaises, le phonétiseur choisit la variante américaine ou britannique. Les deux mélanges Nacre et Amber restent séparés des voix natives. Le studio expose les champs `kind` (`native` ou `mix`), `locale`, `modelVoice` et `sources`. Le serveur local énumère à `GET /v1/audio/voices` les entrées reconnues présentes dans l’archive. Il n’annonce un mélange que si ses deux sources sont présentes. Le nom de modèle d’Amber est `af_amber`. L’adaptateur conserve l’expression pondérée `af_heart(2)+af_bella(1)` pour la compatibilité des requêtes.

L’administrateur du studio peut limiter les choix aux profils pris en charge par son serveur en renseignant par exemple `VOICE_KOKORO_IDS=ff_siwis,af_heart,bf_emma,zm_yunxi`. Une valeur vide admet tous les identifiants connus sous réserve des options de langue et de mélange. Les deux mélanges nécessitent respectivement `VOICE_FR_NACRE=1` et `VOICE_KOKORO_MIX=1`. Ces filtres s’appliquent au studio. Le processus d’inférence reste réservé au réseau privé de l’application.

### Reproduire les extraits

Avec les modèles locaux vérifiés, lancer `MODELS_PORT=8786 MODEL_THREADS=3 python -m engine.inference`. Dans un deuxième terminal, choisir des dossiers neufs et exécuter depuis la racine du dépôt sous Linux.

```bash
export VOICE_KOKORO_URL=http://127.0.0.1:8786 VOICE_KOKORO_LANGS=fr,en,zh
export VOICE_KOKORO_IDS='' VOICE_FR_NACRE=1 VOICE_KOKORO_MIX=1 VOICE_BREATH=0
python -m scripts.voice_catalogue /tmp/voix-v3-audio
python -m scripts.voice_catalogue /tmp/voix-v3-audio --check
python -m scripts.compare_delivery /tmp/voix-v3-prosody
```

La commande de contrôle vérifie la taille et l’empreinte du pack, les 37 vecteurs numériques de forme 510 × 1 × 256 et leurs empreintes distinctes. Elle relit les WAV en PCM mono 16 bits à 24 kHz, contrôle les noms, les textes, les niveaux et les SHA-256 de `manifest.json`. Le champ `firstSignalMs` repère le premier échantillon dépassant environ −50 dBFS dans le fichier. Le champ `firstWavMs` chronomètre la livraison du premier bloc à l’adaptateur. La lecture physique doit être chronométrée séparément.

Un passage par profil sur CPU, Kokoro INT8 à trois fils, donne 39 fichiers distincts pour 77,60 s. Une question par langue a été lue en style neutre à vitesse effective 0,98. Les extraits durent de 1,53 à 2,50 s. Les crêtes vont de −8,88 à −0,42 dBFS, les niveaux efficaces de −25,90 à −15,42 dBFS. Aucun échantillon n’atteint la pleine échelle. Le premier bloc est arrivé en 886,7 ms en médiane, entre 647,4 et 2 763,3 ms en incluant le démarrage à froid. Le RTF médian vaut 0,4609. Un seul passage par profil ne permet pas de classer les voix par performance.

À l’écoute logicielle des 39 enregistrements, Siwis et Nacre restent proches avec une note plus grave pour Nacre. Nicole a un souffle marqué et Santa une diction théâtrale. Une légère sifflante parasite suit parfois « going » chez Jessica, Liam et Alice. Des empreintes différentes attestent de fichiers différents. Il reste à comparer la préférence et la compréhension par des auditeurs natifs sur plusieurs phrases et appareils.

### Cadence selon la réponse

Le studio examine les mots et la ponctuation du segment à synthétiser en français, anglais ou mandarin. Il ne déduit aucune émotion de la voix de l’utilisateur. Les quatre styles restent disponibles et les paramètres de base V2 ci-dessous s’appliquent désormais aux voix neuronales des trois langues. Les règles contextuelles suivantes s’appliquent après le débit de style, avec un écart divisé par deux en style calme ou vif. Le résultat reste borné entre 0,7 et 1,4.

| Indice dans le segment | Débit relatif | Autre réglage |
|---|---:|---|
| Réassurance telle que « prends ton temps » | × 0,94 | Aigus et gain réduits, pause augmentée de 45 ms |
| Félicitation explicite suivie d’une exclamation | × 1,045 | Attaques un peu plus présentes |
| Question | × 0,98 | Pause interrogative |
| Proposition qui se poursuit | × 1,015 | Pause courte |
| Autres cas | × 1 | Réglage de base |

L’option expérimentale `VOICE_BREATH=1` ajoute un léger souffle synthétique filtré de 135 ms à la fin de certaines phrases déclaratives de quatre secondes ou plus, en style chaleureux ou calme, quand le silence existant reste inférieur à 145 ms. Ce bruit généré est désactivé par défaut. Il ne mobilise aucun enregistrement humain et ne fournit aucun repère de phonème.

Le comparatif réapplique les règles V2 et V3 à Siwis avec les mêmes poids et le même texte. Le souffle optionnel se distingue à peine à l’écoute. L’encouragement change peu. Le ralentissement s’entend davantage sur la seconde moitié de la réponse rassurante, dont la liaison entre « ensemble » et « quand » reste peu nette. Les durées incluent les pauses. Ce test n’établit aucun score de naturel.

| Fichier | Vitesse | Durée | Fin sous −50 dBFS |
|---|---:|---:|---:|
| `celebrate-v2.wav` | 1 | 1 813 ms | 113 ms |
| `celebrate-v3.wav` | 1,045 | 1 794 ms | 105 ms |
| `reassure-v2.wav` | 0,95 | 4 521 ms | 145 ms |
| `reassure-v3.wav` | 0,893 | 4 799 ms | 190 ms |
| `reassure-v3-air.wav` | 0,893 | 4 911 ms | 86 ms |

## Nacre et les essais français

Nacre associe les vecteurs de style Siwis à 72 % et Michael à 28 % puis utilise la phonétisation française. Ces valeurs pondèrent deux profils du même ensemble Kokoro. Elles ne représentent ni une proportion du son ni une probabilité. Aucun enregistrement personnel n’est utilisé. Les variantes plus graves rendent certains mots moins nets. Dans les [21 essais](v2/timbres.txt), la référence Siwis donne une erreur sur 26 mots et le réglage choisi en donne deux, sur « boîtes » et « quelle ». Le choix vise une couleur différenciée, sans gain de fidélité revendiqué. La reconnaissance automatique de la synthèse ne mesure pas à elle seule le naturel. Le débit, les pauses et le filtrage de Nacre suivent les mêmes règles que Siwis dans le studio.

Pour reproduire la comparaison facultative, installer SciPy 1.17.0 dans un environnement de test avec les modèles, puis exécuter `python -m scripts.compare_fr --out essai-timbres`. Cette dépendance sert uniquement au rééchantillonnage du banc. Les synthèses du produit n’en dépendent pas. La variante est un réglage local des poids existants, sans nouveau modèle entraîné. Les conditions de redistribution des dépendances restent à examiner avant diffusion commerciale.

## Choix et limites

- eSpeak NG utilise en priorité le processus isolé `engine/_espeak_worker.py` via `espeakng-loader`. Le moteur produit le PCM et les débuts de phonèmes IPA pendant la même synthèse. La commande système `espeak-ng` sert de solution de compatibilité en l’absence du module Python. Elle produit de l’audio seul. Les essais ci-dessous utilisent le module Python.
- Flite requiert `memfd_create` et `/proc/self/fd` pour remettre le texte à FFmpeg en mémoire anonyme. Le moteur génère la phrase avant son découpage en trames. Le texte privé ne figure ni dans les arguments du processus ni dans un fichier persistant.
- Pour le mandarin neuronal local, `misaki[zh]==0.9.4` segmente le texte et encode les tons avec l’alphabet de Kokoro 1.0. Jieba prépare son dictionnaire dans un répertoire temporaire privé puis le garde en mémoire. La chaîne refuse les mots en alphabet latin dans une même phrase et les suites de plus de 510 symboles pour éviter une troncature silencieuse. Les symboles de prononciation fournis au modèle ne comportent aucun horodatage.
- Kokoro est facultatif. Définir `VOICE_KOKORO_URL` vers un serveur local administré, par exemple `http://kokoro:8880`. La requête est un `POST /v1/audio/speech` avec `model=kokoro`, `response_format=pcm` et `stream=true`. La réponse attendue est du PCM 24 kHz. Les redirections sont refusées. `VOICE_KOKORO_LANGS=fr,en` masque les voix chinoises sur un moteur dépourvu de phonétisation chinoise. `VOICE_LOCAL=0` ou `VOICE_KOKORO=0` désactive cet adaptateur. Le moteur distant détermine si la synthèse s’effectue par phrase ou progressivement. CPU possible, accélération GPU selon le serveur et son environnement.
- Les styles `neutral`, `warm`, `calm` et `lively` modulent le débit. eSpeak règle aussi la hauteur et l’espacement des mots. Flite ajuste le gain et limite les crêtes. Kokoro reçoit la vitesse. La vitesse finale est bornée entre 0,7 et 1,4. Ces réglages prosodiques ne garantissent pas la justesse émotionnelle. La diction du nom Ollobu et les signes de pause sont modifiables dans `_diction`.
- Chaque tentative fournit une suite de WAV autonomes mono PCM signé 16 bits, le premier d’environ 50 ms puis des segments de 200 ms et un reliquat. La limite est de 1 000 caractères et 8 Mio de PCM par phrase. Le premier bloc audio peut contenir du silence. Le moteur de session décide d’un éventuel repli avant le premier envoi audio et journalise son choix par événement. Aucune réémission automatique après le premier bloc.
- Les repères `phonemes` donnent des débuts relatifs au WAV en millisecondes. Une liste vide signifie qu’aucun début n’est disponible dans le bloc. La synchronisation doit suivre la position effectivement rendue par le lecteur. Un repère IPA n’indique ni la position exacte des lèvres ni la durée certaine d’un visème. Sans repères, utiliser l’énergie du PCM et les animations existantes du compagnon.

## V2 · Diction et styles du français

Le moteur conserve le texte du dialogue. Avant la synthèse française, il développe dans une copie les heures, les dates valides au format jour/mois/année sur quatre chiffres, les montants en euros jusqu’à quatre chiffres entiers avec décimales françaises et des abréviations courantes. Ainsi « RDV le 01/05/2027 à 14h05 » devient « rendez-vous le premier mai deux mille vingt-sept à quatorze heures cinq ». Les formats inconnus ou ambigus peuvent encore être lus chiffre par chiffre. Une expansion supérieure à 1 000 caractères est refusée pour éviter une troncature.

Sur Siwis, chaque style mémorisé par compte et compagnon combine le débit choisi et un réglage spectral léger. L’état du filtre est propre à la phrase et se conserve d’un bloc PCM au suivant. Le débit final reste compris entre 0,7 et 1,4. Les valeurs de pause visent le silence terminal de chaque demande de synthèse, sans allonger toutes les virgules d’une même phrase. Le traitement mesure le signal sous environ −50 dBFS en fin de trame et ajoute seulement le silence manquant. Les débuts de phrase ne sont pas retardés pour mesurer la fin.

| Profil Siwis | Facteur de débit | Timbre | Pause minimale après une proposition / affirmation / question |
|---|---:|---|---:|
| Neutre | × 1,00 | Signal original | 55 / 105 / 125 ms |
| Chaleureux | × 0,95 | Aigus légèrement atténués | 80 / 145 / 165 ms |
| Calme | × 0,86 | Aigus adoucis, gain réduit | 110 / 190 / 210 ms |
| Vif | × 1,09 | Attaques plus présentes | 40 / 75 / 85 ms |

### Comparer les enregistrements

Lancer le processus local `engine.inference` avec les poids installés, puis exécuter dans un second terminal en choisissant un dossier neuf.

```bash
VOICE_KOKORO_URL=http://127.0.0.1:8766 python -m scripts.listen_fr /tmp/voix-fr-comparaison
```

Le script génère huit WAV synthétiques à 24 kHz avec le même modèle et un fichier `manifest.json`. Le manifeste donne le texte d’origine, le texte soumis au moteur, la durée, la fin de faible amplitude, le niveau de crête et l’empreinte SHA-256 de chaque fichier. Les noms `raw` désignent une lecture directe par le même modèle sans la préparation V2. Les fichiers `neutral` appliquent les règles françaises et la pause neutre. Les mesures ci-dessous sont celles de la V2 sur CPU avec deux fils de calcul pour le modèle. Une nouvelle exécution intègre les réglages contextuels de la V3.

| Paire | Lecture directe entendue | Lecture V2 entendue |
|---|---|---|
| `1-raw.wav` et `1-neutral.wav` | « quatorze hache zéro cinq » | « quatorze heures cinq » |
| `2-raw.wav` et `2-neutral.wav` | « douze cinquante euros » | « douze euros cinquante » |

Sur « D’accord, on prend le temps. Tu veux commencer par quoi ? », la durée mesurée est de 2,94 s en neutre, 3,02 s en chaleureux, 3,30 s en calme et 2,71 s en vif. Les silences terminaux respectifs sont de 125, 165, 210 et 103 ms. Le profil vif conserve ici les 103 ms déjà présents. Aucune valeur extrême du PCM 16 bits n’a été observée sur ces huit fichiers. Un léger souffle initial reste audible en chaleureux et en calme sur « D’accord ». Ces écoutes démontrent des différences de diction, de timbre et de rythme sur les phrases d’essai. Une évaluation à l’aveugle de la préférence des auditeurs reste à réaliser.

## Essai reproductible

Depuis la racine, dans l’environnement Python du projet, choisir un dossier de sortie neuf. Les phrases fixes ne contiennent aucune donnée utilisateur.

```bash
python -m unittest -v tests.test_tts
python -m scripts.benchmark_tts --runs 5 --out /tmp/voix-essai
```

La commande sans sélection n’interroge aucun serveur. Pour comparer le moteur neuronal local actif à la référence CPU, conserver le même style et les mêmes phrases.

```bash
VOICE_KOKORO_URL=http://127.0.0.1:8766 VOICE_KOKORO_LANGS=fr,en VOICE_KOKORO_MIX=1 \
  python -m scripts.benchmark_tts --voices espeak-fr-f ff_siwis espeak-en-f af_heart am_michael mix-amber --runs 5 --out /tmp/voix-comparaison
```

Chaque dossier reçoit une préécoute WAV par voix et un fichier `metrics.json` avec les essais individuels. Le premier bloc est chronométré à partir de la demande de synthèse, catalogue préchargé, sans cache de session. Le RTF est la durée de calcul divisée par celle du son produit. Une valeur inférieure à 1 indique une production plus rapide que la lecture. Le banc ne mesure ni la fin de parole, ni la sortie physique, ni les délais STT et LLM.

### Mesures de référence avant V2 du 27 décembre 2026

Essai local sur CPU AMD EPYC 9V74, processus d’inférence à trois fils de calcul pour Kokoro ONNX quantifié INT8, même machine, trafic HTTP sur l’interface de bouclage. Cinq synthèses successives par voix, style neutre, même phrase par langue. eSpeak est ici la référence de rapidité. L’ordre du tableau suit l’ordre d’exécution. Le premier appel Siwis inclut le chargement du modèle commun aux quatre voix neuronales. La charge de la machine partagée n’était pas contrôlée.

| Voix | Premier WAV médian | Intervalle observé | RTF médian | Durée du premier son |
|---|---:|---:|---:|---:|
| eSpeak français F3 | 31,6 ms | 26,1–35,7 ms | 0,0154 | 2,685 s |
| Siwis | 1 249,6 ms | 1 177,6–2 680,5 ms | 0,4802 | 2,603 s |
| eSpeak anglais F3 | 33,3 ms | 29,3–50,5 ms | 0,0129 | 3,214 s |
| Heart | 1 339,8 ms | 1 102,4–1 714,2 ms | 0,5511 | 2,432 s |
| Michael | 1 374,0 ms | 1 163,8–1 757,8 ms | 0,4808 | 2,859 s |
| Amber | 1 482,6 ms | 1 074,3–1 838,4 ms | 0,6151 | 2,411 s |

Aucun des 30 fichiers PCM n’a atteint une valeur extrême de l’entier signé 16 bits. Le serveur neuronal testé calcule la phrase avant la première réponse HTTP. Pour réduire le délai ressenti, mesurer des premiers groupes de mots plus courts, puis vérifier à l’écoute les raccords et la cohérence de l’intonation.

### Écoute logicielle

Les deux timbres français eSpeak ont restitué la question de test de façon intelligible, avec des consonnes marquées et une intonation mécanique. Les pauses sont plus sensibles en mode calme. L’échantillon mandarin F3 présente une séparation nette des syllabes et un timbre métallique. Une évaluation avec des locuteurs natifs reste nécessaire. Les deux Flite anglais sont compréhensibles, le timbre RMS est plus grave et la prosodie reste relativement uniforme. Cette écoute porte sur les fichiers synthétiques produits, sans validation du microphone, du haut-parleur, du Bluetooth ou de l’écho d’une pièce.

Sur les quatre sorties neuronales, Siwis prononce clairement la phrase française, avec une fin de question peu marquée. Heart et Michael ménagent une pause audible après la salutation. Michael a un registre plus grave et respire davantage entre les deux propositions. Le mélange Amber conserve un timbre très proche de Heart sur cette phrase. Ces observations portent sur de courts extraits et n’équivalent pas à une note d’écoute en aveugle.

Un essai séparé du moteur mandarin a produit six WAV avec les mêmes poids Kokoro INT8 et la phonétisation de `engine/mandarin.py`. Les voix Xiaobei et Yunxi ont chacune restitué « 你好，今天你想做什么？ », « 我想明天上午十点开会。 » et « 谢谢你，祝你今天愉快！ ». Les six fichiers sont intelligibles à l’écoute logicielle. Yunxi est plus grave et plus rapide sur les trois phrases, avec une pause courte après la salutation. Cet essai direct de synthèse hors ligne n’inclut pas le réseau, le navigateur ou la reconnaissance.

## Licences et provenance

Les licences indiquées dans le catalogue identifient le moteur ou les poids. Avant de redistribuer une image ou un binaire, inventorier les versions, les notices, le code source requis et les autorisations applicables à l’usage visé. Aucun poids de modèle n’est inclus dans le dépôt.

| Composant | Origine et conditions publiées |
|---|---|
| eSpeak NG et voix à formants | [Projet et licence GPL-3.0 ou ultérieure](https://github.com/espeak-ng/espeak-ng#license-information), [interface de synthèse](https://github.com/espeak-ng/espeak-ng/blob/master/src/include/espeak-ng/speak_lib.h). Le [chargeur Python](https://github.com/thewh1teagle/espeakng-loader) est sous MIT, la bibliothèque chargée conserve sa propre licence. |
| Flite CMU SLT et RMS | [Conditions de Carnegie Mellon et exceptions par fichier](https://github.com/festvox/flite/blob/master/COPYING). Garder les mentions d’auteur et les conditions, identifier toute modification et éviter de suggérer une recommandation des auteurs. Vérification complémentaire dans `/usr/share/doc/libflite1/copyright` sur Linux. |
| FFmpeg | [Licence dépendant de la compilation](https://ffmpeg.org/legal.html). Le binaire testé 7.1.6 annonce GPL-2.0 ou ultérieure avec `ffmpeg -L`. |
| Kokoro-82M et packs de voix | [Fiche des voix et des langues](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md), Apache-2.0. [Kokoro-ONNX](https://github.com/thewh1teagle/kokoro-onnx#license) sous MIT, avec dépendances eSpeak et phonemizer sous GPL. [Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI) sous Apache-2.0. |
| Phonétisation du mandarin | [Misaki 0.9.4](https://pypi.org/project/misaki/0.9.4/) sous Apache-2.0. Les métadonnées des versions testées indiquent MIT pour Jieba, Pypinyin, Pypinyin-dict, cn2an, proces, addict et ordered-set. Le moteur regex testé déclare Apache-2.0 et CNRI-Python. |
| Données de la voix française Siwis | J. Yamagishi, P.-E. Honnet, P. Garner et A. Lazaridis, [The SIWIS French Speech Synthesis Database, 2016](https://doi.org/10.7488/ds/1705), University of Edinburgh, 2017, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Le catalogue utilise la voix dérivée publiée par Kokoro. Aucun enregistrement source n’est fourni. |
