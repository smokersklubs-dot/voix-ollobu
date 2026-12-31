# V23 — MiniCPM5 sur le VPS CPU (expérimental)

**Aucune mesure V23 publiée.** Ne pas déduire une latence des benchmarks texte.
Ollobu garde Qwen par défaut, sans fusion, déploiement, service externe payant
ni changement du serveur actuel. Whisper et TTS restent locaux.

## Profils
- `minicpm5:2b-q4` : poids officiels OpenBMB Q4_K_M, 1 561 318 368 octets.
- `minicpm5:2b-q8` : poids officiels Q8_0, 2 679 710 688 octets.
- `qwen3:1.7b` : témoin actuel, même pipeline de voix.

Le catalogue, l'installateur atomique et le contrôle de santé emploient
les SHA-256 officiels et refusent les poids altérés. Les tailles ne comprennent
pas le cache KV, Whisper, le TTS ou le système.
MiniCPM5 est un modèle **texte**, pas de voix directe. Son format ChatML
inclut un bloc de raisonnement vide dans les réponses et l'historique :
le mode vocal demande une réponse directe. Les outils exécutables ne
sont pas ouverts par cette intégration. Le format a été vérifié sur
[le template officiel](https://huggingface.co/openbmb/MiniCPM5-2B/blob/main/chat_template.jinja).
[Q4](https://huggingface.co/openbmb/MiniCPM5-2B-GGUF/raw/main/MiniCPM5-2B-Q4_K_M.gguf)
et [Q8](https://huggingface.co/openbmb/MiniCPM5-2B-GGUF/raw/main/MiniCPM5-2B-Q8_0.gguf).

## Recette isolée Contabo
Utiliser un nouveau checkout de cette branche et un utilisateur non-root,
avec assez de RAM (8 Gio libres préalables au minimum) et disque (prévoir
au moins 12 Gio libres pour modèles, installation et rapports).
Ne pas lancer dans un conteneur de production, sur un runner public
auto-hébergé ni avec un socket Docker. Aucun service n'est redémarré.
Les téléchargements et dépendances sont explicites, dans le checkout/venv.

```bash
WORK="$HOME/ollobu-v23-lab"
bash scripts/qualify_vps_voice_models.sh check "$WORK"
bash scripts/qualify_vps_voice_models.sh prepare "$WORK"
bash scripts/qualify_vps_voice_models.sh run "$WORK" 3,3,2
```

STT, LLM et TTS ont des budgets de threads séparés; augmenter après
observation de la charge du VPS, sans monopoliser les autres services.
CPU strict, contexte compact (1024 tokens, promotion à 4096 sans troncature),
préfixes publics réutilisables, mode conversation V21, réponses sans
raisonnement, voix Kitten Pico, anticipation V17. Vérifier la régression
éventuelle contre un dossier neuf sans `--compact` via le banc Python.
Aucun raccourci de faits pré-écrits ou calcul local dans ce benchmark.

## 150 tours et seuil
Les trois modèles reçoivent chacun 50 tours (2 répétitions appariées du
corpus de 25, dont 9 de transfert). Le moteur, le navigateur Chromium et
la synthèse exécutent réellement ces tours; les entrées sont des voix
synthétiques Siwis et ne prouvent pas le microphone physique.
L'ordre des modèles et des corpus est inversé au second passage.
Le banc conserve les échecs, les traces, le commit et les caractéristiques
du matériel. Il refuse un changement de corpus, un profil incorrect,
un repli CPU en mode GPU et les rapports dupliqués ou incomplets.
Corriger uniquement les verdicts de `avis.json` après lecture du contexte,
de la première proposition et de la réponse complète. Le score mesure
la première proposition utile dont le rendu commence avant 800 ms, pas
la première syllabe porteuse de sens effectivement entendue au haut-parleur.

```bash
source "$WORK/venv/bin/activate"
python -m scripts.bench_voice_models /chemin/du/rapport --score --require-95
# Puis une NOUVELLE campagne de confirmation de 150 tours du meilleur profil :
bash scripts/qualify_vps_voice_models.sh confirm "$WORK" 3,3,2 minicpm5:2b-q4
```

Pour comparer: 48/50 par moteur (95 % arrondis au nombre entier supérieur),
sans agréger les modèles. Pour confirmer un vainqueur: 143/150, revue
sémantique obligatoire. Les échecs, clarifications et réponses trop tardives
ne comptent pas en succès. Le script `--score` retourne la ventilation
STT/dialogue/audio et la médiane; `--require-95` sort 2 si aucun modèle
n'atteint le seuil. Aucun passage vert sur une simple exécution du lanceur.

## Alternatives à explorer après cette comparaison
- [LFM2.5-2.6B](https://huggingface.co/blog/LiquidAI/lfm2-5-2-6b) : architecture
  hybride, candidat CPU multilingue et outils; performances françaises à mesurer.
- [MiniCPM5-1B](https://huggingface.co/openbmb/MiniCPM5-1B) : encore plus compact,
  comparaison de la qualité nécessaire.
- [LFM3-Audio-2B](https://huggingface.co/LiquidAI/LFM3-Audio-2B) : voix directe
  expérimentale, conversation native déclarée en anglais uniquement, même si
  transcription et synthèse couvrent notamment le français.
- Qwen3.5-2B et Gemma 4 E2B : challengers texte, sans présumer la latence CPU.
  Vérifier la licence de chaque nouveau modèle avant une intégration commerciale.

Une nouvelle campagne GPU optionnelle peut utiliser `--device cuda-llm`
sur un GPU déjà disponible, avec le même corpus et les dépendances CUDA
de V22. Pas de GPU requis pour le VPS. Ne pas attribuer une mesure cloud
à la RTX physique ni un score de cet autre hôte au VPS.
