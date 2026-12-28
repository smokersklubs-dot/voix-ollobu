# Associer un PC Windows à Ollobu

Cet agent prend en charge le modèle de dialogue local. Les clients gardent chacun la maîtrise de leur PC. Pour un appel autorisé, le serveur peut transmettre le texte et son contexte à l’ordinateur associé au compte. La capture du micro, la reconnaissance et la synthèse restent sur le serveur. Le service Ollama de l’ordinateur reste sur sa boucle locale.

## Avant de commencer

- Un PC Windows 64 bits, une session utilisateur personnelle et un pilote graphique fonctionnel.
- [Python 3.12 x64](https://www.python.org/downloads/windows/) avec son lanceur Windows. Pour vérifier, saisir `py -3.12 --version` dans un terminal.
- [Ollama pour Windows](https://docs.ollama.com/windows) installé et en cours d’exécution. Son adresse locale doit être `127.0.0.1:11434`. Ne pas ouvrir ce port sur Internet.
- L’adresse HTTPS du serveur vocal Ollobu de confiance, avec prise en charge des connexions WebSocket et de l’association d’un PC.
- Une copie complète du dépôt sur la branche contenant cet agent. Extraire entièrement le ZIP dans un dossier court, par exemple `C:\Ollobu`. Ne pas lancer un fichier isolé depuis l’archive. Si Windows ou la politique de l’entreprise refuse le script, faire vérifier et signer la copie avant exécution. Le lanceur ne modifie aucune politique.

## Vérifier sa carte et le trajet de la réponse

[Configurer le serveur et le studio](../../../docs/v15/agent-windows.md) avant l’association. Pour une mesure indépendante du serveur, après les choix **1** et **2**, arrêter l’agent et choisir **11**. Le modèle reçoit six questions publiques. Le test donne le délai du premier texte et celui de la réponse entière. Aucun secret d’association ni micro n’est nécessaire. La limite du calcul distant est de 550 ms, réseau compris en appel réel. Vérifier la vitesse de bout en bout séparément dans le studio.

## Premier essai

Ouvrir `scripts\windows\agent\Ollobu.cmd` depuis la copie du dépôt. Le menu s’exécute dans le compte courant. Ne pas l’ouvrir en tant qu’administrateur.

1. Choisir **Installer**. L’assistant crée un environnement Python local et installe les dépendances du client. L’installation ne lance pas l’agent. Elle laisse les modèles intacts.
2. Choisir **Télécharger le modèle** pour préparer `qwen3:0.6b` si nécessaire. Cette action est manuelle. Seul Ollama contacte son registre. L’agent vérifie ensuite la version du modèle prévue par le serveur. Un poids modifié ou un déchargement partiel sur CPU peut laisser la machine indisponible.
3. Dans le studio en mode appel, ouvrir **Utiliser mon PC Windows** puis **Créer un code** sur son propre compte. Choisir **Associer**. Saisir l’adresse HTTPS du service, un nom de PC court comme **Bureau** et enfin le code dans l’invite masquée. Ne jamais transmettre de clé de compte, de mot de passe ni de fichier de liaison. Le code expire rapidement et ne sert qu’une fois.
4. Choisir **Démarrer**. Laisser cette fenêtre ouverte. Dans une deuxième fenêtre, choisir **Statut**. La présence d’un processus actif sur le PC ne prouve pas qu’il traite un appel. Dans le studio, choisir **Actualiser**, vérifier le nom du PC et autoriser l’envoi du texte pour cet appel seulement. Vérifier également l’état du PC côté serveur et les compteurs d’utilisation.
5. Pour mesurer la bascule, démarrer une conversation de test autorisée puis sélectionner **Arrêter** dans le second menu. Confirmer sur le serveur que les tours suivants empruntent le CPU. Remettre ensuite l’agent en marche. La latence dépend aussi du réseau et de la charge GPU.

## Arrêter ou retirer un appareil

- **Arrêter** demande à l’agent de cette session de se déconnecter. Le raccourci facultatif de connexion reste configuré. Le logiciel ne ferme aucun autre processus Python ni Ollama.
- **Activer le démarrage** crée un raccourci dans le dossier de démarrage de l’utilisateur. Le lancement discret prend effet à l’ouverture de session suivante. Pour lancer le programme immédiatement, utiliser **Démarrer**. **Désactiver le démarrage** retire uniquement ce raccourci.
- **Dissocier** coupe le démarrage automatique, arrête l’agent et retire le lien local. Si le serveur était inaccessible, révoquer aussi l’appareil côté serveur. Un PC perdu se révoque depuis le compte.
- **Désinstaller** dissocie le PC puis retire le sous-dossier `Runtime` de `%LOCALAPPDATA%\Ollobu\VoiceAgent`. L’archive, Python, Ollama et ses modèles restent disponibles. Ne pas stocker de fichiers personnels dans `Runtime`. Pour changer de version, désinstaller puis installer la nouvelle copie vérifiée. Aucune mise à jour automatique.

## Terminal et contrôle technique

Depuis la racine du dépôt, ces commandes correspondent aux actions du menu. Exécuter uniquement celle qui convient. Remplacer l’adresse d’exemple. Pour une installation sans lanceur Python, donner à `-PythonExe` le chemin absolu de Python 3.12.

```powershell
$agent = '.\scripts\windows\agent\Ollobu.ps1'
& $agent -Action Install
& $agent -Action Model
& $agent -Action Benchmark
& $agent -Action Pair -Server 'https://voix.example.org' -Device 'Bureau'
& $agent -Action Run
& $agent -Action Status
& $agent -Action Stop
& $agent -Action EnableStartup
& $agent -Action DisableStartup
& $agent -Action Unpair
& $agent -Action Uninstall
```

Le [test Windows](../../../tests/pc-win.ps1) crée un profil temporaire. Il installe un environnement réel et appelle la CLI sans association. Une coroutine locale de test vérifie ensuite le raccourci, l’exclusion d’une deuxième instance et l’arrêt propre. Aucune donnée client, connexion à un serveur vocal ou inférence GPU n’est requise. Une qualification complète exige un appel avec le vrai pilote et le modèle chargé.
