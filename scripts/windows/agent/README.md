# Ollobu · installer l’agent Windows V19

Chaque client peut associer un PC à son compte. Le serveur conserve l’appel quand ce PC est éteint. Le dialogue peut passer par Ollama si le modèle tient entièrement dans la mémoire graphique. Le module audio facultatif peut fonctionner sans Ollama.

## Vérifier le GPU sans associer de compte

Avec un agent déjà installé à partir de la V16, ouvrir [Ollobu.cmd](Ollobu.cmd) dans le dossier extrait de la V19. Si l’agent tourne, l’arrêter avec **6** entre deux appels. Utiliser **18** pour tester les modèles déjà présents dans Ollama et conserver le JSON local. Le diagnostic utilise les mêmes neuf demandes de texte que le choix **16**. Le [guide de lecture](../../../docs/v19/pc.md) explique le contrôle hors ligne et les résultats incomplets.

## Ouvrir l’assistant

1. Extraire entièrement le ZIP de la V19 dans un dossier court, par exemple `C:\Ollobu`. Utiliser une session Windows personnelle, sans élévation de privilèges. Si la politique Windows bloque le script, faire contrôler et signer la copie. Le lanceur conserve les protections du poste.
2. Double-cliquer sur [Install-Ollobu.cmd](../../../Install-Ollobu.cmd) à la racine. Le formulaire vérifie la présence de [Python 3.12 x64](https://www.python.org/downloads/windows/) et d’[Ollama pour Windows](https://docs.ollama.com/windows). Il indique le constructeur graphique détecté, la mémoire vive et, si le pilote NVIDIA le permet, la mémoire vidéo totale de la plus grande carte. Ces informations restent sur le PC. Si Python manque, installer la version 3.12 x64 avec son lanceur classique puis rouvrir l’assistant.
3. Choisir le modèle de dialogue. Cocher le téléchargement uniquement pour le récupérer depuis le registre Ollama. Choisir éventuellement un mode audio dans le second menu. Sans ces options, l’assistant installe seulement le client et ses dépendances Python par PyPI.
4. Si le [serveur de test est prêt](../../../docs/v15/agent-windows.md), indiquer son origine sécurisée, par exemple `https://voix.example.org`, et un nom court comme `Bureau`. Cocher le démarrage immédiat pour cet essai. Pour préparer le PC seul, laisser l’adresse vide et cette case décochée.
5. Cliquer sur **Appliquer**. Après les installations, si une adresse a été indiquée, créer un code dans le studio via **Appel → Utiliser mon PC Windows → Créer un code**. Le coller uniquement dans l’invite masquée de la console. L’invitation expire en trois minutes. Ne saisir ni clé de compte ni mot de passe.
6. Si le démarrage immédiat est choisi, laisser la console ouverte. Dans le studio, choisir **Actualiser**, vérifier le nom du PC et autoriser le traitement pour cet appel. Le traitement des extraits audio nécessite un accord supplémentaire.

Sur une V15 déjà installée, utiliser d’abord le choix **10** du menu de l’ancienne installation puis associer à nouveau le PC. L’assistant évite de remplacer silencieusement les fichiers d’un autre environnement.

## Choisir les calculs

| Option | Prérequis et portée |
| --- | --- |
| Dialogue | Ollama local sur `127.0.0.1:11434`, avec `OLLAMA_NO_CLOUD=1` dans son environnement et redémarrage après modification. Garder ce port fermé aux connexions externes. Le choix de modèle est local au PC. |
| Qwen3 | Commencer par `qwen3:0.6b`. Essayer `qwen3:1.7b` et `qwen3:4b-instruct` séparément sur le matériel du client. L’état réel de la mémoire, les autres applications et la latence réseau déterminent le modèle utilisable. |
| Audio désactivé | Réglage initial. La transcription et la synthèse restent sur le serveur. |
| Audio CPU | Whisper sur le processeur du PC et synthèse Kokoro. Le serveur de test doit activer `VOICE_PC_AGENT=1` et `VOICE_PC_AUDIO=1`. |
| Audio CUDA | Option du formulaire sur les cartes NVIDIA détectées. Accélération de la synthèse avec CUDA 12 et cuDNN 9 installés séparément. Whisper reste sur le CPU du PC. En cas d’indisponibilité, vérifier le repli affiché par le studio. |

Le pack audio télécharge environ 269 Mo de modèles, auxquels s’ajoutent les dépendances. Prévoir à titre indicatif 2 Go d’espace libre pour le mode CPU ou 3 Go pour CUDA, hors pilotes et modèles Ollama. Le pilote audio cible le français et l’anglais, avec les voix `ff_siwis` et `af_heart`. Le serveur traite les autres configurations. Le nom de la carte détectée ne prouve ni l’usage du GPU ni le respect du délai de 800 ms.

## Revenir au menu

Ouvrir [Ollobu.cmd](Ollobu.cmd) dans `scripts\windows\agent`. Le choix **6** arrête cet agent uniquement. L’arrêter avant une nouvelle configuration, une installation audio ou une comparaison. Les fichiers de calcul restent dans `%LOCALAPPDATA%\Ollobu\VoiceAgent\Runtime`. L’association est protégée par DPAPI dans le profil Windows.

| Choix | Action |
| --- | --- |
| 1 à 3 | Installer, télécharger un modèle Ollama au choix, associer le compte |
| 4 à 6 | Démarrer maintenant, vérifier le statut, arrêter |
| 7 et 8 | Ajouter ou retirer le raccourci de démarrage à l’ouverture de session |
| 9 | Dissocier le PC et retirer le démarrage automatique |
| 10 | Dissocier et désinstaller le dossier Runtime, y compris les modèles audio locaux. L’archive, Python, Ollama et les modèles Ollama restent disponibles |
| 11 | Mesurer le modèle sélectionné avec six questions publiques, sans compte ni micro |
| 12 et 13 | Rouvrir le formulaire, consulter le diagnostic matériel local |
| 14 et 15 | Télécharger et installer le module audio CPU ou CUDA, puis l’activer avec le choix 17 |
| 16 | Comparer les modèles présents sur neuf questions de contrôle en français, anglais et chinois |
| 17 | Enregistrer le modèle et l’autorisation audio locale, même avant l’association |
| 18 | Exporter le diagnostic GPU local et les temps de calcul du texte |

Après une dissociation hors connexion ou la perte du PC, utiliser **Révoquer ce PC** côté serveur. Les choix 11 et 16 mesurent le modèle sur le poste. Pour vérifier le dialogue complet, comparer plusieurs tours identiques avec l’agent prêt, arrêté puis redémarré. Vérifier la réponse, sa provenance et le délai du premier rendu dans le studio.

## Utilisation PowerShell

Exécuter séparément les commandes souhaitées depuis la racine du dépôt. Les commandes de téléchargement sont facultatives. En l’absence du lanceur Python, `-PythonExe` accepte un chemin absolu vers Python 3.12 x64 avec les actions `Install`, `Diagnose` et `Setup`.

```powershell
$agent = '.\scripts\windows\agent\Ollobu.ps1'
& $agent -Action Diagnose
& $agent -Action Setup
```

Pour piloter les étapes séparément sur un nouveau poste, choisir par exemple le mode CPU pour le module audio.

```powershell
& $agent -Action Install
& $agent -Action Model -Model 'qwen3:1.7b'
& $agent -Action AudioCPU
& $agent -Action Configure -Model 'qwen3:1.7b' -Audio on
& $agent -Action Compare
& $agent -Action Pair -Server 'https://voix.example.org' -Device 'Bureau'
& $agent -Action Run
```

Exemple de retour à la configuration de base après arrêt de l’agent, sans supprimer l’association.

```powershell
& $agent -Action Stop
& $agent -Action Configure -Model 'qwen3:0.6b' -Audio off
```

Le [test Windows](../../../tests/pc-win.ps1) crée un profil temporaire. Il construit les contrôles Windows Forms hors écran avec deux configurations simulées et vérifie le diagnostic local, l’installation du client, les préférences et la protection DPAPI. Des doublures locales contrôlent les arguments d’installation audio, le démarrage et l’arrêt. Cette recette ne télécharge aucun poids et ne certifie pas le pilote GPU du client.
