# V24 — CPU partagé, comparaison MiniCPM5 Q4 / LFM2.5 Q4

Expérience isolée, sans modifier le modèle par défaut, sans fusion, déploiement
ni fournisseur facturant à l'appel. La cible historique reste 95 % de réponses
**correctes et audibles** en strictement moins de 800 ms après fin de parole.

## Mesure V23 partielle observée sur Contabo

Sur la campagne incomplète du commit ef5fca20e9458c31a843fb46cfb5661883812dbe,
50 tours ont été relevés dans les journaux (47 attribués à Qwen et 3
clarifications ou autres issues). Aucun onset sous 800 ms parmi ces 50 tours.
Pour les 47 tours Qwen, médianes observées: VAD 619 ms, STT 1633 ms,
premier token 2472 ms, délai de réponse à audio 446 ms, onset 5101 ms.
MiniCPM5 Q4 et Q8 n'ont pas chargé dans le runtime Python installé;
aucune comparaison sémantique complète et aucun score qualifiant V23.
Ces mesures ne remplacent pas le résultat historique 4/25.

## Réglages V24 opt-in

- Whisper Base multilingue Q5_1 officiel (59 707 625 octets, SHA-256 vérifié),
  petite fenêtre audio ajustée à la longueur, sauf énoncé long, indices ou
  autre langue. Conserver la voie normale et la reprise Small en cas de
  transcription insuffisamment fiable.
- Éviter la prévisualisation STT concurrente; conserver le brouillon privé
  précoce déclenché par le silence. La réactivité visuelle des partiels est
  un compromis à évaluer, pas un changement global.
- Contexte compact avec promotion sûre, poids résidents plutôt que mmap,
  inférence CPU uniquement et nombre de threads explicite.
- LFM2.5-2.6B Q4_K_M officiel, vérification de poids exacte et mode texte
  expérimental sans raisonnement audible. Ne pas utiliser les snapshots de
  préfixe sur son architecture hybride récurrente. Vérifier la compatibilité
  native avant de qualifier. Licence [LFM 1.0](https://huggingface.co/LiquidAI/LFM2.5-2.6B-GGUF)
  à examiner avant exploitation commerciale.
- Aucun raccourci de réponse statique: le modèle doit être réellement exécuté.

## Recette
Dans le compte non privilégié d'un conteneur dédié, réutiliser seulement le
venv/poids de la recette V23 vérifiés. Utiliser un dossier neuf par campagne.

```bash
bash scripts/qualify_vps_voice_models.sh prepare-fast /home/bench/lab
bash scripts/qualify_vps_voice_models.sh pair /home/bench/lab 4,4,2
# Après revue indépendante de chaque verdict dans avis.json:
python -m scripts.bench_voice_models /home/bench/lab/voice.XXXXXXXX --score --require-95
# Confirmer le meilleur profil sur 150 autres tours (exemple):
bash scripts/qualify_vps_voice_models.sh confirm-fast /home/bench/lab 4,4,2 lfm2.5:2.6b-q4
```

75 tours par modèle, mêmes entrées synthétiques françaises, ordre alterné,
nouvelles sessions. Exiger au moins 72/75, puis 143/150 sur le finaliste.
Toute omission, réponse erronée, clarification injustifiée ou audio tardif
reste un échec; toute campagne incomplète est non qualifiante. Le premier
son seul, un premier token ou les acquiescements vides ne sont pas un succès.
Le banc ne valide ni téléphone, Bluetooth ni RTX 4060 physiques.
