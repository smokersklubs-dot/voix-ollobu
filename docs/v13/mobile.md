# Comparer les appels sur iPhone et Samsung

**Le contrôle Web ne peut pas authentifier un téléphone.** Ce parcours sépare deux sorties déclarées et recueille un avis après chaque réponse. La lecture est mesurée par le navigateur. Les notes viennent de la personne qui écoute. Le fichier ne contient ni audio, ni texte de conversation, ni nom de périphérique, ni clé de session. Il ne part jamais automatiquement.

## Sur le PC et les téléphones

1. Sur le PC, suivre [la mise en route du banc HTTPS privé](../v7/telephones.md#sur-lordinateur). Utiliser un certificat reconnu sur les appareils. Ne pas contourner les avertissements de sécurité. Ouvrir le lien finissant par `/telephone` dans Safari sur l’iPhone et Chrome sur le Samsung. Associer les deux appareils avant l’expiration des codes. Garder les codes, clés et certificats sur place.
2. Sur chaque téléphone, ouvrir **Bilan de la session** puis **Comparer haut-parleur et Bluetooth** avant le premier appel. Choisir l’appareil réel, le français, Amélie ou Théo, la vitesse 1 et les mêmes réglages sur les deux appareils. Laisser le casque déconnecté. Choisir **Haut-parleur** sur le téléphone et dans la fiche. La fiche décrit le trajet que tu observes. Elle ne modifie aucun réglage système.
3. Consentir au traitement audio, démarrer l’appel sur un seul appareil et attendre **Micro confirmé**. Poser dix questions libres sur des sujets fictifs. Laisser finir chaque réponse. Toucher **Utile** si la première phrase répond à la demande, sinon **Peu utile**. Le vote concerne le dernier tour mesurable. Un nouveau tour empêche de noter le précédent. Un acquiescement sans contenu ou une réponse fausse ne compte pas comme utile.
4. Raccrocher. Indiquer si le son a bien été entendu sur le haut-parleur. Connecter le casque Bluetooth dans le système et vérifier la sortie. Choisir **Bluetooth** dans la fiche puis refaire dix questions. Indiquer où le son a été entendu. Essayer de comparer les mêmes sujets et une distance au micro similaire. Sans casque, laisser la seconde série vide.
5. Une fois raccroché, toucher **Exporter les deux sorties**. Conserver un fichier par appareil. L’export reste possible après déconnexion jusqu’au rechargement. Pour les tests de bruit, dictée, coupure, permission, reprise réseau et arrière-plan, sélectionner **Sans comparaison** puis suivre [le protocole général](../v8/mobile.md). Son JSON v3 et ses observations restent indépendants. Sauvegarder avant le verrouillage de l’écran ou un changement d’application, qui peut entraîner le rechargement de la page.
6. Sur un autre appareil, répéter les étapes avec la même voix et les mêmes réglages. La session du banc dure quinze minutes. Si nécessaire, exporter le premier fichier puis réassocier l’autre appareil sur un nouveau banc. L’outil n’assemble pas des séries incomplètes issues de pages différentes.

## Lire les deux exports hors ligne

Dans un terminal avec Node 24, depuis la racine du dépôt, exécuter la commande avec les chemins des deux fichiers. Un fichier seul fournit un bilan intermédiaire. Les rapports contiennent des observations privées, à conserver hors du dépôt.

```sh
node scripts/mobile_review.mjs ollobu-sorties-iphone.json ollobu-sorties-samsung.json
```

| Résultat | Signification |
| --- | --- |
| Code 0, `ready-for-manual-review` | Les quatre séries sont cohérentes selon les critères du banc. Le contrôle humain et une vraie qualification acoustique restent requis. |
| Code 1 | Fichier inaccessible, format invalide ou incohérence entre l’histogramme et les compteurs du SDK. |
| Code 2, `needs-review` | Observation absente, interruption, profil différent, émulation, mauvaise réponse, délai dépassé ou autre point signalé. Une mesure insuffisante ne disparaît pas du bilan. |

Les quatre séries attendues sont iPhone et Samsung, chacune sur haut-parleur puis Bluetooth. Le parcours de référence requiert au moins dix tours mesurés et notés par sortie, les mêmes réglages français à vitesse normale, Whisper local, dialogue local, Kitten et une confirmation du son sur chaque trajet. Le mode **direct**, les modèles d’essai, les changements de configuration, les replis et les séries comportant des tours non mesurés ou des erreurs demandent une nouvelle revue. Les interruptions intentionnelles doivent faire l’objet des essais séparés.

Le champ `bins` regroupe par durée croissante les quadruplets `[délai arrondi en ms, nombre de tours, utiles, peu utiles]`. Aucun historique chronologique n’est exporté. Le vérificateur recalcule les effectifs, la somme et les bornes, puis la médiane et le P90 sur les tours mesurés. Une seule mesure donne un maximum sans médiane ni P90. Les colonnes `under800` et `usefulUnder800` distinguent les rendus strictement sous 800 ms de ceux jugés utiles parmi ces rendus. `pending` signale les notes manquantes et `excluded` les débuts de parole sans mesure complète.

Le chronomètre part du dernier niveau micro actif et s’arrête au premier niveau vocal rendu du même tour, avec les seuils et la confirmation de [la V8](../v8/mobile.md#lire-les-chiffres). Il ne mesure pas quand le mot utile est entendu ni le retard du casque. L’avis porte sur la première phrase complète. L’API du navigateur ne prouve ni le haut-parleur réel ni la marque du téléphone. Un changement du périphérique de sortie signalé au lecteur est noté, mais certains changements système peuvent passer inaperçus. Un rapport modifié peut tromper un contrôle de cohérence. Les champs `hardwareVerified` et `acousticDelayMeasured` restent faux même si les quatre séries passent.

## Essais réalisés le 28 décembre 2026

- [Essai HTTPS général](telephones-chromium.json). Chromium 158, profils iPhone 13 et Pixel 7 émulés, Web Audio, micro synthétique et sorties Flite. Chaque profil a reçu deux confirmations de capture, une réponse lue, un brouillon et une confirmation de révocation. Le JSON v3 et celui des sorties restent disponibles après révocation.
- [Comparaison des sorties](routes-chromium.json). Deux séries par profil, un tour par série. Haut-parleur et Bluetooth sont des étiquettes simulées. Le scénario classe volontairement la seconde réponse « peu utile » et signale un problème sonore. Les quatre séries restent hors qualification matérielle. L’import de chaque fichier renvoie le code 2 attendu. Aucun matériel physique, locuteur ou casque n’a participé.

```sh
node --test tests/sdk-route-review.mjs tests/sdk-phone-report.mjs tests/sdk-device.mjs
python -m tests.browser_telephones
python -m tests.browser_routes
```

Les deux derniers tests emploient Playwright et Chromium. Le réglage facultatif `TELEPHONE_MODELS=1` remplace les doublures et Flite par les modèles locaux déjà installés. Il ne remplace ni le micro synthétique ni les profils simulés.

## Rejeu HTTPS avec modèles locaux

Sur la [passe avec modèles locaux](modeles-chromium.json), chaque profil a reçu deux confirmations de capture, une réponse lue et un brouillon. Le cookie a été révoqué à la fin de chaque session. Le moteur de dialogue Qwen était chargé. Une question de référence sur la capitale de la France peut emprunter la voie de réponse locale. La présence du modèle ne prouve donc pas sa participation au tour.

| Profil Chromium | Entrée | Voix | Premier son | Visèmes distincts prédits | Retour au repos |
| --- | --- | --- | ---: | ---: | --- |
| iPhone 13, 390 px | Synthétique | Amélie | 1 151 ms | 3 | Oui |
| Pixel 7, 320 px | Synthétique | Théo | 971 ms | 3 | Oui |

Aucune mesure acoustique. Chromium sous Linux n’exécute pas Safari iOS et le profil Pixel ne représente pas un Samsung physique. Ni la qualité des radios Bluetooth, ni l’annulation d’écho, ni la continuité d’une véritable session native ne se déduisent de ces deux lectures.
