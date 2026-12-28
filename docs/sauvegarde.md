# Sauvegarde et restauration des préférences vocales

Le fichier de sauvegarde contient uniquement le compte, le compagnon et les paramètres de langue, voix, style et vitesse. Les données d’authentification, les modèles, les tours de parole et l’audio restent hors de cette copie. L’outil nécessite Python et un volume local POSIX autorisant les liens physiques. Pour Windows, l’exécuter côté service dans le conteneur Linux ou sur un volume Linux privé.

## Sauvegarder

Depuis la racine du dépôt, sur le serveur qui détient la base, choisir un emplacement neuf dans un répertoire privé hors Git. Le chemin source doit correspondre à la variable `VOICE_DB` du service. L’exemple vise la base par défaut.

```bash
umask 077
python -m scripts.backup backup data/voices.db "$HOME/voix-archives/prefs-001.db"
```

La commande ouvre une transaction SQLite en lecture seule, y compris si la base utilise le journal WAL. Elle vérifie l’intégrité, le schéma et les champs attendus. Elle reconstruit uniquement les lignes actives dans une nouvelle base de mode `0600`, vérifie l’intégrité et le nombre de lignes puis publie le fichier sans écrasement. Une erreur laisse la destination absente ou intacte. La commande affiche un compte de lignes sans identifiants.

Le mode `0600` limite les accès au propriétaire. Les données restent en clair dans SQLite. Conserver les archives sur un volume chiffré, avec les accès et la durée de rétention adaptés au service. Les copies doivent rester séparées du compte de service exposé au réseau.

## Restaurer et respecter les suppressions

`DELETE /v1/me` supprime les préférences actives du compte. Il ne réécrit pas les archives déjà créées. Après une suppression, remplacer les sauvegardes concernées par de nouvelles copies lorsque c’est possible. En cas de restauration depuis une archive antérieure, appliquer les retraits intervenus depuis sa création. Le registre de retraits doit être conservé séparément et protégé comme une donnée privée. Le service ne crée pas ce registre automatiquement.

1. Arrêter les écritures et conserver la base active jusqu’à validation de la restauration. Utiliser uniquement une archive interne de provenance vérifiée.
2. Préparer le fichier privé `$HOME/voix-archives/exclusions.txt` contenant un identifiant de compte à exclure par ligne, sans commentaire. En l’absence de retrait depuis la sauvegarde, omettre l’option `--exclude-file`.
3. Exécuter la restauration vers un nom neuf. La commande refuse un chemin existant et les fichiers de journal associés.

```bash
python -m scripts.backup restore "$HOME/voix-archives/prefs-001.db" data/voix-restaurees.db \
  --exclude-file "$HOME/voix-archives/exclusions.txt"
```

4. Vérifier le nombre de préférences restaurées et la réponse `"integrity": "ok"`. Configurer `VOICE_DB=data/voix-restaurees.db` dans le même environnement de travail puis redémarrer le service. Conserver la correspondance entre comptes et clés en dehors de la sauvegarde. Contrôler les préférences de deux comptes distincts et les éventuels retraits via `GET /v1/me/{bot}`.
5. Si un contrôle échoue, arrêter le service avant de rétablir le chemin précédent. Vérifier les retraits sur cette base aussi. Supprimer les anciennes copies selon le calendrier de conservation.

Les tests `python -m unittest -v tests.test_backup` exercent une sauvegarde à chaud avec WAL, la relecture via le service, une exclusion après suppression, une destination occupée et le rejet d’une base endommagée ou de schéma inconnu. L’intégrité SQLite ne certifie pas la provenance d’une archive.

## Carnets V5

La copie logique des préférences exclut la base jointe `<VOICE_DB>.learning.db`, ses décisions et ses réglages détaillés par langue. Ne pas copier un ancien carnet à côté d’une base restaurée. Utiliser une destination neuve et vérifier aussi l’absence de son fichier annexe. Repartir avec l’accord du compte concerné. Sur un volume de production, prévoir la protection et la suppression du fichier annexe et de toute copie système éventuelle. La suppression d’un compte via `DELETE /v1/me` porte sur les deux bases actives.
