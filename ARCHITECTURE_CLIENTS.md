# Architecture interne, pour tous les clients

Décision de Bernard, 28 décembre 2026 : le moteur vocal est interne
au produit. Il ne tourne pas sur son ordinateur. Il tourne sur un
serveur et sert tous les clients, chacun avec son espace isolé.

## Le schéma

```
Clients, téléphone, web, application
  client A        client B        client C
     |               |               |
     +------- HTTPS, compte et jeton par client -------+
                             |
                    Serveur interne Ollobu
              comptes, isolation, mémoire, journal
                             |
          +------------------+------------------+
          |                  |                  |
     Oreilles Whisper   Cerveau modèle IA   Voix Voicebox
     vocal vers texte   compagnon           texte vers vocal
```

## Les règles multi-clients

- Un compte par client, un jeton par client, révocable
- Isolation totale : voix, dictées, mémoire et commandes séparées
- Un client ne voit jamais les données d'un autre
- Journal d'activité par client, qui a fait quoi et quand
- Limites par client : minutes de voix, appels, stockage
- Consentement clair pour le micro, les enregistrements et le clonage
- Enregistrements effaçables sur demande, durée de conservation dite
- Aucun secret dans le code, les journaux ou les réponses

## Ce que ça change par rapport au local

| | Sur ton ordinateur | Serveur interne, tous les clients |
|---|---|---|
| Qui l'utilise | toi seul | tous tes clients |
| Disponibilité | quand ton ordinateur est allumé | jour et nuit |
| Voix et oreilles | Voicebox local | Voicebox ou moteurs sur le serveur |
| Coût | gratuit | serveur, et GPU si beaucoup de voix |
| Données | chez toi | hébergées, à protéger et annoncer |
| Licence Voicebox MIT | libre | libre aussi en produit |
| Licence VoiceStudio AGPL | libre en personnel | attention, obligation possible |

C'est aussi pour ça que Voicebox en MIT est le bon premier choix :
en produit pour des clients, sa licence reste simple.

## Les étapes pour y arriver

1. [x] Moteur vocal, boucle d'appel, dictée, compagnon
2. [x] Branchement Voicebox
3. [x] Registre clients, jetons, isolation, révocation, `clients.py`
4. [ ] Hébergement serveur avec HTTPS, domaine, sauvegardes
5. [ ] Voicebox et Whisper sur le serveur, GPU selon le volume
6. [ ] Vrai modèle IA comme cerveau du compagnon, clé hors du code
7. [ ] Application client, téléphone et web, micro et appel
8. [ ] Comptes, abonnements, limites, journal, support
9. [ ] Mentions légales, consentements, conservation des enregistrements

## Le choix qui reste à Bernard

Où héberger le serveur, et avec quel budget mensuel. Le code est prêt
à y aller, l'hébergement est une décision et un compte à ouvrir.
