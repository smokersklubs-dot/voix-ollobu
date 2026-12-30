# V19 · Compréhension et délai de réponse en français

**Décision de qualification du 28 décembre 2026** — Conserver les réglages V19 désactivés par défaut. Sur 41 tours par profil, la proportion de réponses jugées justes passe de 65,9 % à 80,5 %. Le gain de six réponses s’accompagne de deux réponses utiles de moins sous 800 ms. Le profil candidat manque 24 succès pour atteindre les 39 sur 41 exigés. Le contrôle strict échoue.

[Ouvrir l’Atelier](../v16/atelier.md) · [Lire les mesures](bilan.json) · [Consulter les avis](avis.json) · [Tester son PC](pc.md)

| Mesure sur CPU | Témoin V18 rejoué | V19 avec les trois options |
|---|---:|---:|
| Rendus Web Audio confirmés | 41/41 | 41/41 |
| Réponses jugées justes | 27 | 33 |
| Erreurs | 11 | 6 |
| Demandes de précision | 3 | 2 |
| Réponses utiles sous 800 ms | 17/41 (41,5 %) | 15/41 (36,6 %) |
| Médiane du premier son | 740 ms | 840 ms |
| P95 du premier son | 1 790 ms | 1 870 ms |
| Maximum | 1 970 ms | 5 541 ms |

Les deux profils utilisent Qwen3 1,7B Q4_K_M. Le témoin est rejoué pendant la même campagne. Les [mesures historiques de V18](../v18/qualification.md) sur trois modèles restent séparées. La réponse peut venir d’un outil local, de Qwen ou d’une demande de précision. La répartition varie en fonction de la transcription.

| Tours effectivement traités par Qwen | Témoin | V19 |
|---|---:|---:|
| Réponses justes | 21/32 | 27/33 |
| Utiles sous 800 ms | 11/32 | 9/33 |
| Médiane du premier son | 849,5 ms | 949 ms |
| P95 du premier son | 1 880 ms | 2 360 ms |
| Médiane jusqu’à la transcription, fin de tour comprise | 431 ms | 426 ms |
| Médiane entre la transcription et le premier segment | 230,5 ms | 275 ms |
| Médiane entre le premier segment et le premier son | 156 ms | 168 ms |

Ces médianes ne s’additionnent pas. Sur le cas le plus lent, la transcription arrive en 404 ms, le premier segment de réponse 4 854 ms plus tard et le premier son après encore 283 ms. Il faut donc tester en priorité la durée de génération sur le PC cible et contrôler les longues attentes avant la première phrase. Même avec un calcul instantané, les 33 réponses jugées justes seraient insuffisantes pour obtenir 39 succès.

| Série | Justes, témoin puis V19 | Utiles sous 800 ms, témoin puis V19 |
|---|---:|---:|
| [Premier passage](temoin.json) et [essai](essai.json) | 10 → 13 sur 16 | 6 → 4 sur 16 |
| [Deuxième passage](temoin-bis.json) et [essai](essai-bis.json) | 10 → 13 sur 16 | 6 → 7 sur 16 |
| [Contrôle](temoin-extra.json) et [essai](essai-extra.json) | 7 → 7 sur 9 | 5 → 4 sur 9 |

Le même enregistrement de « plat typique » est transcrit correctement lors du premier passage V19, puis en « platypique » lors du second. La demande sur le bébé du chat obtient une clarification, puis une réponse correcte après 5 541 ms. La qualité reste variable d’une répétition à l’autre.

## Portée des essais

Linux, AMD EPYC 9V45, neuf processeurs logiques partagés, Chromium 149 et entrée française synthétique Siwis. Whisper base et small quantifiés, Qwen3 et les voix locales Amélie et Théo ont fonctionné sur CPU. Le mode auto-llm a signalé `cuda_unavailable` et basculé sur CPU. Les 82 tours utilisent les vrais modèles locaux et le rendu audio du navigateur.

