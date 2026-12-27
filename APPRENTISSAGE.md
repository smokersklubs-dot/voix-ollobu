# Auto-amélioration et apprentissage pointu

Exigence de Bernard, 28 décembre 2026 : coder tout l'outil vocal
Ollobu et le faire s'auto-améliorer avec un apprentissage pointu.

## La boucle d'apprentissage

```
Usage réel des clients
  appel, dictée, corrections, satisfaction, latence
              |
              v
        Observer, par client et par langue
              |
              v
        Proposer des améliorations, avec preuves
              |
              v
        Bernard valide ou refuse
              |
              v
        Appliquer, mesurer avant et après, retour arrière si pire
```

## Ce que le moteur apprend

- **Corrections de transcription** : « du pont » devient « Dupont »
- **Vocabulaire métier** : dorure, pelliculage, grammage, contrecollage,
  et les équivalents chinois, pour mieux entendre et mieux dire
- **Prononciations** : noms de clients, marques, villes, produits
- **Langues à renforcer** : retours négatifs par langue, phrases de test
- **Latence** : tours lents repérés, optimisation proposée
- **Préférences par client** : langue, voix, vitesse, style de réponse

## Ce que le moteur n'apprend jamais tout seul

- Les règles de partage et de confidentialité
- Les prix, marges, coûts internes
- Les secrets, mots de passe, clés
- Les données d'un client pour en servir un autre
- Aucune modification sensible sans validation de Bernard

## Isolation et anonymat

- Chaque client apprend dans son espace isolé
- L'apprentissage commun ne retient que des statistiques anonymes :
  nombre de corrections par langue, latence moyenne, satisfaction
- Jamais le contenu d'un client dans l'espace d'un autre
- Enregistrements et observations effaçables sur demande

## Apprentissage pointu, par niveau

1. **Niveau 1, fait** : observations, corrections, vocabulaire,
   propositions avec preuves, validation humaine, rapport
2. **Niveau 2** : vocabulaire envoyé aux oreilles Whisper avant
   transcription, prononciations envoyées à la voix Voicebox
3. **Niveau 3** : réglage fin des modèles sur les phrases réelles
   validées, par langue, avec tests avant mise en production
4. **Niveau 4** : voix du client améliorée avec ses enregistrements
   consentis, qualité mesurée à chaque version

Chaque niveau suit la même règle : proposer, valider, appliquer,
mesurer, et revenir en arrière si c'est pire.
