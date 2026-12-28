# Choix du modèle IA, cerveau d'Ollobu

Décisions de Bernard, 28 décembre 2026 :
- Confidentialité d'abord, modèle local
- Des dizaines de clients au démarrage
- Pas de GPU hébergé : Qwen3 8B quantifié en CPU, repli Qwen3 4B
  pour la voix si la latence est trop haute

## La recommandation

Un modèle IA open source multilingue, fort en français et en chinois,
de taille moyenne, tournant sur le serveur Ollobu avec GPU, servi par
une API locale compatible OpenAI, type Ollama ou llama.cpp.

Pourquoi ce choix pour Ollobu :
- Rien ne sort du serveur, données clients protégées
- Pas de coût par usage, le serveur est le coût principal
- Français et chinois dans le même cerveau, pour ton travail
- Même architecture que Voicebox et Whisper, tout en interne
- Le modèle se remplace sans changer le reste du code

## Le dimensionnement, dizaines de clients

- Serveur avec GPU, mémoire suffisante pour le modèle et la voix
- Plusieurs conversations en parallèle, file d'attente propre
- Limites par client, latence mesurée, objectif première phrase
  sous une seconde
- Sauvegardes, supervision, journal sans secrets
- Montée en charge par ajout de serveur, sans refaire le produit

## Le test avant mise en production

1. Phrases packaging réelles, français et chinois, clients simulés
2. Dimensions, quantités, prix et dates toujours revérifiés
3. Réponses courtes, claires, prêtes à dire à voix haute
4. Refus propre des secrets, marges et règles de partage
5. Latence mesurée en charge, dizaines de clients simulés
6. Seulement ensuite, annonce aux clients

## Ce qui est prêt

- [x] Client cerveau local, API compatible OpenAI, fiche de poste
- [x] Historique de conversation, langue du client, erreurs propres
- [x] Adresse et nom du modèle hors du code
- [ ] Serveur GPU hébergé, modèle installé et testé en phrases réelles
- [ ] Branchement du compagnon sur le cerveau local en production
- [ ] Réglage fin par langue, niveau 3, quand les phrases validées
      seront assez nombreuses
