# Guide complet : créer ton propre moteur vocal

Bernard veut une voix comme celle de Muse pour son outil. La vérité
d'abord : la voix exacte de Muse appartient à Muse, on ne peut pas la
copier. Mais on peut créer **ton propre moteur vocal**, de même qualité,
avec tes choix, ta voix, tes langues. C'est ce que ce guide explique,
et le module `moteur_vocal.py` en est déjà le chef d'orchestre testé.

Tes dépôts de départ :
- `voix-ollobu` : créé le 27 décembre 2026, presque vide, c'est la maison
  de ton moteur vocal
- `grok-sklubs` : ton grand projet, qui contient déjà une pile vocale
  locale Whisper + Piper, avec Kokoro, Pocket et OmniVoice évoqués

## Le schéma complet

```
Bernard parle
    |
[1] Micro et détection de parole  : quand commence-t-il, quand finit-il ?
    |
[2] Oreilles, Whisper             : la voix devient du texte
    |
[3] Cerveau, modèle IA            : comprendre, décider, répondre
    |
[4] Découpage en phrases          : parler dès la première phrase
    |
[5] Voix, Piper / Kokoro / neuronal : le texte devient de l'audio
    |
[6] Haut-parleur                  : Bernard entend la réponse
    |
[7] Interruption                  : Bernard parle, le bot s'arrête
```

La formule : **oreilles + cerveau + voix + faible latence = conversation**.

## Les 7 pièces, une par une

### 1. Micro et détection de parole
- Écouter en continu sans tout enregistrer : on garde quelques secondes
- Détecter quand Bernard commence et finit de parler, par l'énergie du son
- Mot de réveil possible, comme « Hé, bot », pour ne pas écouter tout le temps
- Annuler l'écho : le bot ne doit pas s'entendre lui-même

### 2. Les oreilles : Whisper
- Whisper transforme la voix en texte, en français et en chinois
- Local et gratuit avec whisper.cpp, comme dans `grok-sklubs`
- Plus le modèle est gros, mieux il comprend, mais plus il est lent
- Le texte partiel s'affiche pendant que Bernard parle

### 3. Le cerveau
- Le modèle IA reçoit le texte, la mémoire, le contexte de la commande
- Il répond en phrases courtes, faites pour être dites, pas lues
- Il peut appeler les outils : commandes packaging, partage, recherche

### 4. Le découpage en phrases
Le secret de la fluidité : on n'attend pas la réponse entière.
Dès la première phrase prête, la voix commence pendant que le cerveau
écrit la suite. `moteur_vocal.py` découpe déjà les réponses ainsi.

### 5. La voix : trois chemins
| Chemin | Qualité | Coût | Vie privée |
|---|---|---|---|
| Piper, local | bonne, voix française siwis | gratuit | tout reste chez toi |
| Kokoro, local | très naturelle | gratuit, plus lourd | tout reste chez toi |
| Service neuronal | excellente, expressive | payant à l'usage | le texte part chez le service |

Ton moteur peut mélanger : Kokoro en local au quotidien, service
neuronal pour les moments importants.

### 6. Ta propre voix
Trois niveaux, du plus simple au plus personnel :
1. Choisir une voix existante et régler vitesse, ton, pauses
2. Cloner ta propre voix avec ton accord, à partir d'enregistrements
   propres de toi lisant des textes variés
3. Entraîner un modèle de voix sur tes enregistrements : le plus long,
   le plus personnel, réservé à ta voix ou à une voix consentante

Ne clone jamais la voix d'une autre personne sans son accord clair.

### 7. Interruption et latence
- Si Bernard parle pendant la réponse, la voix s'arrête net
- Objectif : moins d'une seconde entre la fin de sa phrase et le début
  de la réponse
- Cache audio : les phrases fréquentes sont déjà prêtes
- Journal de latence : mesurer chaque étape pour l'améliorer

## Ce qui est déjà dans ton code

- `moteur_vocal.py` : découpage en phrases, profils de voix France et
  Chine, cache audio, détection de parole, interruption, état du moteur
- `voix.py` : voix locale, transcription .wav, service neuronal branché
- Commandes :
  - `état du moteur vocal`
  - `profils de voix`
  - `plan vocal : Bonjour Bernard. Ta commande Dupont avance bien.`

## Brancher les oreilles et la voix locales, comme grok-sklubs

Avec Docker, les deux services de ton dépôt :
- Whisper : `ghcr.io/ggml-org/whisper.cpp`, modèle ggml-small multilingue
- Piper : voix `fr_FR-siwis-medium`

Puis définir, hors du code :
```
VOICE_STT_URL=http://localhost:8080
VOICE_TTS_URL=http://localhost:5000
VOICE_LOCAL=1
```

Ou le service neuronal, clé hors du code et hors du chat :
```
VOIX_API_CLE=...
VOIX_NOM=...
```

## La feuille de route de ton moteur vocal

1. [x] Chef d'orchestre vocal : phrases, profils, cache, interruption
2. [ ] Whisper local branché, transcription en direct
3. [ ] Piper ou Kokoro local branché, voix française choisie
4. [ ] Boucle d'appel complète : écouter, répondre, interrompre
5. [ ] Mot de réveil et annulation d'écho
6. [ ] Voix chinoise pour ta collaboratrice, traduction parlée
7. [ ] Clonage de ta propre voix, avec tes enregistrements
8. [ ] Application téléphone : micro, haut-parleur, notifications

## Règles de sécurité vocale

- Ne fais jamais dire de secrets à la voix, surtout via un service externe
- Les enregistrements de Bernard lui appartiennent, effaçables sur demande
- Indiquer clairement quand le micro écoute
- Aucune clé dans le code, la mémoire ou les journaux
