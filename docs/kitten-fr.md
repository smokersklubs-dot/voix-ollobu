# VOIX-15 · Voix françaises locales

Le pilote recommandé compare **Amélie** et **Théo** de KittenTTS 2 Pico. Leurs profils français utilisent deux vecteurs distincts du pack publié. Ils suivent la même chaîne que Siwis pour les règles de diction, le débit, les styles, le découpage du son et les interruptions. Aucun enregistrement personnel ni service distant ne participe à la synthèse.

## Installation facultative

Sur le poste Linux déjà initialisé suivant le [guide du dépôt](../README.md), utiliser le même environnement Python que pour les modèles locaux.

```bash
python -m scripts.kitten_fr --pack pico
python -m scripts.kitten_fr --pack pico --check
VOICE_KITTEN_FR=pico python -m scripts.studio
```

Dans le studio, sélectionner le français, puis Amélie ou Théo. Choisir le même texte et le même style pour comparer les timbres. Les identifiants sont utilisables dans la propriété `voice` du SDK. La sélection utilisateur reste prioritaire. La présence des poids seule ne change pas la voix par défaut.

Avec Compose, exécuter l’installation sur l’hôte dans le dossier du projet. Après initialisation des deux services de base, `VOICE_KITTEN_FR=pico docker compose up --build` active la même sélection des deux côtés. Le service interne vérifie les empreintes des fichiers avant chargement et préchauffe les packs demandés si `MODEL_WARMUP=1`. Une ressource manquante ou corrompue empêche alors le démarrage du service de modèles. Si le préchauffage est désactivé et qu’une synthèse échoue, la session signale tout repli avant le premier bloc audio. Elle ne rejoue jamais le début d’une phrase dont le son a déjà été envoyé.

Le réglage `VOICE_KITTEN_FR` vaut `0` par défaut. Les valeurs `pico`, `nano`, `mini` et `all` correspondent aux mêmes valeurs de `--pack`. La valeur `1` active uniquement Mini. Pour revenir à la référence, sélectionner Siwis puis redémarrer les deux services avec `VOICE_KITTEN_FR=0`. Aucun poids n’est supprimé. Pour l’API privée, les profils figurent dans `GET /v1/audio/voices` lorsque les fichiers requis sont présents avec la taille attendue. Le catalogue du service public reflète la configuration du fournisseur. Si `VOICE_KOKORO_IDS` limite les identifiants de la route locale, y inclure les identifiants Kitten souhaités. Garder `fr` dans `VOICE_KOKORO_LANGS`.

| Pack, taille installée approximative | Profils féminins | Profils masculins |
|---|---|---|
| Pico, 10,0 Mo | `ff_amelie`, `ff_lea` | `fm_theo`, `fm_baptiste` |
| Nano, 18,9 Mo, expérimental | `ff_juliette` | `fm_gabriel`, `fm_nicolas` |
| Mini, 86,9 Mo | `ff_camille`, `ff_chloe`, `ff_manon` | `fm_louis`, `fm_antoine`, `fm_julien`, `fm_mathis`, `fm_etienne` |

## Contrat et traitement

L’API privée existante `POST /v1/audio/speech` choisit le graphe selon l’identifiant autorisé. Le processus HTTP du studio n’importe aucun graphe. Le processus de modèles utilise son unique file de synthèse hors réseau. Les trois packs utilisent ONNX INT8, leurs profils français et leur vocabulaire dédié. Aucun code téléchargé depuis les dépôts de modèles n’est exécuté.

La phonétisation française locale utilise eSpeak NG en `fr-fr`, ponctuation et accents toniques conservés. Le graphe reçoit les identifiants phonétiques, le vecteur du locuteur correspondant à la longueur et le débit. Le signal est rendu à 24 kHz. Les positions des premiers et derniers échantillons dépassant approximativement −58 dBFS déterminent la zone conservée avec 50 ms de marge avant et 95 ms après. La sortie conserve les contrôles de niveau et les pauses du lecteur. Le premier WAV contient jusqu’à 50 ms. Les WAV suivants durent jusqu’à 200 ms. Le modèle calcule une proposition avant de la transmettre. Ces blocs n’indiquent donc pas que le modèle produit son premier échantillon en 50 ms.

Pour Nano, l’écoute initiale a révélé une vocalisation parasite avant la phrase. La correction cherche trois trames consécutives de 25 ms sous −50 dBFS RMS, dans une fenêtre bornée à proximité de la fin prévue du marqueur initial. La coupe supplémentaire exige aussi un signal antérieur significatif. En l’absence de ce creux, le moteur conserve l’attaque. Une estimation de durée du modèle seule ne suffit jamais à supprimer du son. Cette correction reste expérimentale. Contrôler les consonnes faibles et les entrées en parole rapide avant toute utilisation client.

