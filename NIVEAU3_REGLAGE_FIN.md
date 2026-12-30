# Niveau 3 : réglage fin par langue

> **État V5** — Le registre de phrases est un prototype hors ligne avec données synthétiques. Aucun entraînement ni déploiement. La provenance et l’anonymisation des données exigent un contrôle indépendant.

Préparé le 28 décembre 2026. Le niveau 3 rend les oreilles et la voix
encore plus pointues, langue par langue, à partir des phrases réelles
validées. Il se prépare maintenant, il s'exécute sur le serveur quand
le volume de phrases validées le justifie.

## Le chemin, sans risque

1. **Collecter** les phrases réelles, par langue, avec accord clair
   du client et anonymisation. Sans accord, rien n'est collecté.
2. **Séparer** entraînement et test. Les phrases de test ne servent
   jamais à entraîner, sinon la mesure ment.
3. **Mesurer avant** : taux d'erreur de mots, satisfaction, latence,
   sur les phrases de test de la langue.
4. **Régler finement** le modèle de la langue sur le serveur,
   oreilles Whisper et voix Voicebox, avec le vocabulaire packaging.
5. **Mesurer après**, sur les mêmes phrases de test.
6. **Décider** : mise en production seulement si aucune mesure ne se
   dégrade et au moins une s'améliore. Sinon, retour arrière.

## Seuils conseillés

- Minimum 200 phrases validées par langue avant un premier réglage
- Français et chinois d'abord, ce sont tes langues de travail
- Puis chaque langue selon le nombre de clients qui la parlent
- Un réglage par langue, jamais un mélange qui dégrade les autres

## Garde-fous

- Accord clair et anonymisation avant toute phrase collectée
- Prix, marges, secrets et données sensibles exclus du jeu de phrases
- Isolation : les phrases d'un client n'entraînent le commun que
  anonymisées et avec accord
- Journal complet : quelle version, quelles phrases, quelles mesures
- Retour arrière en un geste vers la version précédente du modèle

## Ce qui est prêt

- [x] Jeu de phrases par langue, accord obligatoire, anonymisation
- [x] Séparation entraînement et test, reproductible
- [x] Taux d'erreur de mots, mesure avant et après
- [x] Décision de mise en production automatique et prudente
- [x] Plan par langue avec minimum conseillé et manque restant
- [ ] Collecte réelle sur le serveur, avec consentements clients
- [ ] Réglage fin Whisper et Voicebox sur GPU, par langue
- [ ] Mise en production progressive, une langue à la fois