En complément, 466 tests Python, 151 tests JavaScript et sept scénarios Chromium distincts ont réussi localement. Ces derniers vérifient notamment l’Atelier, l’association PC, la trace d’appel, les autorisations, les routes et les quotas avec des composants simulés. Le fichier autonome a lu les quatre extraits intégrés à deux largeurs d’écran. Le diagnostic matériel a signalé l’absence d’Ollama sur cette machine. Le lecteur a été testé avec un rapport synthétique.

Les haut-parleurs, l’écoute humaine, la RTX 4060, le trajet PC–VPS et les appels réels sur iPhone et Samsung restent à qualifier. Les essais de cette campagne ne couvrent pas les autres langues en conversation libre. Aucune validation commerciale ne découle de ces chiffres.

## Ce qui a changé

- **Écoute française** — [Le réglage de Whisper](asr.md) évite certaines relectures quand aucun jeton n’est très incertain. Une seconde passe sur les phrases courtes dispose de davantage de contexte acoustique. La dictée et les glossaires ne changent pas.
- **Dialogue** — Le modèle local Qwen3 1,7B reçoit une consigne courte et utilise le décodage glouton pour certaines suggestions et définitions en français. Le premier tour doit être bref et neutre. Ce changement de formulation est désactivé pour une personnalité expressive, une relance avec historique ou un dialogue délégué au PC. Aucun texte de réponse du banc n’est ajouté au moteur.
- **Tour de parole** — Le moteur donne priorité à la transcription de fin de tour sur les prévisualisations concurrentes. Après un seul essai, une question admissible disposant déjà d’un brouillon local peut se terminer après 360 ms de silence. Une relance courte dont le sujet est confirmé par l’historique conserve au moins 520 ms. Une consonne tardive ou une reprise annule le brouillon. Une hésitation, un chiffre arabe, une phrase ouverte, une commande ou un doute empêchent le raccourci. Une pause naturelle au milieu d’une phrase peut encore ressembler à une fin de tour. Le test de reprise à 340 ms utilise un signal synthétique.
- **Atelier** — L’accueil ouvre la comparaison. L’onglet Performances affiche les délais par étape, les réponses justes, les demandes de précision et les erreurs. Il permet de distinguer tous les tours des seuls tours attribués à Qwen. L’ancien comparatif des trois modèles reste disponible.
- **Windows** — Le [choix 18 du menu](pc.md) crée un rapport GPU local, sans achat ni téléchargement de modèle. Il mesure le délai de génération du texte dans Ollama. Le budget propre au relais est de 550 ms. Le fichier se lit dans l’Atelier avec **Importer le diagnostic RTX**. Le lecteur valide les empreintes des modèles, l’allocation déclarée et les totaux. Il n’authentifie pas la machine. Les trois langues des neuf épreuves textuelles du PC sont le français, l’anglais et le chinois.

## Mise en route sur un poste de test

Le réglage initial du projet demeure Qwen3 0,6B sur CPU. Les modifications de la V19 sont testées ici avec le 1,7B. Conserver un service de modèles privé. Pour le studio lancé depuis les sources, suivre la [préparation de l’Atelier](../v16/atelier.md) et les [prérequis du profil](../v18/qualification.md). Après installation des dépendances et des poids vérifiés, lancer avec les options choisies dans le même terminal.

```bash
export VOICE_QWEN_PROFILE=qwen3:1.7b VOICE_KITTEN_FR=pico
export VOICE_LOW_LATENCY=1 VOICE_DEVICE=auto-llm
export VOICE_V17_DRAFT=1 VOICE_V17_PICO=1
export VOICE_V19_ASR=1 VOICE_V19_TURN=1 VOICE_V19_DIALOGUE=1
python -m scripts.models --check
python -m scripts.studio
```

Désactiver les trois variables V19 et redémarrer pour retrouver le témoin. Les réglages s’activent séparément. La comparaison globale mesure leur effet combiné. Le repli de chargement CUDA est décrit dans le [guide GPU Linux](../v18/gpu.md). Pour une carte graphique distante du VPS, utiliser le [relais Windows](../v18/agent.md) avec association et autorisation par compte. Aucun modèle n’est installé sur le PC à distance.

## Reproduire les chiffres

