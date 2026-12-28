# Alternatives sans GPU hébergé

Constat de Bernard, 28 décembre 2026 : pas de GPU hébergé.
Le produit doit quand même fonctionner pour des dizaines de clients,
avec la confidentialité comme priorité. Voici les alternatives,
de la plus confidentielle à la plus simple.

## Alternative 1, modèle local léger sur CPU

Un petit modèle IA multilingue tourne sur un serveur classique,
sans GPU. Plus lent qu'avec GPU, mais gratuit à l'usage et
100 % confidentiel. Adapté si les réponses restent courtes,
ce qui est le cas en appel vocal, phrase par phrase.

- Oreilles Whisper petit modèle sur CPU : déjà prévu dans grok-sklubs
- Voix Piper ou Kokoro léger sur CPU, Voicebox moteurs légers
- Cerveau petit modèle quantifié, réponses courtes
- Latence à mesurer honnêtement, objectif première phrase sous
  une à deux secondes en démarrage

## Alternative 2, GPU à l'usage, sans l'héberger

Louer la puissance GPU à la minute chez un hébergeur, seulement
quand un client parle. Pas de machine à acheter ni à maintenir.
Les données transitent chez l'hébergeur GPU, donc contrat et
région à choisir avec soin, Europe de préférence.

## Alternative 3, modèle en ligne par API, avec garde-fous

Le cerveau passe par un fournisseur en ligne, les oreilles et la
voix restent locales. Simple, rapide, qualité forte, coût à l'usage.
Garde-fous obligatoires : jamais de secrets, marges ni données
sensibles dans les demandes, anonymisation des noms quand c'est
possible, fournisseur avec engagement de non-réutilisation des données.

## Alternative 4, hybride, recommandé pour démarrer

- Oreilles et voix en local léger sur CPU, confidentiel
- Cerveau petit modèle local pour le quotidien packaging
- Modèle en ligne seulement pour les demandes difficiles,
  avec garde-fous et accord, jamais de données sensibles
- Migration vers GPU hébergé quand le volume le justifie

## La recommandation pour Ollobu

Commencer en hybride léger : serveur classique sans GPU, modèles
légers locaux, réponses courtes phrase par phrase, latence mesurée.
C'est le chemin le moins cher et le plus confidentiel pour valider
avec des dizaines de clients. Le GPU hébergé viendra quand les
revenus clients le paieront, sans changer le code : seules les
adresses des modèles changent.
