# VOIX-18 · Fermeture des lèvres et reprise

Le pilote et les canaux du compagnon conservent le [contrat V7](../v7/visemes.md). Les événements publics et les personnages restent inchangés.

- Un bloc silencieux efface l’indice phonétique en cours. Si l’énergie revient sans nouveau repère, le pilote anime la bouche à partir du niveau sonore. Chaque nouveau tour repart d’une largeur neutre.
- Après `played`, un niveau retardé du même fragment ne modifie plus la pose. Entre deux fragments contigus, la dernière pose est conservée jusqu’au rendu suivant, à un silence ou à l’expiration de la mesure. Cela évite de fermer la bouche à chaque frontière de WAV. Une file locale vide signalée par `queueEmpty: true` ferme la bouche immédiatement.
- Après `silence` ou `drained`, les canaux qui reçoivent des identifiants attendent le prochain `rendered`. Une nouvelle phrase du même tour peut reprendre après un silence local. Les hôtes qui ne fournissent que le niveau sonore conservent ce mode et ne peuvent pas distinguer une ancienne mesure d’un nouveau fragment.
- Les repères acoustiques en millisecondes entières sont bornés par la durée décodée arrondie vers le bas. Le dernier repère peut finir moins d’une milliseconde avant le dernier échantillon.

Les 75 tests Node de la commande suivante ont réussi, dont cinq nouveaux contrôles sur le silence, les fragments terminés, la reprise et les durées fractionnaires.

```bash
node --test tests/sdk-{audio,client,driver,emotions,alignment}.mjs
```

Le contrôle porte sur les événements du SDK. Les phonèmes prédits restent des estimations. Une mesure de synchronisation physique nécessite une capture audio et vidéo sur le téléphone testé.
