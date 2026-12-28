# V17 · Le délai avant la première voix

Mesures du 28 décembre 2026. **Le seuil de 800 ms n’est pas garanti.** Dans l’[Atelier](../v16/atelier.md), la rubrique Performances affiche les délais de Qwen. La page affiche les mesures du banc, jamais une estimation de la vitesse de l’appareil qui la consulte.

## Comparaison

Les valeurs ci-dessous regroupent deux passages du même jeu de 16 demandes, avant et après. La médiane et le P90 sont recalculés sur les tours individuels. Le P90 est la durée dans laquelle 90 % des rendus ont commencé, au rang entier supérieur. Un tour à 800 ms échoue au critère strict. Les demandes de clarification restent dans le dénominateur global mais ne comptent jamais comme un succès.

| Périmètre | Version | Sous 800 ms | Médiane | P90 | Maximum |
|---|---|---:|---:|---:|---:|
| Qwen seul | Témoin | 12 / 24 | 785 ms | 1 290 ms | 1 371 ms |
| Qwen seul | V17 | 14 / 24 | 725,5 ms | 1 080 ms | 1 250 ms |
| Tous les tours | Témoin | 16 / 32 | 705 ms | 1 190 ms | 1 371 ms |
| Tous les tours | V17 | 18 / 32 | 651,5 ms | 1 010 ms | 1 250 ms |

Le résultat Qwen exclut les réponses des outils de calcul arithmétique et de données linguistiques, ainsi que les demandes de clarification. Sur les 17 paires Qwen dont la transcription et le texte généré sont identiques, le gain médian est de 50 ms. La variation de charge et les légères différences de capture dans Chromium empêchent d’attribuer l’intégralité de la variation aux options.

Après modification, les médianes Qwen sont de 431 ms de la fin de parole à la transcription, 92 ms de la transcription à la première proposition puis 146,5 ms de la proposition au son. Elles ne s’additionnent pas. Sur les 10 tours trop lents, le seuil est franchi 6 fois pendant la génération et 4 fois entre la première proposition et le rendu audio.

- [Premier témoin](temoin.json) et [premier essai](candidat.json)
- [Témoin répété](retour.json) et [essai répété](confirmation.json)
- [Bilan des deux passages](bilan.json) avec les changements de texte ou de source, numérotés de 1 à 32
- [Deuxième corpus témoin](controle.json), [essai](transfert.json) et [bilan distinct](bilan-transfert.json)

Sur neuf questions supplémentaires, en comptant uniquement les six réponses Qwen, le délai médian passe de 670,5 à 615 ms et le P90 de 1 309 à 1 180 ms. Cinq réponses sur six passent sous 800 ms, contre quatre. Les corpus sont des scénarios de développement connus. Ils ne constituent pas une évaluation indépendante de la conversation spontanée.

## Pourquoi la validation reste ouverte

- La question sur le contraire de froid donne « l’humidité » en 580 ms. Ce rendu est rapide et faux. Sur la première passe avec options, le modèle attribue aussi Les Misérables à Émile Zola. La reconnaissance de « plat typique » donne « platypique ». Les textes ont été examinés séparément. Il reste à qualifier la justesse et le naturel à l’écoute.
- Les [horloges du navigateur](../../tests/browser_status.py) partent du dernier niveau d’entrée d’au moins 0,008 et s’arrêtent au premier niveau de sortie d’au moins 0,015. Il faut ensuite une confirmation de lecture à la vidange du lecteur. Le délai comprend le silence de fin de parole. Le premier jeton, l’envoi du WAV et le début du tampon ne remplacent pas cette mesure. Le son physique et le caractère utile du premier mot ne sont pas établis.
- Même machine Linux, CPU AMD EPYC 9V45 avec neuf processeurs logiques visibles, Chromium 149 sans interface, WebSocket local. Entrée synthétique Siwis, Whisper base et small Q5, Qwen3 0.6B Q8 et Kitten Pico (Amélie et Théo). Les modèles sont préchauffés. Six fils pour Whisper, six pour Qwen, trois pour la synthèse. Aucun appel réseau client, VPS distant, GPU, iPhone, Samsung ou micro physique dans cette comparaison.
- La [V15](../v15/latence.md) et la [V16](../v16/qualification.md) avaient des conditions différentes. Le témoin exécuté ici est le point de comparaison.

## Modifications et limites

