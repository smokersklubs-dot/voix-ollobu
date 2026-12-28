# Vérifier l’adaptateur mobile d’Ollobu

Le client TypeScript `ServerCall` d’Ollobu conserve le contrôle de l’appel et du port audio natif. Le test [de compatibilité mobile](../../tests/ollobu-mobile.mjs) charge ce client dans une copie locale de confiance et le relie à `engine.session.Session`. Le moteur ne crée aucun second flux micro. Le dépôt ne contient pas les sources privées de l’application.

## Essai du 28 décembre 2026

[Résultats du banc](server-call.json). Les modules de l’application ont été lus à la même révision, puis contrôlés par leur empreinte Git. Le banc admet désormais l’import de `playbackIds.ts`, utilisé pour distinguer les identifiants de lecture natifs de ceux du serveur.

1. Un signal anglais Flite synthétique a traversé le client, le VAD, Whisper tiny local et la synthèse Flite. Le client a attendu le reçu de capture avant de signaler l’écoute. Sur deux tours, le test a reçu 16 blocs WAV, coupé le premier puis reçu 15 acquittements. La notification tardive du bloc coupé n’a libéré aucun crédit de lecture. Le port simulé n’a produit aucune preuve de rendu physique.
2. Le test de positions injecte des notifications natives contrôlées. La bouche s’ouvre puis s’arrondit, ignore une position plus ancienne et revient au repos après interruption. Le nouvel identifiant de lecture est distinct. Seul le bloc confirmé est acquitté. Une erreur de lecture simulée coupe la capture et ferme le transport sans déclarer le dernier son joué.

Le canal entre les deux processus, la sortie native, les positions de lecture et les erreurs sont simulés. Le test ne lance pas l’application iOS ou Android. Les essais [Web sur deux profils](../v13/mobile.md) restent complémentaires.

## Reproduire sur la copie locale

Avec Node 24, l’environnement Python du projet, FFmpeg avec Flite et un service d’inférence privé déjà lancé sur la boucle locale avec `WHISPER_FILE=ggml-tiny.bin`, exécuter depuis la racine du moteur. Adapter le chemin et le port.

```sh
OLLOBU_CHECKOUT=/chemin/application OLLOBU_REV=worktree \
OLLOBU_TEST_STT_URL=http://127.0.0.1:8766 \
node --test --test-name-pattern=ServerCall tests/ollobu-mobile.mjs
```

Le mode `worktree` exécute les fichiers présents dans la copie locale, y compris les modifications non validées. Utiliser uniquement une copie vérifiée. Le champ `blob` identifie le fichier effectivement chargé. Sans le chemin de l’application, les tests externes sont ignorés. Sans l’URL, le test remplace la transcription par une réponse déterministe.
