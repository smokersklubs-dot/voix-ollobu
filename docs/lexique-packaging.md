# V5 · Lexique packaging

Le [lexique fermé](../engine/glossary.py) aide Whisper à départager des homophones et prépare quelques abréviations pour la voix. Ce sont des indices d’inférence. Les poids restent inchangés. Le lexique ne contient aucun enregistrement, nom de client, prix, correction privée ni texte libre.

| Français | Anglais | Mandarin |
|---|---|---|
| dorure | foil stamping | 烫金 |
| pelliculage | film lamination | 覆膜 |
| grammage | paper weight | 克重 |
| contrecollage | board mounting | 裱纸 |

Ces rapprochements servent de vocabulaire d’essai. La traduction technique exacte dépend du procédé demandé.

## Activation et retrait

La session authentifiée décide au début du tour si une règle `packaging` validée et appliquée existe pour ce compte, ce compagnon, ce mode et cette langue explicite. La détection automatique ne reçoit pas d’indice. Après retrait, le tour suivant utilise les paramètres habituels. Les substitutions de noms tels que « Dupont » relèvent d’une règle distincte.

- Reconnaissance locale. Sur la route privée `POST /inference`, seul l’identifiant `X-Ollobu-Glossary: packaging` est transmis. Le processus de modèles reconstruit localement la liste dans la langue du tour. La file Whisper est séquentielle. Chaque demande fournit son propre indice, éventuellement vide, avec le contexte antérieur désactivé. L’indice est effacé dans un bloc `finally`, y compris si le décodage échoue.
- Confirmation. Seule une réponse du fournisseur qui renvoie la valeur attendue dans `glossary` confirme l’utilisation de l’indice. Un ancien serveur ignorant cet en-tête reste utilisable. Sa transcription ne vaut pas preuve d’application de l’indice.
- Diction. Le studio développe les notations dans la copie destinée au synthétiseur. « BAT » devient « bon à tirer », « CMJN » est épelé en français, « CMYK » est épelé en anglais et développé en noms de couleurs en mandarin. Aucun montant ni chiffre n’est corrigé par ce lexique. La prononciation reste celle du modèle de voix après préparation du texte. Les sous-titres conservent le texte initial.
- Intégration. La route privée `POST /v1/audio/speech` accepte aussi cet en-tête pour les applications qui effectuent elles-mêmes le contrôle d’accès avant synthèse. Ne pas exposer le service de modèles au navigateur. Les deux routes refusent un identifiant inconnu ou répété. Le port privé ne constitue pas un contrôle d’autorisation par compte.

## Essai synthétique

Protocole reproductible après [installation du studio et de Pico](../README.md), sans appel distant. Les tests unitaires fonctionnent sans modèles. Le second script demande les poids locaux, FFmpeg et les dépendances d’inférence. Il lance le service sur une adresse de bouclage temporaire, utilise des WAV uniquement en mémoire et imprime un rapport JSON.

```sh
python -W error -m unittest -v tests.test_glossary
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  WHISPER_THREADS=2 MODEL_THREADS=2 python -m tests.glossary_audio
```

[Rapport brut des neuf phrases synthétiques](v5/glossary.json). Deux phrases métier et une question hors sujet par langue. Chaque forme d’onde est transcrite successivement sans lexique, avec lexique, puis après retrait. Le banc vérifie que le service a confirmé l’indice uniquement au deuxième passage. Le score indique la présence des termes entiers attendus en français et anglais ou des caractères attendus en chinois. Une phrase contenant les quatre termes n’est pas nécessairement correcte. Ce petit banc a servi au réglage, il ne mesure pas la qualité générale sur des voix humaines.

| Langue et voix | Termes sans indice | Avec indice | Texte initial retrouvé après retrait |
|---|---:|---:|---:|
| Français · Amélie | 4/4 | 4/4 | 3/3 |
| Anglais · Heart | 4/4 | 4/4 | 3/3 |
| Mandarin · Xiaobei | 0/4 | 4/4 | 3/3 |

Sur les deux phrases chinoises, « 烫筋 » et « 覆模 » deviennent « 烫金 » et « 覆膜 », puis « 客众 » et « 表指 » deviennent « 克重 » et « 裱纸 ». Sur la question témoin chinoise, la confusion sur le nom de la France persiste. En français, « Vélifiez » subsiste et l’indice change même « Quelle » en « Quel » sur la question témoin. Il faut donc observer les erreurs hors vocabulaire et pouvoir retirer l’essai séparément pour chaque langue.

Un premier réglage anglais a collé deux mots puis un autre a fait disparaître une phrase avec une fenêtre courte. Le pilote conserve 512 trames de contexte au lieu de 256 pour les entrées anglaises de 1,6 à 4 secondes avec lexique dans cette configuration. Il rétablit les deux phrases mais augmente le temps de calcul. Sur la deuxième phrase anglaise, le décodage seul prend environ 252 ms, 597 ms puis 237 ms. La comparaison anglaise combine donc changement de fenêtre et ajout du vocabulaire. Les temps proviennent d’un CPU partagé, avec chargement possible au premier passage.

Trois extraits de diction ont été écoutés par logiciel sur ces mêmes textes. Les empreintes PCM de Heart et Xiaobei correspondent au relevé. Pour Amélie, l’écoute a porté sur une autre synthèse du même texte de durée identique. « Bon à tirer » et les lettres de CMJN et CMYK sont audibles. En mandarin les quatre couleurs sont énoncées. Les mesures déclarent les synthèses en PCM mono 24 kHz. Une nouvelle synthèse, notamment avec Pico, peut produire une empreinte et une transcription différentes. Les trois passages d’une même série utilisent exactement les mêmes échantillons. Aucun test sur téléphone, haut-parleur physique ou appel d’un client.
