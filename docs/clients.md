# Un bot vocal pour les clients d’une application

Le scénario de référence est une demande de suivi de commande. Deux personnes posent la même question au même bot. Chacune entend le statut issu de sa propre ligne dans la base. Le serveur fixe le compte, jamais la phrase prononcée. Une personne peut couper la réponse, passer en dictée ou quitter l’appel.

## Deux façons de raccorder le moteur

**Ollobu possède déjà un agent.** Conserver son unique socket, sa gestion de l’identité, ses approbations et ses agents. Raccorder Whisper et Kokoro au serveur existant comme indiqué dans le [guide Ollobu](integration.md). L’essai ci-dessous ne modifie aucun fichier d’Ollobu.

**Pour une application qui n’a pas encore de circuit vocal**, le serveur peut fournir un adaptateur de consultation au moteur V3. [VoiceHost](../engine/host.py) est une interface Python, pas une API ouverte aux navigateurs. L’implémentation [OrderDesk](../examples/orders.py) n’autorise que deux comptes fictifs sur le bot `support`. Elle répond à un petit ensemble de questions en français, anglais et mandarin. Les autres formulations reçoivent une aide fixe. La table SQLite est en mémoire, en lecture seule après initialisation.

```mermaid
sequenceDiagram
    participant App as Client
    participant Serveur as Serveur de l’application
    participant Voix as Voix-Ollobu
    participant Donnees as Adaptateur autorisé
    App->>Serveur: Session, compagnon, consentement et mode
    Serveur->>Voix: Émettre un ticket pour le compte authentifié
    Voix-->>Serveur: Ticket à usage unique
    Serveur-->>App: Ticket seul
    App->>Voix: Ouverture du socket et trames PCM
    Voix-->>App: Réception audio confirmée
    Voix->>Donnees: Tour final avec identité du serveur
    Donnees-->>Voix: Réponse courte issue de la lecture
    Voix-->>App: Texte et WAV du tour actif
    App-->>Voix: Rendu puis fin de chaque fragment
```

Le serveur propriétaire doit vérifier la session et les droits sur le compagnon puis choisir une clé par identité isolée. Avec les clés statiques du banc, une identité ne doit jamais couvrir plusieurs clients. Le connecteur exige un mode dans le ticket. Le SDK transmet un nouveau ticket à chaque reconnexion via `getTicket`. Interdire l’accès public à l’émission des tickets de service, aux préférences et au service d’inférence. L’adaptateur d’exemple ne fournit ni annuaire d’utilisateurs ni passerelle d’authentification publique.

`allows` effectue une vérification locale rapide. Le service vérifie notamment l’accès à l’émission, à la connexion, sur les trames et avant de transmettre le résultat. Renouveler la vérification à la source des données. Une révocation doit aussi fermer immédiatement le transport dans la passerelle du produit, car le lecteur peut déjà contenir des fragments. Le bot n’a aucun moyen de retirer un son entendu.

`read` reçoit un `FinalTurn` immuable avec compte, compagnon, appel, numéro de tour, langue et transcription finale. Seul un appel ordinaire y passe. Les hypothèses, les brouillons, la préécoute et les commandes locales en sont exclus. L’audio direct est refusé avec un hôte. Une réponse vide, trop longue ou arrivée après l’échéance de huit secondes ne déclenche aucun repli sur le modèle de dialogue. Les anciens résultats restent exclus après une coupure. Une réponse valide est synthétisée par le même lecteur que les autres réponses du studio. Les adaptateurs installés sont du code de confiance. Restreindre également leurs identifiants en lecture seule au niveau de la base ou de l’API.

## Refaire l’essai sur Linux

