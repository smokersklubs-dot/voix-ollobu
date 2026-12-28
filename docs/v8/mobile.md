# Comparer les appels sur iPhone et Samsung

Le **Bilan de la session** apparaît après association sur `/telephone`. Il reste sur le téléphone. Le studio ordinaire conserve sa présentation.

## Faire l’essai sur les deux appareils

1. Sur le PC, suis le [guide du banc HTTPS privé](../v7/telephones.md#sur-lordinateur). Il faut les modèles locaux et un certificat déjà reconnu par les téléphones. En cas d’alerte de certificat, arrête l’essai. Garde tes clés et tes codes sur place.
2. Ouvre l’adresse affichée par le PC dans Safari sur l’iPhone puis Chrome sur le Samsung. Associe un appareil par code dans les cinq minutes. Chaque session dure quinze minutes. Les deux téléphones restent entre tes mains.
3. Choisis la même langue, la même voix et la même sortie pour comparer les délais. Lance un appel sur un seul téléphone à la fois. Attends **Micro confirmé**. Pose dix questions libres et laisse finir chaque réponse. Utilise des sujets fictifs. Vérifie toi-même si la première phrase répond à la question.
4. Regarde le bilan, puis teste les interruptions. Coupe une réponse en parlant, une autre avec **Interrompre**. Ouvre **Interruptions, bouche et reprise**. Compare les compteurs avec ce que tu as vu et entendu. Reviens après une mise en arrière-plan, attends une nouvelle confirmation du micro puis teste un brouillon en dictée.
5. Ouvre **Observations et JSON** et ajoute uniquement tes observations réelles. Appuie sur **Exporter les mesures** puis **Copier le bilan**. Si la copie est refusée, copie le texte sélectionné à la main. Garde ensemble le JSON et le bilan de chaque appareil. Déconnecte les téléphones et arrête le banc sur le PC.

Tu peux joindre les deux JSON et les deux bilans à la conversation pour analyse. Aucun accès à distance, identifiant, certificat, extrait de conversation ou enregistrement n’est nécessaire. Le bilan ne contient que des compteurs, des délais et la famille de plateforme. La copie utilise le presse-papiers de ton appareil. Aucun envoi automatique.

## Lire les chiffres

| Indicateur | Interprétation |
| --- | --- |
| Dernier délai | Dernier tour d’appel mesurable dont la lecture a été confirmée. Pendant la réponse suivante, cette valeur reste affichée. |
| Sous 800 ms | Nombre de délais strictement inférieurs à 800 ms après arrondi à la milliseconde, sur les tours mesurés. |
| Médiane | Délai central, ou moyenne des deux délais centraux. Affichée dès deux mesures. |
| P90 | Valeur au rang supérieur ou égal à 90 % de l’effectif trié, dès deux mesures. Entre deux et neuf tours, c’est le maximum. |
| Tours hors mesure | Tours de parole détectés puis interrompus, abandonnés ou sans preuve complète. La dictée et la préécoute sont exclues des délais. |
| Coupures | À la voix, interruption pendant le rendu suivie d’une détection de parole sur le nouveau tour. Au bouton, demande pendant le rendu suivie de son accusé. |
| Bouche | Formes distinctes issues de phonèmes ou d’estimations acoustiques pendant le rendu. Le retour au repos exige un mouvement suivi d’une bouche fermée en fin de lecture. |

Le délai inclut la pause de fin de parole. Le navigateur mesure sur sa propre horloge le temps entre la dernière trame d’entrée à au moins 0,008 RMS avant fin de parole et la première sortie de la même réponse à au moins 0,015 RMS. Ni la vibration du haut-parleur, ni le délai Bluetooth, ni la pertinence des mots, ni l’alignement précis des lèvres ne sont prouvés par ces chiffres. Un profil de navigateur émulé ne qualifie aucun appareil physique. Même après saisie des observations, `hardwareVerified` reste faux.

Le bilan cumule les appels de cette page, y compris les reprises et les changements de voix. Copie les résultats avant de changer de configuration. L’export reste disponible après déconnexion jusqu’au rechargement. Le fichier `voix-ollobu-device/3` conserve sa structure et ses délais agrégés. La médiane, le P90 et le décompte sous 800 ms sont calculés localement en mémoire et figurent seulement dans le bilan. [Contrôle des JSON et protocole complet](../v7/telephones.md#ce-que-tu-peux-partager).

## Vérifier le code

Depuis le dépôt avec l’environnement Python activé et Chromium de Playwright installé, les tests suivants utilisent des données synthétiques. Le dernier vérifie deux profils Chromium en HTTPS avec Flite et un dialogue de test.

```sh
node --test tests/sdk-phone-report.mjs tests/sdk-device.mjs tests/sdk-mobile.mjs tests/sdk-telephone.mjs
python -W error -m unittest -v tests.test_telephones
python -m tests.browser_telephones
```

Avec les modèles locaux déjà installés, `TELEPHONE_MODELS=1 python -m tests.browser_telephones` remplace les doublures par Whisper, Qwen et Kitten Pico. Le micro reste synthétique.
