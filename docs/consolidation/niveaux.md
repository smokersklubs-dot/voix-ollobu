# VOIX-15 · Changer de voix sans grand écart de volume

Les 15 voix françaises [KittenTTS 2](../kitten-fr.md) ont lu cinq phrases chacune sur CPU. Les trois premières déterminent le gain de chaque profil. Les deux autres vérifient son effet sur des phrases inédites pour ce réglage.

| Phrase de vérification | Niveaux bruts | Niveaux réglés | Écart entre voix avant → après |
| --- | ---: | ---: | ---: |
| On reprend là où tu t’es arrêté ? | −27,5 à −17,5 LUFS | −25,2 à −22,2 LUFS | 10,0 → 3,0 LU |
| Les boîtes sont prêtes pour la livraison. | −27,4 à −17,4 LUFS | −24,8 à −22,1 LUFS | 10,0 → 2,7 LU |

[Mesures des 75 paires de signaux](niveaux.json) · [Coefficients appliqués](../../engine/levels.py) · [Tests du studio](../../tests/test_kitten_levels.py)

## Méthode et limites

Chaque paire part d’une synthèse locale unique en PCM mono 16 bits, 24 kHz, à vitesse normale. Le témoin est la sortie du décodeur après la coupe des silences et sa protection de crête existante. Le second rendu applique le gain du profil sur cette même sortie. Les **3 502 515 échantillons par série** ont été conservés à l’unité et tout échantillon de valeur nulle est resté nul.

FFmpeg mesure la sonie intégrée par extrait avec son filtre `ebur128`. Les LUFS indiquent le niveau et les LU l’écart entre les voix la plus forte et la plus faible sur une même phrase. La crête vraie maximale estimée sur ces extraits est passée de −0,1 à −1,9 dBTP. La mesure porte sur des signaux numériques avant restitution physique.

La cible de −23,6 LUFS correspond à la médiane des 15 médianes de calibration. Chaque voix reçoit une correction fixe limitée à ±6 dB, par exemple +2,5 dB pour Amélie, +1,2 dB pour Théo et −5,8 dB pour Baptiste. Le gain ne s’adapte ni au mot ni au bloc. Un limiteur progressif au-dessus de −2 dBFS borne les crêtes d’échantillons à environ −1 dBFS. Une crête reconstruite entre deux échantillons peut dépasser cette limite.

À l’écoute logicielle, la différence de niveau entre Chloé et Gabriel se réduit sur la question. Le timbre grave de Théo reste distinct de celui d’Amélie sur la livraison. Cette écoute de six extraits n’établit aucune préférence d’utilisateur. Le corpus restreint ne qualifie ni la diction générale, ni les sorties Bluetooth, ni le niveau acoustique sur téléphone. Nano reste expérimental.

## Intégration et retour arrière

- Le studio applique le gain **une seule fois**, après l’intonation et le calcul des pauses. La respiration facultative conserve sa place. Les repères phonétiques suivent les mêmes échantillons. Le test HTTP sur signal contrôlé vérifie les quatre styles, le découpage des WAV et les repères avant et après correction.
- Un appel ordinaire d’Ollobu à `POST /v1/audio/speech` bénéficie du réglage côté service pour les formats WAV et PCM, y compris le PCM en flux. Le studio demande le PCM brut interne avec `X-Ollobu-Level: client-v1` et traite le niveau en sortie. Le format interne aligné et les anciens clients demandant un contour conservent le PCM sans ce gain côté service. Laisser ces en-têtes absents pour un client ordinaire.
- La variable `VOICE_KITTEN_LEVELS` vaut `1` par défaut. Pour rétablir les niveaux précédents, définir `VOICE_KITTEN_LEVELS=0` sur les deux services puis les redémarrer. Les fournisseurs de repli, les autres langues et Siwis conservent leurs traitements respectifs.

## Reproduire hors réseau

Depuis l’environnement Linux initialisé du moteur, avec les trois packs locaux et FFmpeg disponible, lancer les commandes suivantes. Le premier contrôle vérifie les fichiers déjà installés. Le script ne modifie aucun poids ni coefficient du service.

```sh
python -m scripts.kitten_fr --check --pack all
sortie="$(mktemp -d)/niveaux"
VOICE_KITTEN_FR=all VOICE_KITTEN_LEVELS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.calibrate_kitten_levels "$sortie"
python -W error -m unittest -v tests.test_kitten_levels tests.test_host_levels tests.test_alignment tests.test_kitten tests.test_expression tests.test_intonation tests.test_tts
```

Le dossier de sortie doit être neuf. Il contient les 150 WAV privés et les mesures JSON. Les coefficients mesurés et les coefficients utilisés apparaissent séparément, ce qui permet de repérer une dérive lors d’un changement de modèle. Les 50 tests ciblés ont réussi localement.
