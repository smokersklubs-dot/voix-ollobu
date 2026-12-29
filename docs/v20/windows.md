# Mesurer le GPU sur un PC Windows

**Le test mesure le temps que met Ollama à écrire une réponse sur ce PC.** Il utilise des questions prédéfinies en français, en anglais et en chinois. Le micro, la voix et le trajet vers le VPS restent à mesurer lors d’un appel.

## Depuis le ZIP

1. Dans l’Explorateur, choisir **Extraire tout**. Ouvrir le dossier extrait. Lancer Ollama et laisser les modèles déjà installés en place.
2. Si l’agent vocal est actif, attendre la fin de l’appel. Ouvrir [Ollobu.cmd](../../scripts/windows/agent/Ollobu.cmd) dans `scripts\windows\agent` et choisir **6** pour l’arrêter.
3. Double-cliquer sur [Diagnostic-GPU.cmd](../../Diagnostic-GPU.cmd) à la racine du dossier. C’est le même test que le choix **18** du menu de l’agent. Il n’installe rien, ne change pas le modèle choisi et n’associe aucun compte. Il peut occuper la mémoire graphique pendant quelques minutes.
4. L’Explorateur sélectionne le nouveau fichier `gpu-*.json`. Dans l’Atelier ouvert sur ce PC, choisir **Performances** puis **Importer le diagnostic RTX**. Le rapport reste sur le PC. Garder `link.json` privé.
5. Si l’agent était actif, le relancer avec le choix **4**.

## Si le test bloque

| Message ou situation | Marche à suivre |
|---|---|
| Agent introuvable | Le diagnostic nécessite une installation V16 ou ultérieure. Pour un premier poste, ouvrir [Install-Ollobu.cmd](../../Install-Ollobu.cmd) avec Python 3.12 64 bits disponible. Laisser l’adresse vide, le démarrage et le téléchargement de modèles décochés, l’audio désactivé. L’installateur a besoin d’Internet pour les dépendances Python. [Guide d’installation](../../scripts/windows/agent/README.md) |
| Script bloqué par Windows | Faire vérifier et signer la copie selon les règles du poste. Garder les protections Windows actives. |
| Bilan incomplet | Ouvrir le rapport pour distinguer l’absence de modèle, un manifeste incompatible, une indisponibilité d’Ollama ou un calcul GPU non confirmé. Libérer la mémoire graphique si nécessaire avant un nouvel essai. |
| L’Explorateur ne s’ouvre pas | Utiliser le nom exact affiché dans la fenêtre. Le dossier est `%LOCALAPPDATA%\Ollobu\VoiceAgent`. Sans nouveau rapport confirmé, éviter de reprendre un ancien fichier. |

Une série complète confirme neuf essais pour au moins un modèle. Pour juger la rapidité, contrôler le nombre de réponses reconnues sous **550 ms** dans l’Atelier. Ce seuil est réservé au texte et ne garantit pas une réponse vocale sous 800 ms. [Détail des mesures et des limites](../v19/pc.md)
