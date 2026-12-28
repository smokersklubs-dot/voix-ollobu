# Voix Ollobu — le moteur vocal de Bernard

Le moteur vocal personnel de Bernard, pour son outil généraliste et son
travail en packaging personnalisé entre la France et la Chine.

```
Bernard parle
    |
Micro et détection de parole
    |
Oreilles : Whisper (français et chinois)
    |
Cerveau : modèle IA
    |
Découpage en phrases : parler dès la première phrase
    |
Voix : Piper, Kokoro ou service neuronal
    |
Bernard entend, et peut interrompre en parlant
```

La formule : **oreilles + cerveau + voix + faible latence = conversation**.

## Ce qui est dedans

- `moteur_vocal.py` : chef d'orchestre vocal testé — découpage en
  phrases, profils de voix France et Chine, cache audio, détection de
  parole, interruption, journal de latence
- `serveur_vocal.py` : petite API HTTP pour brancher l'outil de Bernard
  sur le moteur, avec jeton secret hors du code
- `appel_vocal.py` : boucle d'appel complète — écouter, comprendre,
  répondre, parler, être interrompu — avec simulation sans micro,
  clients Whisper et voix locale, historique et latences
- `docker-compose.vocal.yml` : oreilles Whisper et voix Piper en local,
  dans le même esprit que la pile vocale de `grok-sklubs`
- `GUIDE_MOTEUR_VOCAL.md` : le guide complet, les 7 pièces, les trois
  chemins de voix, le clonage de sa propre voix, la feuille de route
- `voicebox.py` et `INTEGRATION_VOICEBOX.md` : brancher Voicebox,
  studio vocal open source local, comme voix et oreilles du moteur
- `dictee.py` : vocal vers texte, dictée, transcription nettoyée, notes
- `compagnon.py` : appel vocal avec le compagnon, ton bot généraliste
- `clients.py` et `ARCHITECTURE_CLIENTS.md` : moteur interne sur
  serveur, pour tous les clients, espaces isolés, jetons révocables
- `langues.py`, `qualite.py`, `INTEGRATION_OLLOBU.md` : toutes les
  langues, contrôles qualité, contrat d'intégration application Ollobu
- `apprentissage.py` et `APPRENTISSAGE.md` : auto-amélioration pointue,
  observations, corrections, propositions validées par Bernard
- `vocabulaire.py` : vocabulaire packaging France-Chine branché aux
  oreilles Whisper et aux prononciations de la voix, niveau 2
- `reglage_fin.py` et `NIVEAU3_REGLAGE_FIN.md` : niveau 3 préparé,
  phrases validées par langue, mesures avant/après, retour arrière
- `voix_client.py` et `NIVEAU4_VOIX_CLIENT.md` : niveau 4 préparé,
  voix du client consentie, versions mesurées, révocation complète
- `cerveau_local.py` et `CHOIX_MODELE_IA.md` : modèle IA local,
  confidentialité d'abord, dizaines de clients, fiche de poste
- `comptes.py` : plans, quotas mensuels dictée/appel, usage par
  client isolé, export facturation prêt (aucun paiement branché),
  journal d'audit sans secret
- `consentements.py` : consentements voix/dictée/appel/apprentissage
  versionnés, révocables, exportables, suppression complète bornée
- `phrases_test.py` : 90 phrases de test réelles, 6 par langue pour
  les 15 langues prêtes, contrôles d'écriture et notation
- `latence.py` : harnais de mesure oreilles/cerveau/voix/serveur,
  simulation intégrée, `--reel` à lancer sur le serveur CPU
- `client_micro.js` et `INTEGRATION_MICRO.md` : micro navigateur,
  push-to-talk et mains-libres, indicateur d'écoute obligatoire
- `GUIDE_DEPLOIEMENT_CPU_HTTPS.md` : déploiement serveur CPU 16 Go,
  pare-feu, Caddy HTTPS, sauvegarde, retour arrière
- `serveur_vocal.py` branché clients : jeton personnel par client,
  quotas comptés, consentements vérifiés, audio transcrit par
  Whisper si `WHISPER_URL` est défini
- tests : `test_moteur_vocal.py`, `test_comptes_consentements.py`,
  `test_latence_phrases.py`, `test_client_micro.py`,
  `test_serveur_ollobu.py`

## Essayer

```bash
python3 test_moteur_vocal.py
python3 test_serveur_ollobu.py
python3 latence.py --simulation
python3 appel_vocal.py
python3 -c "from moteur_vocal import MoteurVocal; print(MoteurVocal().etat())"
```

Serveur vocal, jeton hors du code :

```bash
VOIX_JETON=un-long-secret python3 serveur_vocal.py
```

Oreilles et voix locales :

```bash
docker compose -f docker-compose.vocal.yml up -d
```

Puis définir hors du code :

```bash
VOICE_STT_URL=http://localhost:8080
VOICE_TTS_URL=http://localhost:5000
```

Ou le service neuronal très naturel, clé hors du code et hors du chat :

```bash
VOIX_API_CLE=...
VOIX_NOM=...
```

## Règles

- Aucune clé, aucun secret dans le code, la mémoire ou les journaux
- Ne jamais faire dire de secrets à la voix
- Cloner uniquement sa propre voix, ou une voix avec accord clair
- Les enregistrements appartiennent à Bernard, effaçables sur demande
- Indiquer clairement quand le micro écoute