1. Si Whisper a explicitement validé son deuxième décodage français, Qwen peut commencer un brouillon local pendant la pause restante. Les relances courtes en contexte gardent leur fenêtre Whisper normale. Le moteur peut supprimer une répétition exacte du sujet si la relance renvoie sans ambiguïté au sujet déjà entendu. Aucune liste de réponses n’a été ajoutée.
2. Le brouillon reste en mémoire du tour. Une reprise l’annule. Une incertitude, une commande, la dictée, un contexte d’apprentissage ou une intégration hôte ne bénéficient pas de cette extension. Pas d’envoi au PC pour cette extension. Ni synthèse ni affichage du brouillon avant validation du tour. Les seuils de détection et le délai de fin de parole restent inchangés.
3. Pour le premier groupe phonétique de chaque synthèse Pico, la marge initiale peut passer de 50 à 20 ms si les 720 échantillons retranchés sont tous sous 0,0002 en amplitude absolue. La marge habituelle est conservée au moindre doute. La fin du signal reste intacte, et le décalage d’alignement est mis à jour. Les repères phonétiques sont des prédictions.
4. Essais exploratoires écartés sur ce banc. Avec deux décodages Whisper lancés simultanément et anticipation, la médiane globale est montée à 990 ms. Cette variante a été retirée. L’anticipation seule a donné 830 ms de médiane Qwen, et l’essai avec restauration des préfixes 880 ms. Les prompts plus courts ont produit des erreurs factuelles et n’ont pas été adoptés. Aucun de ces essais exploratoires n’est inclus dans le bilan des réglages retenus.

## Essayer en interne

Les deux nouveautés sont désactivées par défaut. Sur un studio local avec les modèles installés, reprendre les instructions du [lanceur](../../README.md) et ajouter les options d’environnement suivantes. Les mêmes variables sont disponibles avec Compose. Le mode dépend du décodeur Qwen local du studio. Le service intégrant un agent Ollobu externe garde son propre chemin de réponse.

```bash
export VOICE_LOW_LATENCY=1 VOICE_KITTEN_FR=pico
export VOICE_V17_DRAFT=1 VOICE_V17_PICO=1
python -m scripts.studio
```

Pour revenir à la référence, désactiver les deux options V17 et relancer les processus. La page de l’Atelier nécessite aussi le dossier d’extraits indiqué dans le [guide](../v16/atelier.md).

## Contrôles effectués

- Les 395 tests Python ont réussi, y compris les essais conditionnels du décodeur Qwen avec poids, ainsi que les 146 tests JavaScript. Deux avertissements de fermeture de fichiers internes à llama-cpp-python apparaissent à l’arrêt. Jieba signale des séquences d’échappement à l’import pendant l’export chinois.
- La navigation de l’Atelier, le comparatif et l’import ont été testés dans Chromium. L’export autonome a joué les quatre extraits de modèles sur deux largeurs de fenêtre, sans requête HTTP. Cela vérifie le lecteur logiciel. L’évaluation perceptive et les essais sur téléphones restent à faire.
- Les deux contrôles stricts de vitesse renvoient le code 2. Les données publiées concernent uniquement des phrases synthétiques de test. L’audio et les poids restent hors Git.

## Reproduire les mesures

Avec l’environnement Python du projet et les modèles installés, utiliser Chromium compatible avec Playwright ou définir `CHROMIUM_PATH`. Conserver les mêmes WAV pour chaque paire. Les essais suivants sollicitent réellement les modèles sur la machine de test.

```bash
set -eu
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=3 MKL_NUM_THREADS=1
export WHISPER_THREADS=6 VOICE_LLM_THREADS=6 MODEL_THREADS=3
export VOICE_PARTIALS=1 VOICE_WARM_PREFIXES=stock VOICE_QWEN_MMAP=1
export VOICE_LOCAL_TOOLS=1 VOICE_LOW_LATENCY=1 VOICE_QUICK_FACTS=0
export VOICE_QWEN_COMPACT=0 VOICE_V11_ENDPOINT=0
d="$(mktemp -d)"
python -m tests.browser_free "$d/stimuli" --generate
python -m tests.browser_free "$d/stimuli" --generate --transfer
rejouer_ollobu() {
    profil="$1"
    fichier="$2"
    shift 2
    VOICE_V17_DRAFT="$profil" VOICE_V17_PICO="$profil" DIALOGUE_REPORT="$d/$fichier.json" \
      python -m tests.browser_free "$d/stimuli" "$@"
}
rejouer_ollobu 0 temoin
rejouer_ollobu 0 controle --transfer
rejouer_ollobu 1 candidat
rejouer_ollobu 1 transfert --transfer
rejouer_ollobu 0 retour
rejouer_ollobu 1 confirmation
python -m scripts.score_v17 "$d/controle.json" "$d/transfert.json" --transfer
python -m scripts.score_v17 "$d/temoin.json" "$d/candidat.json" \
  --repeat "$d/retour.json" "$d/confirmation.json" --require-800
```

Le comparateur renvoie 1 si les entrées sont incompatibles, 2 si le budget demandé échoue et 0 si le calcul demandé réussit. La suite ordinaire recalcule les bilans archivés sans installer les poids. Une CI verte ne certifie pas la latence. Pour statuer sur la livraison, reprendre ces mesures via le véritable trajet PC et VPS, puis effectuer le [test des appareils](../v13/mobile.md) avec écoute et appréciation de la réponse.