Les journaux contiennent seulement des scénarios de développement à voix synthétiques. Ne pas y ajouter de conversation client. Le banc utilise les mêmes WAV à chaque passage. La série principale de 16 tours est rejouée deux fois et les neuf questions de contrôle une fois par version. Les 41 positions de test comprennent des répétitions. La charge CPU est partagée. Les deux passages ne suffisent pas à établir une différence statistiquement fiable.

Le premier son utilise l’horloge de Web Audio, du dernier niveau d’entrée ≥ 0,008 au premier niveau de sortie ≥ 0,015. Une réponse utile pour le score doit être complète, jugée juste et informative dès la première proposition. Un début à 800 ms échoue. Une demande de précision peut protéger contre une erreur mais ne rapporte pas de point. Le P95 porte sur tous les rendus confirmés. Le délai ne prouve ni l’instant du premier mot signifiant ni le son physique.

Le [comparateur V19](../../scripts/score_v19.py) réutilise le [barème V18](../../scripts/score_v18.py). Les réponses ouvertes ont été jugées sur texte par IA. Les verdicts sont liés par empreinte au contexte, au WAV, au texte entendu et à la réponse. Les avis identiques ont été conservés. Une lecture corrigée de « mot fragile » suivie d’une définition partiellement en anglais a été refusée. Les réponses et le barème restent à vérifier par des francophones. Les options ont été développées sur ces scénarios connus. Il faudra un corpus indépendant et des appels sur appareils avant toute validation commerciale.

```bash
python -m scripts.score_v19 > /tmp/bilan-ollobu-v19.json
diff -u docs/v19/bilan.json /tmp/bilan-ollobu-v19.json
python -m scripts.score_v19 --require-95
```

Le contrôle strict renvoie 2 si l’objectif échoue, 1 si les entrées sont invalides. Le code 0 exige 95 % sur le total et sur les tours du modèle, la conservation des tours Qwen et la confirmation des rendus de chaque version. Les tests de non-régression recalculent le rapport même quand l’objectif produit échoue.

### Relancer les six séries

Utiliser Chromium via Playwright ou définir `CHROMIUM_PATH`. La comparaison impose des versions de navigateur, profils matériels et réglages communs, sauf les trois options V19. Générer les entrées une fois dans un nouveau dossier ou réutiliser le dossier de référence.

```bash
set -eu
d="$(mktemp -d)"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=3 MKL_NUM_THREADS=1
export WHISPER_THREADS=6 VOICE_LLM_THREADS=6 MODEL_THREADS=3
export VOICE_QWEN_PROFILE=qwen3:1.7b VOICE_DEVICE=auto-llm
export VOICE_PARTIALS=1 VOICE_WARM_PREFIXES=stock VOICE_QWEN_MMAP=1
export VOICE_LOCAL_TOOLS=1 VOICE_LOW_LATENCY=1 VOICE_QUICK_FACTS=0
export VOICE_QWEN_COMPACT=0 VOICE_V11_ENDPOINT=0
export VOICE_V17_DRAFT=1 VOICE_V17_PICO=1
python -m tests.browser_free "$d/stimuli" --generate
python -m tests.browser_free "$d/stimuli" --generate --transfer
rejouer_essai_ollobu() {
  nom="$1"
  option="$2"
  shift 2
  VOICE_V19_ASR="$option" VOICE_V19_TURN="$option" VOICE_V19_DIALOGUE="$option" \
    DIALOGUE_REPORT="$d/$nom.json" python -m tests.browser_free "$d/stimuli" "$@"
}
rejouer_essai_ollobu temoin 0
rejouer_essai_ollobu essai 1
rejouer_essai_ollobu essai-extra 1 --transfer
rejouer_essai_ollobu temoin-extra 0 --transfer
rejouer_essai_ollobu temoin-bis 0
rejouer_essai_ollobu essai-bis 1
python -m scripts.score_v19 "$d" --review-template > "$d/avis.json"
# Renseigner les verdicts après lecture de chaque paire
python -m scripts.score_v19 "$d" --require-95
```

Les valeurs des verdicts sont `correct` pour une réponse juste et informative dès le premier segment, `wrong` pour une mauvaise interprétation ou une erreur, `late` si la bonne information arrive après le premier segment. Une revue incomplète bloque le bilan.
