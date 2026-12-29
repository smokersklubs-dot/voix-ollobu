# V21 · Intonation française

L’essai concerne Amélie (`ff_amelie`) et Théo (`fm_theo`), deux voix du
modèle KittenTTS Pico déjà intégré. Il utilise la phrase à dire et le son
synthétisé. Il n’analyse pas l’émotion de la personne qui appelle.

## Activer et comparer

Avec le modèle Pico installé, régler les variables suivantes dans les
services `studio` et `models`, puis les redémarrer. Laisser le souffle
facultatif désactivé pour la comparaison.

```dotenv
VOICE_KITTEN_FR=pico
VOICE_V21_EMOTION=1
VOICE_BREATH=0
```

Le réglage par défaut est `VOICE_V21_EMOTION=0`. Pour comparer, utiliser le
même texte, la même voix, le même style et une vitesse de 1, puis alterner
entre 0 et 1. Le style `neutral` garde le rendu de référence dans les deux cas.
Dans le studio ou avec `engine.tts.synthesize(text, voice, speed=1.0, style=style)`,
essayer ces situations.

| Texte | Style | Point à écouter |
|---|---|---|
| Bonne nouvelle, tu as réussi ! | `lively` | Élan sur les sons voisés |
| Je comprends, prends ton temps. | `warm` | Détente de la voix |
| On essaie ensemble ? | `warm` | Montée finale intelligible |
| Le paiement de 35 € a échoué ! | `lively` | Rendu identique au style neutre en V21 |

Pour la qualification humaine, masquer la version, inverser l’ordre des
extraits et noter le naturel, la justesse du ton et la compréhension des
nombres. Contrôler aussi les sifflantes et les ruptures entre phrases.

## Fonctionnement et limites

- Le studio choisit un style prudent avant de développer les nombres. Le
  traitement audio vérifie aussi le texte prononcé. Chiffres, devises et
  certains termes d’erreur ramènent la phrase au style neutre. Ce filtrage
  lexical peut manquer une formulation ou neutraliser un nombre anodin.
- Sur le flux PCM aligné à 24 kHz, le moteur repère au plus deux maxima
  d’énergie dans les parties périodiques de la phrase. Il module brièvement
  hauteur et niveau, avec une réduction si le modèle accentue déjà le son.
  La variation **ajoutée** au contour reste dans ±85 cents et ±0,85 dB.
  La fin des questions conserve son traitement dédié.
- Le traitement garde le nombre d’échantillons du signal fourni par le
  modèle, sans générer de bruit ni réécrire les phonèmes. Les repères
  restent des **prédictions**. Si le style change le débit avant la
  synthèse, la durée de la nouvelle prise peut changer.
- L’effet nécessite le chemin de synthèse en flux avec alignement Kitten.
  Un appel direct au point de terminaison WAV ne l’applique pas. Les autres
  voix et le protocole de calcul déporté sur PC restent inchangés.

## Vérifier sans poids de modèle

```sh
python -W error -m unittest -v tests.test_v21_emotion tests.test_intonation
```

Les tests utilisent des signaux contrôlés et un serveur HTTP local avec
synthèse simulée. Ils vérifient fréquence, niveau, silences, marqueurs et
repli neutre. La préférence à l’écoute et la latence de conversation
nécessitent des essais séparés.

## Mesures avec Kitten Pico

Le [rapport acoustique](emotions.json) contient les six paires et deux essais de repli sur un montant. Un premier essai effectué en régénérant le signal pour chaque prise a donné des durées différentes. Le [banc final](../../scripts/emotions_v21.py) conserve donc en mémoire le signal neuronal réel pour une phrase, une voix et un débit identiques, uniquement pendant l’expérience locale. Les styles `previous` et `expressive` appliquent les deux traitements à cette même prise. Le style `neutral` peut avoir un débit différent. L’Atelier fait écouter neutre puis expressif, une comparaison de styles complets.

