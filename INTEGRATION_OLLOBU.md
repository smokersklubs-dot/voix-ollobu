# Intégration dans l'application Ollobu

Exigence de Bernard, 28 décembre 2026 : l'outil vocal s'intègre dans
son application Ollobu, il ne doit rien manquer, être optimisé pour
toutes les langues et sans défaut.

## Le contrat d'intégration

L'application Ollobu parle au moteur vocal par une API interne,
en HTTPS, avec le compte et le jeton de chaque client :

```
Application Ollobu, téléphone et web
  micro, appel, dictée, lecture à voix haute
              |
              | HTTPS, jeton client
              v
Moteur vocal Ollobu, ce dépôt
  appel, dictée, compagnon, langues, qualité, clients
              |
   +----------+-----------+
   |          |           |
 Whisper   Modèle IA   Voicebox
 oreilles  cerveau     voix
```

## Inventaire complet, rien ne manque

### Fait, codé et testé
- [x] Chef d'orchestre vocal, phrases, cache, profils France et Chine
- [x] Boucle d'appel complète, interruption, historique, latence
- [x] Vocal vers texte, dictée, transcription nettoyée, notes
- [x] Appel avec le compagnon, ton bot généraliste
- [x] Branchement Voicebox, voix locale, clonage, API compatible OpenAI
- [x] Serveur vocal protégé par jeton, routes état, plan, profils, appel, dictée
- [x] Multi-clients interne, comptes, jetons révocables, isolation totale
- [x] Registre des langues, détection, routage, repli propre
- [x] Contrôles qualité, phrases de test par langue, rapport honnête
- [x] Guides complets et tests automatiques à chaque ajout

### À brancher pour le réel
- [ ] Hébergement serveur HTTPS, domaine, sauvegardes, supervision
- [ ] Voicebox et Whisper sur le serveur, GPU selon le volume
- [ ] Vrai modèle IA comme cerveau, clé hors du code et du chat
- [ ] Micro et haut-parleur réels dans l'application Ollobu
- [ ] Mot de réveil, annulation d'écho, bruit de fond
- [ ] Comptes clients, abonnements, limites, facturation
- [ ] Consentements, conservation des enregistrements, mentions légales
- [ ] Phrases de test réelles pour chaque langue annoncée

## Toutes les langues, honnêtement

- Oreilles Whisper : détection automatique, une centaine de langues
- Voix Voicebox : 23 langues avec ses 9 moteurs
- Registre Ollobu : 28 langues suivies, 15 prêtes en voix au départ
- Chaque langue suit le même chemin : moteur branché, phrases réelles
  testées, latence mesurée, puis seulement annoncée aux clients
- Repli propre : si une voix manque, message clair, jamais de silence

## Sans défaut, la méthode

Aucun logiciel n'est parfait par promesse. Il le devient par méthode :

1. Tests automatiques à chaque changement, ils doivent tous passer
2. Phrases réelles par langue, packaging compris, avant annonce
3. Latence mesurée à chaque tour d'appel, objectif sous une seconde
4. Erreurs journalisées sans secrets, corrigées une par une
5. Isolation clients testée, un jeton ne doit jamais ouvrir un autre compte
6. Inventaire honnête à chaque version, fait, démo, manquant
7. Sauvegardes et retour arrière avant chaque mise en production

## Optimisé

- Réponse découpée en phrases, la voix commence dès la première
- Cache audio des phrases fréquentes, par client, langue et voix
- Détection de parole, on n'envoie que la voix utile aux oreilles
- Moteur choisi par langue, le plus rapide qui couvre la langue
- Limites par client pour protéger le serveur et les coûts
