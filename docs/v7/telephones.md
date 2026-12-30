# Tester sur ton iPhone et ton Samsung

Tu gardes les téléphones en main. Le lien ouvre le studio de test de ton ordinateur sur chaque appareil. Il ne me donne aucun accès à distance. Pour que je puisse analyser tes essais, joins ici **uniquement les deux fichiers JSON exportés**. Garde pour toi les codes, mots de passe Apple ou Google, clés du serveur et certificats.

## Sur l’ordinateur

Il faut une installation Linux du [studio local](../../README.md#installation-locale-vérifiable-sans-docker) avec ses poids, dont Kitten Pico, et une **adresse HTTPS privée dédiée au test**, déjà reconnue par les deux téléphones. Le [micro du navigateur](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) demande un contexte sécurisé. Une adresse HTTP sur le Wi-Fi ne suffit pas. Si le navigateur affiche une alerte de certificat, arrête-toi. Le lanceur ne crée ni nom de domaine ni certificat.

Depuis le dépôt, arrête le studio ordinaire pour libérer les modèles. Vérifie les fichiers installés sans téléchargement. Aucun compte de production, fichier `.env` ou `scripts.init` n’est nécessaire.

```sh
. .venv/bin/activate
python -m scripts.models --check
python -m scripts.kitten_fr --check --pack pico
```

Choisis **une** des deux commandes suivantes. Remplace les valeurs d’exemple par celles du réseau de test.

- **Même Wi-Fi privé, HTTPS sur le banc.** Le nom doit pointer vers l’adresse privée de l’ordinateur. Utilise les chemins du certificat de ce nom et de sa clé sur cet ordinateur, hors dépôt. Autorise le port 8787 seulement depuis le réseau de test.

```sh
python -m scripts.telephones --start-models \
  --origin https://voix.exemple.test:8787 --bind 192.168.1.25 \
  --cert /chemin/chaine.pem --key /chemin/cle.pem
```

- **Passerelle HTTPS privée existante.** Elle doit transmettre HTTP et les mises à niveau WebSocket vers `127.0.0.1:8787` sur le même ordinateur, conserver les en-têtes `Host` et `Origin` et désactiver la journalisation des données de test. Utilise un domaine dédié sans autre application ni service worker.

```sh
python -m scripts.telephones --start-models --origin https://voix.exemple.test
```

Le terminal affiche le lien et deux codes après le chargement. Ne publie aucun port sur Internet. Le moteur reste sur `127.0.0.1:8766`. Si le port est occupé, le démarrage échoue. Omettre `--start-models` uniquement pour un moteur local de confiance déjà chargé et configuré avec les mêmes voix et options.

## Sur les deux téléphones

1. Ouvre l’adresse affichée finissant par `/telephone` dans **Safari sur iPhone** et **Chrome sur Samsung**. Saisis le premier code sur l’un, le deuxième sur l’autre, puis touche **Associer**. Les codes ont huit chiffres et expirent au bout de cinq minutes. Associe les deux appareils avant de commencer.
2. Chaque session dure quinze minutes. Accepte le traitement du son par le banc. Choisis en français Amélie sur l’un et Théo sur l’autre. Teste les téléphones à tour de rôle pour éviter qu’ils se répondent. Utilise uniquement des phrases fictives.
3. Démarre la conversation et autorise le micro. Attends **Micro confirmé**. Demande par exemple « Pourquoi le ciel change-t-il de couleur le soir ? » Laisse finir une première réponse. Évalue le délai, la diction, l’intonation, les mouvements des lèvres et les silences. Redemande une explication plus courte. Coupe une réponse avec ta voix, puis une autre avec **Interrompre**. Vérifie que le son comme la bouche s’arrêtent.
4. Essaie le haut-parleur, puis les écouteurs Bluetooth. Vérifie où sort réellement le son. Passe cinq secondes dans une autre application, reviens et attends une nouvelle confirmation du micro. Essaie ensuite le verrouillage puis une brève coupure réseau. Le navigateur peut suspendre le micro ou la page. Contrôle chaque reprise.
5. Raccroche. Passe en dictée, dicte puis corrige le brouillon. Vérifie qu’aucun message ne part. Ouvre **Observations et export JSON** puis **Ajouter mes observations sur cet appareil**. Note les résultats constatés, y compris les défauts. Coche **Appareil physique** seulement sur le téléphone réel. Laisse **Non vérifié** pour les essais manquants.
6. Sur chaque appareil, touche **Exporter les mesures** avant de recharger ou fermer la page. Tu peux aussi exporter un premier fichier avant de verrouiller l’écran. Touche ensuite **Déconnecter**. Arrête le banc par **Ctrl+C** sur l’ordinateur. Pour reprendre après expiration ou huit erreurs de code, relance-le.

Si le micro est refusé, vérifie les permissions du site et du navigateur avec les instructions [Safari sur iPhone](https://support.apple.com/fr-fr/guide/iphone/-iphb01fc3c85/ios) ou [Chrome sur Android](https://support.google.com/chrome/answer/2693767?co=GENIE.Platform%3DAndroid&hl=fr-fr).

## Ce que tu peux partager

Les fichiers habituels sont `voix-ollobu-ios.json` et `voix-ollobu-android.json`. Ils contiennent les compteurs, les délais logiciels, la famille de plateforme et les avis sélectionnés, sans enregistrement sonore, texte de conversation, code ou identifiant de l’appareil. Les compteurs de la page téléphone couvrent l’appel et la dictée jusqu’au rechargement. Les deux comptes du banc vivent en mémoire. L’accès exclut les missions, la mémoire persistante et les réglages des vrais utilisateurs.

Le [protocole complet](../device-check.md) précise les scénarios. Pour contrôler les deux exports hors ligne avec Node 24, depuis le dépôt, passe les chemins des fichiers reçus.

```sh
node tests/device-matrix.mjs --require-mobile voix-ollobu-ios.json voix-ollobu-android.json
```

Le code de sortie 2 indique des observations manquantes ou à revoir et 1 un fichier illisible ou invalide. Même avec un dossier complet, `hardwareVerified` reste faux. Les avis proviennent du testeur. Le rendu Web Audio ne chronomètre pas la sortie acoustique. Ces essais web ne valident pas CallKit, les appels Android natifs ou le fonctionnement continu en arrière-plan.

## Lire les délais et les mouvements de bouche

Dans le fichier du téléphone, `timings.call.onsetMs` fournit le nombre de mesures, le minimum, le maximum et la somme en millisecondes. Divise la somme par le nombre pour obtenir la moyenne. L’absence du champ signifie qu’aucun tour n’a fourni de mesure exploitable.

Pour un tour avec fin de lecture confirmée, le chronomètre part du dernier niveau micro RMS ≥ 0,008 pendant la parole détectée. Il s’arrête au premier niveau de sortie RMS ≥ 0,015 du même tour. Le SDK date les deux notifications avec `performance.now()`. La détection du silence et le transport sont compris. Le signal hors parole, le bruit et l’ordonnancement du navigateur peuvent déplacer ces repères. Une réponse sonore peut être incorrecte. Les interruptions et les échecs écartés doivent être examinés séparément. N’utilise pas ce délai comme preuve acoustique du seuil de 800 ms. La ligne « premier signal » du studio emploie d’autres seuils et un autre repère de sortie.

`animation.distinctVisemes` compte les formes de bouche distinctes du compagnon pendant la lecture. `animation.restAfterPlayback` compte les tours où le pilote a ouvert puis refermé la bouche avant la confirmation de fin. Les formes liées aux phonèmes peuvent être prédites. Les mouvements calculés à partir de la seule énergie ne donnent aucune forme identifiée. Ces compteurs ne garantissent pas la précision de la synchronisation, à juger aussi à l’œil et à l’oreille.

## Vérification logicielle

Le [rapport de boucle locale](telephones.json) couvre deux profils Chromium de largeur 390 et 320 pixels. Sur chaque profil, le studio a reçu le signal synthétique, traité une question avec Whisper, Qwen et Kitten Pico, produit un brouillon puis révoqué l’accès. La matrice a exclu les deux essais de la réception physique. Aucun appareil réel ni Safari n’est couvert. Pour rejouer avec Playwright, Chromium, OpenSSL et les poids présents, libérer les ports du banc puis lancer ce contrôle en local.

```sh
python -W error -m unittest -v tests.test_telephones
TELEPHONE_MODELS=1 OMP_NUM_THREADS=3 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m tests.browser_telephones
```