Aucun visème exact n’est déduit des durées du modèle. En attendant une validation phonétique, utiliser le signal du lecteur et conserver les animations existantes. CPU qualifié sur ces extraits, GPU non testé. La politique de calcul de l’hôte continue de s’appliquer.

## Vérification reproductible

```bash
python -m unittest -v tests.test_kitten
python -m scripts.kitten_fr --pack all
VOICE_KITTEN_FR=all MODEL_THREADS=2 python -m scripts.qualify_kitten /tmp/ollobu-15-voix
```

Le dossier de sortie doit être neuf. Le script lance le service d’inférence temporaire sur l’interface de bouclage, transmet une phrase fixe au fournisseur réel par HTTP et écrit les WAV et leurs empreintes. Le [relevé de contrôle](v4/kitten.json) regroupe la première série pour Pico et Mini et la seconde pour Nano après correction. La première voix de chaque graphe inclut son chargement. Les premiers appels de chaque processus peuvent inclure les imports initiaux. Les temps proviennent d’un poste partagé avec deux fils de calcul ONNX. Aucun cache de session.

| Pack | Premier WAV à froid | Premier WAV pour les autres voix sur le modèle chargé | Nombre de voix |
|---|---:|---:|---:|
| Pico | 1 073 ms | 136 à 258 ms | 4 |
| Nano après correction | 2 171 ms | 410 à 731 ms | 3 |
| Mini | 3 103 ms | 1 322 à 1 874 ms | 8 |

Chaque voix a lu « La commande Dupont est prête. ». Les quinze WAV retenus ont des empreintes distinctes. Sur ce texte, la hauteur fondamentale médiane estimée par autocorrélation est de 199 Hz pour Amélie et 121 Hz pour Théo. Cette estimation donne un indice acoustique. Elle ne détermine ni l’identité ni la qualité du locuteur. Les niveaux ne sont pas égalisés entre profils.

À l’écoute logicielle des extraits Pico, Amélie et Théo se distinguent nettement. Théo a un registre plus grave et une finale plus longue. Baptiste parle plus vite et plus fort. La nasalisation du nom Dupont est audible. Le prénom n’est pas épelé et « Dupont » reste homophone de « du pont ». Les huit rendus Mini sont intelligibles sur cette phrase. Dans les trois rendus Nano corrigés, la vocalisation initiale parasite ne s’entend plus et le premier « La » reste audible.

Un seul texte fixe par profil ne permet ni classement général ni validation commerciale. Il faut encore mesurer les liaisons, dates, noms propres, chiffres, bruit et réponses longues, comparer les styles à niveau égal et recueillir l’avis d’auditeurs francophones en aveugle. Ces résultats chronomètrent uniquement le trajet entre demande de synthèse et réception du premier WAV par le client local. Ils ne mesurent ni la fin de parole, ni la transcription, ni le dialogue, ni le premier mot utile au haut-parleur.

## Origine et licences

| Ressource | Révision et conditions annoncées |
|---|---|
| [KittenTTS 2 Pico](https://huggingface.co/KittenML/kitten-tts-2-pico/blob/a5632deac7d92f6178db814d933eba746a97f2dc/README.md) | `a5632dea` · Apache-2.0 pour modèles, packs vocaux et fichiers de phonétisation fournis |
| [KittenTTS 2 Nano](https://huggingface.co/KittenML/kitten-tts-2-nano/blob/0843ae614780b04e4260c91b601e374c4b81250d/README.md) | `0843ae61` · Apache-2.0 pour les mêmes catégories |
| [KittenTTS 2 Mini](https://huggingface.co/KittenML/kitten-tts-2-mini/blob/8e89ae2a718ee4bb893c67d67657e520e6112faf/README.md) | `8e89ae2a` · Apache-2.0 pour les mêmes catégories |
| [KittenML](https://github.com/KittenML/KittenTTS) | Format d’inférence public. Le paquet KittenML n’est pas nécessaire à l’exécution. |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/main/LICENSE) | MIT, notices des composants tiers à examiner selon la distribution |
| [eSpeak NG](https://github.com/espeak-ng/espeak-ng#license-information), [phonemizer-fork](https://pypi.org/project/phonemizer-fork/3.3.2/), [espeakng-loader](https://github.com/thewh1teagle/espeakng-loader) | eSpeak NG et phonemizer-fork sous GPL-3.0 ou ultérieure. Le chargeur est sous MIT. |

Les références complètes, tailles et empreintes SHA-256 sont épinglées dans [le module Kitten](../engine/kitten.py). Les poids restent hors Git. Les licences affichées dans les profils décrivent les ressources Kitten. Avant vente, vérifier les obligations des dépendances distribuées, les attributions, les conditions des fichiers fournis et les autorisations relatives à chaque identité vocale. Aucune exclusivité ni autorisation de cloner une personne ne découle de cet inventaire.
