# Ancien import Windows depuis une archive privée

**Installation depuis GitHub** — Utiliser le [guide de démarrage](../README.md#première-ouverture). Le dépôt contient déjà la branche de revue. Les étapes ci-dessous documentent uniquement la restauration de l’archive d’origine sur une cible privée sans cette branche. Ne pas les lancer pour installer ou mettre à jour le studio.

L’archive de livraison contient le dossier `voix-ollobu`, un historique Git autonome et deux lanceurs. Extraire entièrement l’archive dans un dossier privé. Garder l’archive et son contenu hors des dossiers partagés.

## 1. Vérifier la visibilité dans Google Chrome

Dans `voix-ollobu\scripts\windows`, double-cliquer sur **01-ouvrir-chrome.cmd**. Le lanceur cherche Google Chrome aux emplacements usuels et ouvre les [paramètres du dépôt](https://github.com/smokersklubs-dot/voix-ollobu/settings). Il n’ouvre aucun autre navigateur et ne change aucun réglage.

Vérifier le compte **smokersklubs-dot** et le dépôt **voix-ollobu**. Si GitHub affiche déjà **Private**, conserver cet état. Sinon, dans **Danger Zone**, choisir **Change repository visibility**, puis **Make private**. Lire les avertissements de GitHub et confirmer personnellement dans Chrome. Vérifier la mention **Private** avant de continuer. Ce changement ne retire aucune copie déjà obtenue par un tiers lorsque le dépôt était public.

## 2. Importer uniquement la branche de travail

Git pour Windows et GitHub CLI doivent être installés aux emplacements usuels, avec GitHub CLI déjà connecté localement comme **smokersklubs-dot** et autorisé à administrer le dépôt et à publier le contenu de la branche. La session Chrome et les accès de GitHub CLI sont distincts. Aucune saisie de clé ni de mot de passe dans le lanceur. Ne pas lancer pendant un changement de visibilité, un transfert de dépôt ou un changement de compte.

Double-cliquer sur **02-importer.cmd**. Vérifier la somme et le commit affichés avec les valeurs de livraison disponibles par un canal fiable. La somme jointe détecte une corruption de l’archive. Elle ne prouve pas l’identité de son auteur. Si le dépôt est vide, la première branche publiée peut devenir sa branche par défaut. Le lanceur ne crée aucune branche `main`.

Si la destination et le commit correspondent, taper **IMPORTER** puis Entrée. Toute autre réponse arrête l’opération. Le script se termine en affichant le commit relu sur GitHub si la vérification réussit. Si la connexion est interrompue pendant l’envoi ou la vérification, consulter la branche sur GitHub avant de relancer. En cas de refus, lire le motif et conserver le contenu local.

## Contrôles effectués

- [importer.sh](../scripts/windows/importer.sh) utilise le Bash inclus avec Git pour Windows. Il copie uniquement `historique/voix-ollobu.bundle` dans un dossier temporaire, vérifie `historique/voix-ollobu.bundle.sha256`, puis contrôle l’intégrité Git. Le manifeste attendu contient 64 chiffres hexadécimaux minuscules, deux espaces et `voix-ollobu.bundle`. Les deux seules références admises sont `HEAD` et `refs/heads/codex/voix-locale`, au même commit.
- Le dépôt temporaire est nu, sans extraction des fichiers de travail. Aucun fichier ajouté ou modifié dans le dossier décompressé n’est intégré à la branche. Le script ne modifie aucun réglage Git permanent. Le transfert emploie la session existante de GitHub CLI. Aucune commande de connexion ou de changement de visibilité.
- Avant l’envoi puis dans le crochet Git local `pre-push`, le script vérifie le compte, le propriétaire, le nom exact, l’identifiant stable du dépôt, la visibilité privée et les droits d’administration et d’écriture. Le crochet exige une création de référence unique. Une branche existante au même commit évite tout renvoi. Toute différence arrête l’import, même si Git pourrait avancer cette branche sans conflit. Pas d’envoi forcé, de fusion, de demande de tirage ni de déclenchement de CI par le lanceur.
- Après l’opération, le script relit les droits, la visibilité et la référence distante pour les comparer à la destination et au commit attendus. La vérification GitHub et le transfert Git sont deux opérations distinctes. Un changement simultané de visibilité pendant le transfert reste possible. Si le contrôle final échoue, vérifier immédiatement la visibilité et l’état du dépôt avec le propriétaire.
- Le dossier temporaire est supprimé à la fin normale de la commande et lors des interruptions gérées. L’archive décompressée reste sur le poste. Une fermeture brutale de Windows peut laisser un dossier de travail temporaire.
- Les contrôles CI restent soumis à la configuration de la branche et du dépôt. Le lanceur ne demande aucune exécution. Avant tout lancement manuel, vérifier les quotas disponibles dans le compte propriétaire.

## Essais réalisés

```sh
python3 -m unittest -v tests.test_windows_import
```

Huit essais ont réussi sous Linux avec Git, Bash et jq. Ils utilisent une copie du script dont la cible est remplacée par un dépôt local jetable. GitHub CLI est simulé et la politique de contrôle est évaluée sur des réponses de test. Les essais couvrent la création unique, le refus des comptes ou dépôts non conformes, le changement de visibilité au dernier contrôle, le remplacement du dépôt, l’apparition concurrente d’une branche, l’annulation, la corruption et les références inattendues. La structure des deux lanceurs est contrôlée par lecture.

Les fichiers `.cmd` et les spécificités de Git pour Windows restent à éprouver sur Windows. Aucun lancement de Chrome, aucune connexion à GitHub, aucun changement de compte ou de visibilité et aucun envoi à un service distant pendant ces essais.