Utiliser l’[installation locale](../README.md#installation-locale-vérifiable-sans-docker), les modèles contrôlés et le port 8766 libre. Le script démarre et ferme son propre service de modèles. Le fichier de sortie doit être neuf. Pour utiliser un navigateur déjà présent, définir `CHROMIUM_PATH`.

```sh
python -m pip install playwright==1.62.0
python -m playwright install chromium
python -W error -m scripts.qualify_host --browser --rounds 3 --out /tmp/voix-commandes.json
```

Le [script](../scripts/qualify_host.py) crée des identifiants aléatoires et une base jetable, génère la question avec Kokoro et envoie du PCM à Whisper. Il teste d’abord deux sockets Python qui acquittent le flux sans lecture. L’option navigateur ajoute des [contextes Chromium isolés](../tests/browser_host.py), avec des pistes synthétiques jouées en temps réel, des tickets individuels et le SDK Web Audio. Aucun accès au microphone physique. Chaque paire attend que les deux pages soient prêtes. Les séries alternent essai individuel puis paire et ordre inverse.

## Mesures du 27 décembre 2026

[Relevé JSON](v3/host.json) sur CPU partagé, trois fils par moteur, modèles locaux préchargés, Chromium 158.0.8127.0 sans interface graphique. Même question « Où est ma commande ? » sur les neuf appels navigateur. Trois passages individuels du compte alpha, trois paires alpha et bêta sur deux sessions simultanées. Les réponses affichées et les fins de rendu sont correctes pour les neuf appels. Alpha obtient « Votre commande est prête. » et bêta « Votre commande est en route. » Le test compare les textes et contrôle les événements audio. Il ne retranscrit pas le signal de sortie.

| Médiane des délais observés | Un client, 3 tours | Deux clients, 6 tours |
|---|---:|---:|
| Fin de tour détectée → transcription finale | 602 ms | 1 542 ms |
| Fin de tour détectée → texte de réponse | 602 ms | 1 542,5 ms |
| Fin de tour détectée → premier signal dans le graphe audio | 1 389 ms | 2 586,5 ms |
| Étendue du délai au premier signal | 1 079 à 2 259 ms | 1 812 à 3 272 ms |
| Dernière trame active → premier signal | 2 120 ms | 3 291,5 ms |
| Fin de tour détectée → fin de rendu confirmée | 2 793 ms | 3 994,5 ms |

Les temps du navigateur utilisent la même horloge locale de réception des événements. Le dernier niveau d’entrée retenu dépasse 0,015 RMS. Le signal est le premier échantillon d’au moins un pas PCM16 détecté dans le graphe par l’AudioWorklet. Les deux premières lignes sont cumulées depuis la décision du détecteur, sans addition. Les crédits du premier essai Python ne sont pas inclus dans le tableau.

Le surcoût médian atteint environ 1,20 s par tour pour le premier signal sur les deux comptes réunis. Sur alpha seul, à réponse identique, la médiane passe de 1 389 à 2 351 ms en présence de bêta. Examiner d’abord l’attente dans la file de transcription, puis la première synthèse. Le faible nombre de tours, les réponses de longueur différente et la charge du serveur limitent les conclusions. La base fournit directement le texte. Les mesures de dialogue libre avec Qwen figurent dans [le rapport V3](qualification-v3.md). Le protocole ne mesure ni écoute acoustique ni réseau mobile ni conversations réelles de clients.

## Étendre à une action

La première extension proposée est « prépare une demande de modification de livraison ». L’hôte crée un brouillon non envoyé et en affiche les changements. Il rattache l’approbation au compte, au bot, à la ressource, aux paramètres exacts et à une échéance. Toute correction invalide l’accord précédent. Exiger une décision explicite dans l’interface authentifiée pour l’envoi ou un coût. Utiliser une clé d’idempotence serveur et relire le reçu du fournisseur avant d’annoncer un succès. Après une coupure, consulter le statut au lieu de recommencer l’action. Couper la voix ne révoque pas une commande déjà exécutée.

Ces écritures et appels téléphoniques externes ne sont pas activés. Les tests de rejet, de révocation et d’annulation se trouvent dans [test_host.py](../tests/test_host.py). Le [plan produit](outils.md) décrit les étapes suivantes.
