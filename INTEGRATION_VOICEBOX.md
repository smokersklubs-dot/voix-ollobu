# Intégrer Voicebox à ton moteur Ollobu

Voicebox, de jamiepine, est un studio vocal open source, licence MIT,
qui tourne en local sur ta machine. C'est exactement la pièce voix et
oreilles qu'il manquait à ton moteur, sans service payant et sans que
ta voix parte sur internet.

## Ce que Voicebox apporte

- **Clonage de voix** à partir de quelques secondes d'audio
- **9 moteurs de voix** : Qwen3-TTS, Qwen CustomVoice, Qwen VoiceDesign,
  LuxTTS, Chatterbox Multilingual et Turbo, HumeAI TADA, Kokoro, OmniVoice
- **23 langues**, dont le français et le chinois pour ton travail
- **Dictée Whisper** : les oreilles, en local
- **API compatible OpenAI** : `POST /v1/audio/speech`, `GET /v1/models`
- **Serveur MCP** : un agent peut parler avec la voix choisie
- **100 % local** : modèles, voix et enregistrements restent chez toi
- macOS, Windows, Linux et Docker

## Qui fait quoi

```
Ton moteur Ollobu, le chef d'orchestre
  boucle d'appel, phrases, profils France/Chine, interruption,
  packaging, travail partagé, mémoire
        |
        |  API locale compatible OpenAI
        v
Voicebox, la voix et les oreilles
  clonage, 9 moteurs, dictée Whisper, effets, personnalités
```

Tu ne copies pas Voicebox, tu le branches. Ton moteur reste le tien,
Voicebox devient son instrument, comme Piper ou Kokoro, en beaucoup
plus puissant.

## Brancher, étape par étape

1. Installer Voicebox depuis voicebox.sh, ou lancer son Docker
2. Créer ton profil de voix dans Voicebox : clonage de ta propre voix
   avec quelques secondes d'enregistrement propre, ou voix prédéfinie
3. Créer le profil chinois pour ta collaboratrice si besoin
4. Définir hors du code :
   ```
   VOICEBOX_URL=http://localhost:17493
   VOICEBOX_VOIX=nom-de-ton-profil
   ```
5. Tester depuis ton moteur :
   ```python
   from voicebox import parler_voicebox, etat_voicebox
   print(etat_voicebox())
   audio, etat = parler_voicebox("Bonjour Bernard, ta commande avance bien.")
   ```

## Règles

- Cloner uniquement ta propre voix, ou une voix avec accord clair
- Vérifier la licence de chaque moteur de voix avant un usage commercial,
  certains poids sont non commerciaux, comme OmniVoice
- Aucune clé dans le code : Voicebox local n'en demande pas
- Les enregistrements t'appartiennent, effaçables sur demande
- Pour un accès depuis un autre ordinateur, HTTPS et jeton, jamais
  l'API locale exposée telle quelle sur internet

## La suite

1. [x] Client Voicebox dans ton moteur, `voicebox.py`
2. [ ] Installer Voicebox et créer ton profil de voix
3. [ ] Boucle d'appel branchée sur Voicebox, voix et dictée
4. [ ] Profil chinois et traduction parlée France-Chine
5. [ ] Comparer Kokoro, Qwen3-TTS et Chatterbox sur tes phrases packaging
