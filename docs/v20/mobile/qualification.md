# V20 · Appel et dictée dans deux profils Chromium

Deux sessions HTTPS isolées sur la boucle locale Linux, avec certificat de test temporaire, microphone synthétique et vrais modèles Whisper, Qwen3 1,7B et Kitten Pico sur CPU. Les profils Playwright reproduisent certaines caractéristiques de navigateur et d’écran. Le test ne dispose ni du système iOS ou Android ni du matériel audio des appareils.

| Profil simulé | Voix | Premier son | Visèmes distincts | Appel confirmé | Brouillon modifiable | Session révoquée |
|---|---|---:|---:|---|---|---|
| iPhone 13 | Amélie | 921 ms | 3 | Oui | Oui | Oui |
| Galaxy S24 | Théo | 870 ms | 3 | Oui | Oui | Oui |

[Journal de mesure](mesures.json) · [Test exécuté](../../../tests/browser_telephones.py) · [Recette sur les appareils physiques](../../v13/mobile.md)

Une question synthétique et une dictée par profil. Le test vérifie la présence de « Paris » dans l’historique pour la question sur la capitale française, vérifie le retour au repos après lecture et modifie le brouillon. La validation de la route audio dans le scénario est simulée. La révocation ferme ensuite l’accès. Les exports sont rejetés par les contrôles réservés aux téléphones physiques. Les visèmes sont dérivés du modèle de synthèse. Leur présence ne valide pas visuellement les mouvements de bouche des compagnons.

Les deux voix sont différentes et il n’y a qu’une mesure par profil. On ne peut pas comparer les performances des téléphones à partir de ces résultats. Bluetooth, haut-parleur, microphone, interruptions réelles, utilisation en arrière-plan, réseau du VPS et écoute humaine restent à vérifier.

## Rejouer depuis la racine du dépôt

Installer les modèles locaux du [banc V20](../qualification.md) et Chromium. Les réglages du poste ne sont pas transmis à un appareil extérieur.

```bash
TELEPHONE_MODELS=1 TELEPHONE_GALAXY=1 VOICE_QWEN_PROFILE=qwen3:1.7b \
  VOICE_LLM_THREADS=6 VOICE_DEVICE=auto-llm VOICE_V20_DIRECT=1 \
  VOICE_V17_DRAFT=1 VOICE_V17_PICO=1 python -m tests.browser_telephones
```
