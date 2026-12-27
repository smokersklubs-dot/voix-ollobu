# VOIX-13 à VOIX-15 · Qualification du 28 décembre 2026

**Décision de recette** — Le pilote peut être essayé en local. Il reste au-dessus de la cible de 800 ms. Les résultats portent sur le navigateur et des entrées vocales synthétiques. Ils ne permettent encore ni engagement de service ni comparaison à qualité égale avec un autre assistant.

## Parcours vérifié

La V4 réunit les fichiers de la [branche de travail V3](https://github.com/smokersklubs-dot/voix-ollobu/tree/2dd1e46ef2d30fab4dc933c9b50398a6fe6f2ec2) et ceux du [simulateur et des modules clients](https://github.com/smokersklubs-dot/voix-ollobu/tree/6c33317d7c502a5b4b96ee5558d1d1e3bd1fe8d9). La branche V4 reprend le travail de la PR 1. Éviter d’intégrer deux fois ces changements.

Après [installation](../README.md), `VOICE_KITTEN_FR=pico python appel_vocal.py --studio` démarre la même session que `scripts.studio`. Sur une copie de travail temporaire, le lanceur a vérifié cinq fichiers de modèles de base et trois fichiers Pico. Le navigateur a envoyé une question synthétique et reçu « La capitale de la France est Paris. » Le panneau a atteint la septième étape. Une erreur de transcription « Quel » au lieu de « Quelle » reste visible sur cette prise.

| Étape du tour | Preuve recherchée |
|---|---|
| 1 · Micro et parole | Autorisation, trames confirmées par le serveur, détection de début et de fin. Aucune écoute affichée sur la seule ouverture du WebSocket. |
| 2 · Transcription | Résultat provisoire si disponible, puis final Whisper. La dictée aboutit à un brouillon modifiable sans appel au modèle de dialogue. |
| 3 · Réponse | Premier jeton Qwen dans le studio. Dans Ollobu, conserver le modèle et les droits de l’application. |
| 4 · Découpage | Premier texte prononçable. Une partie de phrase peut suffire. |
| 5 · Synthèse | Premier bloc WAV reçu du fournisseur, puis fragments ordonnés. |
| 6 · Lecture et interruption | Rendu Web Audio et signal non nul distingués. Une pause locale reste réversible tant que le serveur ne confirme pas la coupure. |
| 7 · Tour suivant | File de lecture vidée, micro toujours confirmé ou nouvelle prise de parole. Un tour interrompu ne devient pas une réponse intégralement lue. |

Le [studio](../demo/call-trace.mjs) suit les événements du SDK. Une étape sans preuve reste vide. La simulation texte `python appel_vocal.py` garde le micro fermé. Un temps de calcul de cette simulation n’entre jamais dans les mesures ci-dessous.

## VOIX-13 · Où se perd le temps

Linux x86-64 sur CPU partagé, Chromium 158.0.8127.0, modèles préchauffés, trois fils par moteur, réponses en flux, résultats provisoires activés. Même question synthétique Siwis « Bonjour, sur quoi voulez-vous travailler aujourd’hui ? », même navigateur et style neutre. Whisper small Q5_1 pour cette finale française, base pour les aperçus, Qwen3 0.6B Q8. La référence répond avec Kokoro INT8 Siwis, le pilote avec KittenTTS 2 Pico Amélie. Le changement de voix fait partie de la comparaison. L’ordre des essais n’a pas été randomisé.

| Mesure en ms, médiane de trois essais FR | V3 | V4 |
|---|---:|---:|
| Dernière trame active → premier signal logiciel | 2 510 | 1 851 |
| Fin de tour détectée → transcription finale | 395 | 505 |
| Fin de tour détectée → premier jeton | 591 | 680 |
| Fin de tour détectée → premier texte à dire | 902 | 1 005 |
| Fin de tour détectée → premier bloc audio | 1 978 | 1 294 |
| Fin de tour reçue par le navigateur → premier signal | 1 989 | 1 311 |
| Premier texte à dire → premier bloc audio, différence calculée par tour | 1 076 | 287 |
| Reprise de parole → confirmation d’interruption en boucle locale | 61 | 61 |

Les trois temps complets V3 sont [2 510](v4/reference-v3.json), [2 571](v4/reference-v3-2.json) et [2 300 ms](v4/reference-v3-3.json). Les trois temps V4 sont [1 752](v4/serie-1.json), [1 851](v4/serie-2.json) et [1 861 ms](v4/serie-3.json). Réduction médiane de 659 ms, soit 26,3 %. Les étapes cumulées ont des origines différentes, elles ne s’additionnent pas. Les essais initiaux couvrent aussi l’anglais (2 141 puis 1 950 ms) et le mandarin (1 041 puis 971 ms, salutation). Un essai par langue ne permet pas de quantifier un gain stable.

Le studio prend la dernière trame d’entrée active de niveau RMS ≥ 0,015, puis le premier signal non nul de la sortie logicielle. Cette mesure inclut la pause de fin, à la différence de `firstTokenMs`. Un son initial ou un « Bonjour » ne prouve ni le premier mot utile ni le son au haut-parleur. Les résultats à chaud ne prédisent pas un premier appel à froid.

La réduction observée se situe surtout entre texte et son. La transcription et le premier jeton ont même ralenti en médiane. Le serveur écarte désormais les demandes provisoires quand le décodeur est occupé et indique les temps de file et de calcul si disponibles. Un essai exploratoire avec le petit décodeur pour la finale a déformé la question et produit une réponse erronée. La configuration de référence small reste en place pour cette durée de parole française. Prochaine mesure prioritaire, isoler la pause, la reconnaissance et le dialogue sur des demandes métiers avec réponse vérifiable, puis annoter le premier mot utile dans le signal enregistré en sortie physique.

## VOIX-14 · Couper la réponse

Dans les trois séries complètes V4, l’interruption a été confirmée en 71, 51 et 61 ms après le début du chevauchement. Aucun événement périmé signalé, deuxième réponse lue jusqu’au bout trois fois. L’essai [d’interruption enregistré](v4/interruption.json) complète cette vérification. La première question porte sur les grandes villes. La pause de Théo commence à 4,379 s, l’annulation est confirmée à 4,400 s. La correction demande la capitale. Le second signal commence à 8,029 s et la lecture est achevée à 9,949 s. Le « Quels » transcrit au lieu de « Quelles » signale une erreur réelle. Les traces [bonjour](v4/bonjour.json) et [contact](v4/contact.json) sont distinctes.

Un second [banc de retard](v4/duplex-delay.json) retarde de 320 ms la confirmation de coupure, avec WebSocket, VAD, AudioWorklet et synthèse Flite réels, transcription et dialogue de test. Chaque paire compare pause locale désactivée puis activée. L’origine est le premier événement micro de reprise observé par le SDK. La pause survient en 62, 41 et 40 ms, la confirmation en 386, 382 et 380 ms. Sur trois essais, le contrôle laisse passer trois textes tardifs injectés avant confirmation. Avec la pause, aucun des trois ne s’affiche. Aucune énergie mesurable entre 110 ms et la confirmation dans les trois essais avec protection. Ce test n’émule ni perte de paquets ni panne complète.

Trois trames actives de 20 ms déclenchent une pause locale, sans fermer le micro. Après une fausse alerte, quatre trames silencieuses permettent de reprendre la lecture, ou vingt-quatre si l’activité a duré au moins quatre trames. La mesure de 41 ms démarre après réception de la première trame. Une confirmation anormalement lente peut donc laisser reprendre une réponse. Une interruption confirmée purge le tour. Le [test d’écho](v4/echo.json) à 48 kHz montre un faux départ à 400 ms sans protection, aucun avec la protection sur le même retour synthétique. Le chevauchement reste détecté. Aucun essai acoustique en pièce, enceinte ou Bluetooth.

## VOIX-15 · Choix de timbre

[Catalogue et licences](kitten-fr.md) · [Mesures des 15 voix](v4/kitten.json). Amélie et Théo sont les deux profils d’essai conseillés. Le pack Pico en fournit quatre. Les trois packs ajoutent quinze profils français distincts sur « La commande Dupont est prête. ». La préécoute est possible micro fermé. Les mesures de premier WAV du catalogue utilisent deux fils ONNX et une seule phrase fixe. Elles ne chronomètrent pas un appel. Les niveaux diffèrent et Nano reste expérimental. La qualification commerciale et l’écoute en aveugle sur un panel restent à faire.

## Compatibilité et confidentialité

Les fonctions synchrones `transcrire_whisper`, `dictee.transcrire_audio` et `synthetiser_voix` réemploient le service de modèles lorsqu’on définit ces variables dans **un processus local distinct**, sur le même poste que le studio. Ne jamais publier le port 8766. L’exemple active les profils du pack Pico.

```sh
export VOICE_V4=1 VOICE_KITTEN_FR=pico
export VOICE_STT_URL=http://127.0.0.1:8766 VOICE_KOKORO_URL=http://127.0.0.1:8766
export VOICE_KOKORO_LANGS=fr,zh VOICE_V4_FR=fm_theo VOICE_V4_ZH=zf_xiaobei
```

Entrée WAV mono PCM16 à 16 kHz, jusqu’à 60 secondes. Les deux fonctions de transcription ont reconnu la question sur la capitale. Les deux profils historiques ont produit des WAV mono à 24 kHz en français et mandarin. En cas d’erreur, aucun basculement silencieux vers Voicebox. La dictée via ce pont ne crée pas de note. La route historique `/dictee` du prototype 8770 écrit un fichier et n’est pas utilisée par le studio.

Les registres JSON historiques et le module d’apprentissage restent hors de l’appel. Le fichier d’apprentissage peut contenir du texte corrigé et ses substitutions ne sont pas cloisonnées par compte dans un fichier partagé. Ne pas l’alimenter depuis des sessions clients. Le nombre de langues marquées prêtes dans le registre du prototype ne constitue pas un résultat de recette. Pour l’application, suivre le [contrat existant](integration.md) et les [essais clients](clients.md). Aucun accès à une commande réelle, achat, appel téléphonique, clonage ou envoi de message n’est démontré ici.

## Reproduire et vérifier

Les [instructions du dépôt](../README.md) préparent l’environnement. Le premier bloc recalcule les médianes sans modèle et contrôle les traces enregistrées. Le second exécute de nouveaux essais dans un dossier de travail distinct, services précédents arrêtés.

```sh
python -m scripts.v4_report
python test_moteur_vocal.py
python -W error -m unittest discover -v
node --test tests/sdk*.mjs
```

```sh
python -m scripts.acceptance --pico --out essai-synthetique/serie-1.json
python -m scripts.acceptance --pico --fr-only --out essai-synthetique/serie-2.json
python -m scripts.acceptance --pico --fr-only --out essai-synthetique/serie-3.json
python -m scripts.listen_call --pico --out essai-synthetique/appel
python -m tests.browser_call_trace
python -m tests.browser_echo
python -m tests.browser_duplex_delay
python -m tests.browser_studio_local
python -m tests.browser_companion
```

Résultats locaux sur ce poste, 115 tests Python et 86 tests Node réussis, assertions du simulateur et les cinq scénarios Chromium réussis. Les essais avec modèles utilisent des questions synthétiques. Les scénarios d’interface emploient aussi des doublures pour isoler leur comportement. Les neuf fichiers Kitten ont passé la vérification d’empreintes. Configuration Compose validée, sans construction ni lancement de conteneur. Aucun résultat de CI distante revendiqué.

Restent à vérifier sur matériel, le premier mot utile au haut-parleur, le bruit réel, les accents et chiffres, les interruptions prolongées, les changements de sortie, les appels iPhone et Android, le Bluetooth, le passage en arrière-plan et les reconnexions mobiles. Voir le [guide appareils](device-check.md). La téléphonie publique et les lots VOIX-16 à VOIX-22 restent hors de cette recette.
