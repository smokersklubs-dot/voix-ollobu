# Recette V5 · Apprentissage vocal du 28 décembre 2026

**Pilote local**. Les sept étapes fonctionnent dans le studio. Les essais utilisent des voix de synthèse et des décisions scénarisées. Aucun avis humain ou résultat acoustique sur appareil physique ne peut être déduit de ces chiffres.

[Guide et règles du carnet](../APPRENTISSAGE.md) · [API v1](api.md#apprentissage-facultatif) · [Raccordement à Ollobu](integration.md#intégration-de-lapprentissage-v5)

## Le cas Dupont, deux fois sur deux comptes

Les deux séries de treize dictées ont reproduit les mêmes treize textes finaux, avec les mêmes résultats de validation, d’isolation et de retour arrière. Les poids Whisper restent fixes. La correction est effectuée sur le texte final, après le décodage. Une dictée ne crée ni commande ni message.

| Test par série | Résultat observé |
|---|---|
| Microphone autorisé sans accord d’apprentissage | Aucun identifiant d’observation ni contenu du tour dans le carnet |
| Trois signalements « du pont », puis une lecture après validation | Quatre transcriptions « du pont » sur quatre |
| Essai lancé, service redémarré, même signal Siwis | Trois transcriptions « Dupont » sur trois dans A |
| B en parallèle, même compagnon | « du pont » chez B |
| Phrase inédite lue par Amélie | « 500 boîtes rigides avec dorure pour Dupont. » chez A et « pour du pont. » chez B |
| Phrase hors métier | « Nous passons près du pont. » reste intacte |
| Retour arrière | « du pont » à nouveau chez A |
| Effacement | A désactivé et vide, B conserve ses propres observations |

| Mesure de transcription en ms | Avant, quatre tours | En essai, trois tours |
|---|---:|---:|
| [Première série](v5/dictee.json) | 733,0 | 810,4 |
| [Deuxième série](v5/dictee-2.json) | 668,5 | 640,0 |

Ce sont des moyennes après détection de fin de parole, sans la pause de 500 ms et sans dialogue. Le contrôle simultané ajoute une charge sur le premier tour d’essai. Les écarts changent de sens. **Aucun gain de vitesse reproductible n’est établi.** Voir le [protocole complet](dictee-v5.md).

## Studio et conversation

- Le [scénario Chromium avec Whisper](v5/studio.json) exécute quinze opérations de gestion, dont une désactivation, une réactivation et un nouvel effacement. Dix dictées de test passent par le WebSocket. Une onzième utilise le microphone virtuel injecté dans Chromium. Le carnet est actualisé, le brouillon reste modifiable et aucun contenu n’est envoyé au chat. La réception tardive d’un carnet après changement d’identité est ignorée.
- Deux essais du parcours d’appel complet utilisent une question française synthétique, Whisper, Qwen3 0.6B Q8 et Théo. La réponse affichée contient Paris. Le premier accusé Web Audio arrive [1 191,7 ms](v5/appel.json) puis [969,9 ms](v5/appel-2.json) après la fin de tour détectée. Un avis simulé est enregistré puis effacé. Ces observations ne mesurent ni le premier mot utile ni le son au haut-parleur. La comparaison de la [V4](qualification-v4.md) avait une autre origine temporelle.
- Les [essais du lexique](lexique-packaging.md) couvrent neuf phrases de synthèse, reconnues avant, pendant et après activation. Sur deux phrases métier en mandarin, quatre termes cibles apparaissent avec l’indice contre zéro sans. La reconnaissance retrouve les neuf textes d’origine après retrait. L’anglais et le français conservent quatre termes sur quatre, avec des erreurs ailleurs dans la phrase et un coût supplémentaire sur le banc anglais. [Relevé des 27 décodages](v5/glossary.json).

## Contrôles de non-régression

141 tests Python, 86 tests du SDK Node, les assertions du simulateur et les contrôles de configuration Compose ont réussi sous Linux. Les tests de politique couvrent le refus, la preuve périmée, les retours dupliqués, l’application avant validation, l’indépendance des comptes et des modes, la révocation pendant une transcription, la dégradation simulée, la durée de conservation et l’exclusion du carnet des sauvegardes. Une sauvegarde de préférences ne peut pas être restaurée devant un ancien carnet orphelin. Les tests du cache utilisent des réponses fixes de contrôle. Aucun gain de délai à grande échelle n’est revendiqué.

Chromium a exécuté six scénarios de régression et un parcours d’appel supplémentaire avec moteurs locaux. Certains scénarios isolent le transport ou l’interface avec des doublures. Les essais réels du modèle et du navigateur sont identifiés ci-dessus. Les neuf fichiers Kitten ont été contrôlés par empreinte. Seule la configuration des conteneurs a été vérifiée. Aucune exécution de CI distante, fusion ni mise en production.

## Reproduire sur un poste initialisé

Préparer les [modèles du studio et Pico](../README.md), installer Playwright et Chromium, puis arrêter le studio habituel. Définir `CHROMIUM_PATH` si nécessaire. Les tests d’appel utilisent les ports de bouclage 8765 et 8766. Les rapports du dépôt sont conservés séparément. Choisir un chemin neuf pour une nouvelle série.

```sh
python test_moteur_vocal.py
python -W error -m unittest discover -v
node --test tests/sdk*.mjs
for name in browser_learning browser_call_trace browser_echo browser_duplex_delay browser_studio_local browser_companion
do
  python -m tests.$name || exit 1
done
VOICE_LEARN_REAL=1 python -m tests.browser_learning
python -m tests.browser_learning_call
python -m scripts.learning_demo --out essai-synthetique/dictee-v5.json
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 WHISPER_THREADS=2 MODEL_THREADS=2 python -m tests.glossary_audio
```

## Limites de livraison

Les règles sont celles du catalogue. Le système n’ajoute pas librement tous les noms propres. Les rapports couvrent 7 et 30 jours glissants, sans e-mail ni diffusion entre clients. Les décisions de qualité linguistique restent des demandes d’essais hors ligne. Les tests de retrait automatique injectent des dégradations contrôlées. La satisfaction réelle, les accents, le bruit, les performances à plusieurs utilisateurs, les téléphones physiques, les périphériques Bluetooth et l’autorisation des décideurs en entreprise restent à qualifier. Le dépôt de l’application hôte n’a pas été modifié.

## Compatibilité du simulateur de la branche principale

Cette révision reprend le [point de départ 286c7af](https://github.com/smokersklubs-dot/voix-ollobu/tree/286c7aff71f02fe9090856b6b71e7a2cab46c245). Les changements de la PR 2 sont repris dans leur ensemble. Utiliser uniquement cette révision pour la revue finale.

Les fonctions Python de simulation `AppelCompagnon.dire` et `dictee_en_note` reçoivent désormais un carnet explicitement fourni et contrôlent le mode, la langue, le client et le compagnon. Sans carnet, elles ne lancent aucun apprentissage. Une correction automatique n’est pas comptée comme un nouveau signalement humain. Le temps de calcul d’une réponse texte ne remplace jamais le délai de rendu. La création explicite d’une note écrit le document demandé sur disque. Le studio de dictée ne l’appelle pas.

Le prototype de vocabulaire reste disponible hors ligne. Dans la chaîne de dictée V5, les indices passent par un identifiant fermé et validé, sans injection de vocabulaire client arbitraire dans un en-tête HTTP. La préparation du [réglage fin](../NIVEAU3_REGLAGE_FIN.md) et le [registre des voix](../NIVEAU4_VOIX_CLIENT.md) ont été testés sur des données de démonstration. Ils ne sont jamais alimentés par le carnet du studio. Les essais de cette branche ne valident ni Voicebox, ni un entraînement, ni le clonage, ni un processus complet de révocation fournisseur.
