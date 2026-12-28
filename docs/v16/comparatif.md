# Comparer les modèles de dialogue sur un PC Windows

**Point de départ conseillé pour une carte de 8 Go** — essayer Qwen3 1,7B et conserver le petit modèle comme témoin. Essayer aussi le 4B Instruct si la mémoire disponible avec les modules audio le permet. Choisir ensuite selon les réponses **justes et rendues à temps**. Aucune des trois variantes n’a été mesurée sur la RTX 4060 du client à ce stade.

## Refaire le test sur sa propre carte

1. Installer le [client Windows](../../scripts/windows/agent/README.md), ouvrir Ollama local et arrêter l’agent avec le choix **6**. Fermer les autres tâches lourdes pour le premier essai.
2. Préparer les modèles souhaités avec le choix **2** de l’agent. Vérifier la connexion et l’espace disque avant de confirmer chaque téléchargement. Le choix **16** mesure les modèles déjà présents, sans installation, microphone ni code d’association. En ligne de commande depuis le dépôt et son environnement client, lancer `python -m scripts.pc_agent compare`.
3. Relever les erreurs, le nombre de réponses reconnues sous le budget, la médiane et le P90 pour chaque modèle. Refaire ensuite un appel dans les conditions ordinaires d’utilisation, avec la reconnaissance et la synthèse chargées si elles sont activées. La taille sur disque n’indique pas la mémoire réellement disponible. L’agent vérifie le chargement complet en VRAM déclaré par [Ollama](https://docs.ollama.com/api/ps).
4. Utiliser le choix **17** pour enregistrer son modèle puis relancer l’agent. Dans le studio, autoriser le PC pour un appel. Vérifier que les tours sont effectivement rendus par la voie PC et comparer au CPU du serveur. Aucun modèle n’est sélectionné automatiquement par le test.

Le comparatif pose neuf questions fixes, trois par langue. Chaque série inclut une question de connaissance, un calcul et une référence au contexte après correction. Il envoie uniquement ces données publiques à Ollama local. Les réponses et l’historique ne sont pas imprimés. Le code de sortie vaut 0 si au moins une série de neuf générations est complète, 2 sinon. Il ne valide ni la qualité ni la latence. L’agent continue à refuser les modèles distants, remplacés, partiellement déchargés ou interrompus avant la fin.

| Modèle autorisé | Taille annoncée | Quantification | Usage à vérifier |
| --- | ---: | --- | --- |
| [Qwen3 0,6B](https://ollama.com/library/qwen3:0.6b) | 523 Mo | Q4_K_M | Témoin de la V15 |
| [Qwen3 1,7B](https://ollama.com/library/qwen3:1.7b) | 1,4 Go | Q4_K_M | Compromis entre qualité et délai |
| [Qwen3 4B Instruct](https://ollama.com/library/qwen3:4b-instruct) | 2,5 Go | Q4_K_M | Réponses plus difficiles et charge mémoire |

Les trois fiches d’Ollama indiquent Apache-2.0. Les empreintes SHA-256 des trois manifestes ont été recalculées depuis le registre officiel et sont figées dans [l’adaptateur](../../engine/pc_ollama.py). Pour vérifier un changement du registre sans télécharger les poids, exécuter ce contrôle volontaire depuis le dépôt.

```python
import hashlib
from urllib.request import urlopen
from engine.pc_ollama import _MANIFESTS

for model, expected in _MANIFESTS.items():
    tag = model.split(":")[1]
    with urlopen(f"https://registry.ollama.ai/v2/library/qwen3/manifests/{tag}", timeout=15) as response:
        digest = hashlib.sha256(response.read()).hexdigest()
    print(model, digest, digest == expected)
```

En cas d’écart, examiner la nouvelle version et refaire la qualification avant tout changement. Le client ne réécrit pas les empreintes.

## Pourquoi le 4B Instruct

Lors du [premier essai Windows](https://github.com/smokersklubs-dot/voix-ollobu/actions/runs/52312181888/job/161785341750), le tag générique `qwen3:4b` n’a donné aucune réponse utilisable sur neuf dans le budget de 96 jetons. L’agent refuse désormais ce tag. La variante [Instruct 2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) dispose de sa propre empreinte et commence directement la réponse après l’en-tête de l’assistant. Le banc et le client utilisent le même format. Une génération tronquée ne rapporte aucun point et une série sans aucune réponse reconnue fait échouer le contrôle GitHub.

Le [script de contrôle](../../scripts/compare_pc_cpu.py) télécharge les couches de poids vérifiées pour les neuf questions publiques et les efface en sortie. Il exécute llama.cpp sur quatre threads CPU après chauffe, sans Ollama actif et sans le délai d’abandon du PC. Les réponses et les délais de ce contrôle de compatibilité figurent dans les journaux du travail `qwen-cpu` et dans le bilan de la PR. Ce test ne doit recevoir aucune donnée client.

## Interpréter le délai

Le premier texte est le premier fragment non vide. La réponse complète inclut la vérification finale du modèle. La mesure commence avant les sondes locales et exclut le préchauffage. Chaque demande expire après trois secondes. Seules les réponses complètes ont un délai, mais le dénominateur des scores reste neuf, même en cas d’échec.

Le nombre de réponses reconnues en moins de **550 ms** utilise le budget actuel du calcul distant. Il reste à déduire le temps de transport en situation réelle. Même une réponse complète obtenue sous ce budget peut arriver après le premier texte du CPU de secours. Le test ne mesure ni le délai de transcription, ni la synthèse, ni le rendu sonore. Il ne permet donc pas de conclure sur l’objectif des 800 ms en conversation.

## Témoin réel sur CPU, 28 décembre 2026

Le banc Linux disposait de Qwen3 0,6B **Q8** et de llama-cpp-python 0.3.19. Il ne disposait ni d’Ollama actif ni d’un GPU client. Neuf générations ont été réalisées directement sur CPU, un thread et remise à zéro du contexte à chaque question. Ce témoin diffère des trois variantes Q4_K_M servies par Ollama. Sa fonction est de mettre en évidence les erreurs du petit modèle et de rendre le protocole vérifiable.

| Nº | Attendu | Réponse réellement obtenue | Premier texte en ms | Réponse complète en ms |
| --- | --- | --- | ---: | ---: |
| 1 FR | Victor Hugo | Charlotte Brontë. | 1 425 | 1 933 |
| 2 FR | 84 | 7 | 1 490 | 1 562 |
| 3 FR | 631 | 631 | 1 919 | 2 094 |
| 4 EN | Lisbon | The capital of Portugal is Lisbon. | 1 271 | 1 685 |
| 5 EN | 48 | 6 boxes can fit 6 cards. | 1 350 | 1 873 |
| 6 EN | 294 | Order 294. | 1 784 | 2 199 |
| 7 ZH | 北京 | 北京。 | 1 297 | 1 450 |
| 8 ZH | 45 | 5箱共有45个盒子。 | 1 303 | 1 991 |
| 9 ZH | 735 | 批号735。 | 1 612 | 2 029 |

La médiane atteint **1 425 ms au premier texte** et **1 933 ms pour la réponse complète**. Seules 2 réponses sur 9 respectent le format demandé, après normalisation de la casse, de la largeur des caractères et de la ponctuation finale. Quatre autres donnent la bonne information sous une forme plus longue. Les trois erreurs concernent l’auteur des *Misérables*, la multiplication 12 × 7 et la multiplication 8 × 6.

Le [barème](../../engine/pc_compare.py) reconnaît une liste limitée de formulations équivalentes, enrichie après observation de ce témoin. Ainsi, le score de 6/9 ne constitue pas une évaluation indépendante de la compréhension. Une autre formulation correcte peut rester non reconnue. Les [tests du comparatif](../../tests/test_pc_compare.py) recalculent les scores du tableau, vérifient les erreurs et rejouent les trois protocoles avec des réponses simulées. Les 27 échanges simulés ne servent à aucune estimation de vitesse.

### Reproduire les neuf générations du témoin

Dans l’environnement de modèles du dépôt, après installation des poids de référence, lancer depuis la racine du projet sous Linux.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python - <<'PY'
from contextlib import closing
from engine.pc_compare import PROBES
from engine.qwen import prompt_for
from llama_cpp import Llama
import time
with closing(Llama(model_path="models/Qwen3-0.6B-Q8_0.gguf",verbose=False,n_threads=1,n_threads_batch=1,n_batch=256,n_ubatch=128,n_ctx=4096,use_mmap=True,n_gpu_layers=0)) as llm:
 for i,probe in enumerate(PROBES):
    llm.reset()
    prompt=prompt_for(probe.messages())
    start=time.perf_counter()
    first=0
    answer=''
    for chunk in llm.create_completion(prompt=prompt,max_tokens=96,temperature=.32,seed=17,stop=['<|im_end|>','<|im_start|>'],stream=True):
       part=chunk['choices'][0]['text']
       if not first and part.strip(): first=time.perf_counter()-start
       answer+=part
    elapsed=time.perf_counter()-start
    print(i+1,probe.lang,repr(answer[:100]),probe.score(answer),round(1000*first),round(1000*elapsed),flush=True)
PY
```