Les six traitements ont modifié le signal sans changer le nombre d’échantillons de parole ou l’empreinte des repères temporels prédits, à débit égal. Les deux lectures du montant en style enthousiaste ont conservé le rendu neutre à l’identique. Les mesures de hauteur sont des estimations sur les trames périodiques. Elles ne démontrent ni le naturel ni la justesse perçue d’une émotion.

Pour relancer ce contrôle sur Linux avec les poids installés, le script démarre un service limité à la boucle locale et utilise la même synthèse HTTP en flux que le studio. Il ne contacte aucun serveur externe.

```bash
VOICE_KITTEN_FR=pico VOICE_LOW_LATENCY=1 VOICE_V17_PICO=1 \
  python -m scripts.emotions_v21
```

Le signal d’une nouvelle inférence peut varier. Le contrôle porte sur les paires d’un même essai. Les empreintes PCM publiées identifient les rendus mesurés pendant ce passage.

## Adapter le ton pendant un appel

En français, avec Amélie ou Théo et `VOICE_V21_EMOTION=1`, le studio prend
en compte la transcription finale du tour en cours et chaque proposition
à prononcer. Il conserve le style neutre si tu l’as choisi. En style expressif,
« je suis très inquiète » ou « parle plus doucement » déclenche un ton calme.
« Je n’y arrive pas » adoucit une voix enjouée. Une demande sur un paiement,
une urgence ou un deuil fait repasser la voix au neutre. Un « Bravo ! » ne
réaccélère plus le débit en mode calme.

Le réglage s’arrête à la fin du tour. Il ne modifie ni la consigne du modèle,
ni le profil de l’appelant, ni ses préférences. L’événement `reply.style`
indique le style retenu pour la voix demandée. Le cache audio distingue les
rendus par style. Si une autre voix hors de ce duo doit prendre le relais,
elle reprend le réglage de départ. Le mécanisme repose sur des formulations
explicites. Une citation peut déclencher une adaptation et une expression
inhabituelle peut lui échapper. Aucune analyse émotionnelle du micro.

### Mesures sur une même réponse

Le [banc de contexte](emotions-contexte.json) demande initialement le style
enjoué et fait prononcer « On reprend ensemble, étape par étape. » à chaque
voix. Les valeurs sont des **durées de lecture** de la phrase entière.

| Question fournie | Style retenu | Amélie | Théo |
|---|---|---:|---:|
| On continue ? | Enjoué | 2,12 s | 2,20 s |
| Je suis très inquiète, on continue ? | Calme | 2,62 s | 2,82 s |
| Je n’y arrive pas, on continue ? | Chaleureux | 2,35 s | 2,55 s |
| Mon paiement a échoué, on continue ? | Neutre | 2,20 s | 2,33 s |

Les huit synthèses ont des repères phonétiques prédits et aucun écrêtage
détecté. Sur chaque voix, le cas du paiement restitue exactement le signal
neutre de référence à prise neuronale identique. Les textes d’entrée sont
fournis au sélecteur de style. Ce banc mesure la synthèse Kitten Pico en flux
HTTP local à 24 kHz. Il ne chronomètre pas la reconnaissance ou le dialogue
et ne donne pas d’avis humain sur le naturel. Un test WebSocket distinct
utilise des moteurs simulés pour vérifier les changements de ton entre
trois tours et le repli en cas d’indisponibilité.

```bash
VOICE_KITTEN_FR=pico VOICE_LOW_LATENCY=1 VOICE_V17_PICO=1 \
  python -m scripts.emotion_context_v21
python -W error -m unittest -v tests.test_v21_emotion_context
```

### Écoute privée dans l’Atelier

L’option `--emotions` ajoute aux six paires d’intonation huit paires qui
gardent la même réponse. Dans **Conversation et émotions**, sélectionner une
voix puis une situation. A fait entendre la prise neutre. B fait entendre
le style retenu à partir du texte affiché. Pour le paiement, A et B sont
identiques. Les votes sont propres à chaque paire et s’effacent au rechargement.
Aucune piste sonore privée n’est publiée avec les mesures.
