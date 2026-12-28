# Voix Ollobu · V9 à V14

28 décembre 2026 · Branche de la [PR #4](https://github.com/smokersklubs-dot/voix-ollobu/pull/4). **Pilote privé sur CPU. Commercialisation générale à qualifier.** Aucun appel à un service payant. Aucun poids de modèle, audio client, enregistrement de micro ou identifiant d’accès n’est livré dans la branche.

| Lot | Intégration vérifiée | Reste à prouver |
| --- | --- | --- |
| V9 · langues | 32 langues de préécoute et de dictée. Les 32 entrées PCM synthétiques ont produit un brouillon sans envoi. | Parole humaine, accents, bruit, détection automatique, langues mélangées et précision par domaine. |
| V10 · voix | 147 vecteurs natifs distincts dans 14 langues, 4 mélanges et 10 préréglages supplémentaires. Lecteur privé hors ligne, sélection par langue et profils. | Droits à valider selon la distribution, diction, préférence humaine et régularité des niveaux sur les nouveaux profils. |
| [V11 · délai](../v11/qualification.md) | Chronométrage depuis le dernier signal vocal jusqu’au premier son rendu dans Chromium. Sur la commande connue en lecture courte, 590 et 510 ms. | Le seuil de 800 ms en conversation libre et la justesse des réponses restent ouverts. |
| [V12 · application](../v12/integration-mobile.md) | Le client TypeScript ServerCall d’Ollobu a reçu 16 fragments, dont 1 interrompu. Il a acquitté les 15 autres. | Port audio simulé. Applications mobiles compilées, audio natif, lèvres et coupure acoustique sur appareil. |
| [V13 · téléphones](../v13/mobile.md) | Deux profils Chromium, association HTTPS, comparaison et export de deux sorties déclarées, révocation. | iPhone et Samsung physiques, bruit, verrouillage, Bluetooth, réseau dégradé et appels prolongés. |
| [V14 · entreprises](../v14/commerce.md) | Tickets, expiration du forfait, plafonds, suivi par entreprise. Deux lectures séparées dans Chromium puis deux refus de dépassement. | Réplication, tests de charge, audit de sécurité, facturation et conditions de vente. |

## Périmètre des voix

Le même serveur et le même SDK gèrent les appels, la dictée et l’écoute. Le worker privé sert Whisper, Qwen et les voix locales. Le catalogue du studio décrit les moteurs **configurés**. Le catalogue privé contrôle la présence des modèles. Les fichiers supplémentaires sont vérifiés par taille et SHA-256 au démarrage du worker. La présence d’un modèle ne garantit ni le naturel de la voix ni l’exactitude d’une réponse.

- [Socle](base.json) · 49 profils natifs Kokoro et 15 Kitten français, plus Nacre et Amber. 66 fichiers WAV distincts lors de la nouvelle passe.
- [Extension Mini](kitten.json) · 83 profils dans 10 langues, dont 3 déjà proposées avec Kokoro. Le total natif atteint 147 profils dans 14 langues. [Inventaire des vecteurs](vecteurs.json) · 147 empreintes de matrices distinctes, 111 identifiants de source différents. Un nom peut désigner plusieurs versions linguistiques. Aucun test biométrique ni décompte de locuteurs humains.
- [Créations françaises](creations.json) · Sève associe Chloé et Manon à 64 et 36 %. Silex associe Louis et Julien à 69 et 31 %. Ces mélanges de styles utilisent exclusivement les vecteurs Mini du même modèle. Les quatre mélanges sont exclus des 147.
- [Supertonic 3](super.json) · 31 extraits en 31 langues en alternant les dix préréglages F1 à F5 et M1 à M5. Les 310 couples disponibles n’ont pas tous été essayés. Ce pack facultatif complète la couverture jusqu’à 32 langues avec le mandarin de Kokoro. Les dix préréglages sont exclus du total Apache.
- [eSpeak NG](espeak.json) · le diagnostic isolé a produit du PCM pour les 64 sélecteurs F3 et M3. Les deux variantes japonaises ont basculé onze fois vers l’anglais sur une phrase japonaise. Elles sont interdites dans le studio et en repli. Le banc les active uniquement dans son processus de diagnostic. Les variantes eSpeak et Flite ne figurent pas dans les 147.

Au total, 182 WAV neuronaux non silencieux, 182 empreintes différentes et aucun échantillon à pleine échelle sur ces extraits. Les temps WAV concernent la génération d’une phrase entière sur un processus local. Ils ne mesurent pas la conversation. La [préécoute SDK](studio.json) a confirmé le rendu dans Chromium en arabe, allemand et français avec quatre profils. Les marqueurs Kitten sont des prédictions de phonèmes. Supertonic ne fournit ici aucun phonème. La bouche peut suivre l’énergie du rendu. Le banc ne mesure pas la synchro acoustique d’un haut-parleur.

### Écoute et correction du début des mots

Sur la première écoute de Lena, une syllabe isolée précédait « Guten Tag ». Le graphe réservait 39 trames de 25 ms au marqueur de départ. Après vérification de la forme et de la somme des durées, le traitement recherche une zone silencieuse mesurée entre cette émission parasite et le premier phonème. Il conserve une marge, recale les positions prédites, et ne coupe pas sur la seule foi d’un délai. Aucun seuil ne dépend de la phrase de démonstration. La nouvelle prise dure 3,18 s au lieu de 3,90 s.

Les 83 extraits Mini ont été régénérés. À l’écoute sur cette phrase, le départ de Lena est propre. Les salutations de Jonas, Marco, Javier et Thiago restent audibles. Ces vérifications ponctuelles et les [contrôles du lecteur](lecteur.json) ne constituent pas une évaluation humaine indépendante. La comparaison français Sève et Silex porte sur le timbre et la diction. Elle ne mesure pas la capacité à rendre une émotion dans chaque langue.

## Dictée et compréhension

[Résultats des 32 dictées](dictees.json). Une seule phrase publique par langue, à propos d’une commande prête. Whisper small Q5_1 CPU, langue imposée, audio injecté en PCM 16 kHz, flux WebSocket du studio. Le texte n’est ni envoyé au modèle de dialogue ni exécuté. L’injection accélérée permet de vérifier le protocole et exclut une interprétation en délai utilisateur.

20 textes sur 32 correspondent exactement après passage en minuscules Unicode, normalisation NFC, retrait de la ponctuation et des espaces. Les chiffres, lettres et marques sont conservés. Les 12 écarts portent sur ar, bg, da, et, hi, hr, hu, lt, lv, ro, sk et sl. Par exemple l’arabe perd des diacritiques. Le danois change de sens. Le letton et le lituanien nécessitent une révision avec des locuteurs. Une erreur peut provenir de la génération comme de la reconnaissance. Ce résultat n’est pas une estimation du taux de réussite en clientèle.

La langue peut être imposée dans le SDK via `lang`, choisie dans le studio ou demandée en mode `auto`. La réponse d’un modèle local dans une langue supplémentaire reçoit une consigne courte dans la langue choisie. Sans modèle de dialogue ni hôte compatible, le studio limite ces langues à la dictée et à l’écoute. Les missions de démonstration, commandes locales et règles d’apprentissage spécialisées restent limitées au français, à l’anglais et au mandarin. Conserver la validation explicite de toute action sensible.

### Deux appels de bout en bout avec les modèles

Les [deux appels](appels.json) traversent le SDK Web Audio, le WebSocket, Whisper small Q5_1, Qwen3 0.6B Q8 et Kitten Mini en local. Chromium reçoit un micro synthétique temps réel. Chaque réponse exige une requête réussie vers chacun des trois modèles et une confirmation du rendu. Le worker est partagé, sans préchauffage au démarrage. La voix de la question est produite avant le début de la mesure. Ces données ne font pas partie du banc V11 français.

| Langue | Entrée puis sortie | Texte reconnu | Réponse finale | Délai logiciel |
| --- | --- | --- | --- | ---: |
| Allemand | Jonas puis Lena | Exact sur la question du légume pour la soupe | Propose plusieurs légumes. La syntaxe reste maladroite. | 9 841 ms |
| Espagnol | Lucía puis Javier | Exact sur la question du fruit pour le petit déjeuner | Recommande une banane. | 3 793 ms |

Sur le [premier essai](appels-initiaux.json), la réponse allemande répétait la question. Une [instruction supplémentaire dans les deux langues](appels-intermediaires.json) a amélioré cette réponse, mais a provoqué le mot inventé « manzanaza » en espagnol. La version retenue conserve l’instruction initiale en espagnol et demande en allemand une réponse concrète. Deux questions ne valident pas la qualité générale. Les 30 autres langues n’ont pas été rejouées sur ce protocole.

## Activation locale et licences

1. Reprendre [l’installation Linux](../../README.md#installation-locale-vérifiable-sans-docker) jusqu’au téléchargement des modèles. Utiliser Python 3.12, FFmpeg et les dépendances de `requirements-models.txt`. Ne pas exposer le worker.
2. Examiner les licences avant d’ajouter les packs. Les fiches [Kitten Mini](https://huggingface.co/KittenML/kitten-tts-2-mini), [Nano](https://huggingface.co/KittenML/kitten-tts-2-nano) et [Pico](https://huggingface.co/KittenML/kitten-tts-2-pico) indiquent Apache-2.0 pour modèles et banques. [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) déclare les poids sous Apache-2.0. Vérifier également la [provenance des archives](../consolidation/langues.md), les notices, les droits sur les voix et les bibliothèques effectivement livrées. Le frontal eSpeak NG et son intégration nécessitent une revue GPL, en particulier si l’on distribue une image ou un binaire.
3. Choisir les packs. L’installation est explicite et ne s’effectue jamais au moment d’une demande vocale.

```sh
python -m scripts.kitten_fr --pack all
python -m scripts.install_world --pack kitten
python -m scripts.install_world --pack kitten --check
export VOICE_WORLD=fr,en,zh,da,de,es,fi,hi,it,nl,pt,ru,sv,tr
export VOICE_KITTEN_FR=all VOICE_WORLD_KITTEN=1 VOICE_CREATIONS=1
python -m scripts.audit_vectors
```

[Supertonic 3](https://huggingface.co/Supertone/supertonic-3) est facultatif. Sa [licence OpenRAIL-M](https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE) contient des restrictions d’utilisation. L’hébergement pour des tiers par API est couvert par la clause 4. Examiner notamment les clauses 4 et 5 et l’annexe A avant ouverture, et intégrer les restrictions applicables aux conditions clients. Le profil de ce dépôt est réservé au CPU. Pour un essai privé des 32 langues avec ce pack, compléter les variables précédentes.

```sh
python -m scripts.install_world --pack super
python -m scripts.install_world --pack super --check
export VOICE_WORLD=all VOICE_SUPERTONIC=1
```

Démarrer `python -m scripts.studio` ou `docker compose up --build` puis ouvrir [le studio local](http://127.0.0.1:8765). Les modèles attendus sont sous `models/` et `models/world/`. Hors Compose, `VOICE_WORLD_DIR` désigne éventuellement un autre répertoire pour les fichiers supplémentaires. Pour revenir au socle, retirer les variables de cette section et redémarrer les deux processus. Ne pas modifier le fichier de clés pour y inscrire ces options.

## Reproduire les essais locaux

Utiliser des dossiers de sortie privés neufs. Les WAV et le lecteur contiennent uniquement des essais synthétiques, à conserver hors Git. Pour le lecteur, le dossier de référence des 66 premières voix contient le rapport historique `langues.json` et les WAV correspondants. Une nouvelle synthèse peut faire varier les empreintes.

```sh
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 MODEL_THREADS=3
export VOICE_WORLD=all VOICE_SUPERTONIC=1
export VOICE_KITTEN_FR=all VOICE_WORLD_KITTEN=1 VOICE_CREATIONS=1
ESSAI=$(mktemp -d)
for pack in base kitten creations super
do
  python -m scripts.qualify_world "$ESSAI/$pack" --pack "$pack"
done
python -m scripts.check_espeak_world --output "$ESSAI/espeak.json"
python -m tests.browser_world
python -m tests.browser_multilingual "$ESSAI/appels.json"
env -u VOICE_WORLD -u VOICE_SUPERTONIC -u VOICE_CREATIONS -u VOICE_WORLD_KITTEN python -m scripts.qualify_languages "$ESSAI/reference"
python -m scripts.recognize_world "$ESSAI/super" "$ESSAI/reference" "$ESSAI/dictees.json"
python -m scripts.listen_world "$ESSAI/reference" "$ESSAI" "$ESSAI/studio.html"
python -m tests.browser_listen_world "$ESSAI/studio.html"
```

Installer Playwright et Chromium pour les tests navigateur comme indiqué dans le README. Le lecteur hors ligne a démarré les 182 extraits, enchaîné les 32 langues en lecture accélérée et exporté deux favoris sans requête réseau. Il facilite une écoute humaine et ne remplace pas un appel. Les tests GitHub rejouent les contrôles sans télécharger les modèles. Les résultats d’inférence proviennent du poste de qualification local.
