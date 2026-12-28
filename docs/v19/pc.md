# V19 · Tester le dialogue sur le GPU d’un PC Windows

**Le choix 18 mesure le texte local.** Il permet de savoir si les modèles présents dans Ollama répondent depuis la mémoire graphique et s’ils terminent dans le délai de 550 ms prévu par le relais. Ce délai laisse le reste du trajet vocal à mesurer dans le studio.

## Lancer le test

1. Sur le PC à évaluer, ouvrir [Ollobu.cmd](../../scripts/windows/agent/Ollobu.cmd) dans le dossier complet de la V19. L’agent Windows V16 ou ultérieur et Ollama doivent déjà être installés. Si nécessaire, consulter la [configuration Windows](../../scripts/windows/agent/README.md).
2. Entre deux appels, arrêter l’agent avec le choix **6** s’il est actif. Laisser Ollama en marche. Le choix **13** permet de consulter séparément le diagnostic matériel.
3. Choisir **18**. Les trois profils autorisés sont examinés. Seuls les modèles locaux déjà disponibles et dont le manifeste est reconnu sont préchauffés. L’essai utilise les neuf mêmes demandes publiques que le choix **16**, trois en français, trois en anglais et trois en chinois. Aucun achat, téléchargement, appairage, envoi au VPS ni changement du modèle sélectionné. Une génération peut occuper la mémoire graphique pendant quelques minutes.
4. Dans l’Explorateur, saisir `%LOCALAPPDATA%\Ollobu\VoiceAgent`. Le nouveau fichier `gpu-*.json` reste local, y compris si aucun modèle ne passe le test. Il ne contient ni texte de conversation, ni nom de machine, ni identifiant client. Partager uniquement ce JSON si une analyse est souhaitée. Garder `link.json` privé. Supprimer le rapport manuellement pour l’effacer.
5. Pour reprendre l’usage normal, relancer l’agent avec le choix **4** s’il fonctionnait avant l’essai. Un changement de modèle reste volontaire via le choix **17**.

Dans l’Atelier, ouvrir **Performances** puis **Importer le diagnostic RTX** et sélectionner le fichier `gpu-*.json`. Le navigateur lit le rapport localement sans l’envoyer au serveur.

## Interpréter le rapport

| Champ | Sens |
|---|---|
| `status` | `unavailable` si Ollama est injoignable, `absent` si le modèle manque, `incompatible` si l’identité ou la provenance est refusée, `unconfirmed` si le préchauffage ou la résidence GPU échoue. `measured` indique une série tentée, éventuellement incomplète. |
| `manifestSha256`, `ollamaPs` | Manifeste contrôlé dans le [catalogue](../../engine/pc_ollama.py) et tailles en octets déclarées par Ollama après préchauffage. Chaque génération confirmée exige une résidence complète dans `/api/ps` avant et après le calcul. Une allocation finale différente de la référence invalide l’essai. |
| `firstTextUs`, `completeUs` | Microsecondes du début de la requête locale au premier fragment non vide, puis à la réponse complète avec le dernier contrôle de résidence. Diviser par 1 000 pour lire les millisecondes. |
| `recognizedBeforeDeadline` | Réponses complètes reconnues par le [barème](../../engine/pc_compare.py) et reçues strictement avant 550 000 µs, sur neuf tentatives. Une réponse rapide erronée ne compte pas. Une formulation juste mais inattendue peut être rejetée. |
| `confirmed`, `p95CompleteUs` | Les essais en échec restent comptés dans les tentatives. Les délais résument les générations confirmées. Avec neuf essais au plus, le P95 est le maximum observé. |

Le rapport décrit les constatations locales d’Ollama. Il ne certifie ni le modèle physique de carte utilisé, ni son taux d’activité, ni une conversation sous 800 ms. Mesurer ensuite un appel complet sur le véritable trajet PC et VPS avec microphone, reconnaissance et sortie audio. Tester le PC en service, indisponible puis reconnecté, selon le [protocole du relais](../v18/agent.md).

## Contrôle hors ligne

Depuis la racine des sources dans PowerShell, pour un agent installé, remplacer le nom de fichier par celui indiqué à la fin du test.

```powershell
$racine = Join-Path $env:LOCALAPPDATA 'Ollobu\VoiceAgent'
$python = Join-Path $racine 'Runtime\venv\Scripts\python.exe'
$rapport = Join-Path $racine 'gpu-AAAAmmjj-HHMMSS-xxxxxxxx.json'
Get-Content -Raw -Encoding ASCII -LiteralPath $rapport | & $python -E -s -m scripts.pc_report --verify
$LASTEXITCODE
```

La commande vérifie la structure, les empreintes attendues, les neuf positions et les totaux sans contacter Ollama. Elle ne prouve pas l’origine du fichier ni l’authenticité des mesures.

- Code 0 si au moins un profil termine ses neuf générations. La pertinence de ses réponses se lit séparément.
- Code 2 si aucune série complète n’a été confirmée.
- Code 1 pour un rapport invalide ou une erreur du diagnostic.

Hors Windows, avec les dépendances Python de l’agent disponibles, `python -m scripts.pc_report` écrit dans `data/`. La relecture se fait avec `python -m scripts.pc_report --verify < data/nom-du-rapport.json` sous un shell POSIX. Pour l’agent Windows, préférer le choix **18** qui vérifie qu’il est arrêté.
