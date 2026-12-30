# Recette sur appareil

Pour les deux téléphones, le [banc temporaire iPhone et Samsung](v7/telephones.md) ouvre le studio avec deux codes à usage unique et un rapport cumulé par appareil.

Le studio permet de rapprocher les observations d’une personne et les mesures de Web Audio. La machine de développement n’avait aucun appareil physique à qualifier. Le tableau de réception initial est donc vide. Le navigateur sans interface et le micro synthétique vérifient le logiciel.

| Cible | Parcours à effectuer sur l’appareil | Réception physique |
| --- | --- | --- |
| iPhone avec Safari | Lancement au toucher, autorisation du site, haut-parleur, écouteurs, verrouillage puis retour à l’écran | À faire |
| Android avec Chrome | Autorisation du micro pour le navigateur et le site, sortie intégrée et Bluetooth, passage à une autre application | À faire |
| Windows avec Chrome ou Edge | Accès au micro du système et du site, micro USB, casque, retrait de périphérique et reconnexion | À faire |
| macOS avec Safari ou Chrome | Autorisation système et du site, sortie système ou sélection dans le studio, changement de route et mise en veille | À faire |

Le test concerne la version web sur ces systèmes. Les applications natives requièrent un essai séparé du pont et du lecteur de chaque hôte. Consulter le [plan d’intégration](integration.md) avant de brancher Ollobu.

## VOIX-20 · État des preuves

Le [banc Chromium](../tests/browser_mobile.py) utilise un micro virtuel, le vrai SDK, le processeur AudioWorklet, les tickets et un WebSocket en boucle locale. Il injecte le masquage de page et le changement d’inventaire. Il suspend Web Audio et met le contexte réseau de Chromium hors ligne. Les modèles de transcription et de dialogue sont doublés. Les [résultats du banc](v6/mobile.json) donnent cinq reçus de capture par profil, dont quatre après reprise. Les profils iPhone 13 et Pixel 7 restent des émulations sous Chromium. Aucune conclusion sur Safari, les appels natifs, le son audible ou le Bluetooth physique ne découle de cet essai.

Pour rejouer ce contrôle depuis le dépôt, installer les dépendances du studio et Playwright avec Chromium. La variable facultative `CHROMIUM_PATH` accepte le chemin d’un exécutable local.

```sh
node --test tests/sdk-mobile.mjs
python -m tests.browser_mobile
```

## Préparer une séance

1. Utiliser un compte de laboratoire et des intervenants volontaires sur un réseau de test. Vérifier les modèles activés et exclure les fournisseurs facturables. Sur l’ordinateur du service, employer localhost. Depuis un téléphone, employer une origine HTTPS de préproduction autorisée par `VOICE_ORIGINS`, avec WebSocket sécurisé et certificat accepté par l’appareil. Le serveur nu en HTTP sur une adresse du réseau local ne suffit généralement pas pour le micro.
2. Ouvrir le [studio](studio.md). Utiliser un identifiant de compagnon de test. Conserver le même texte synthétique, les mêmes réglages et le même volume pour comparer deux voix. Pour les trois langues, essayer « Bonjour, on reprend après une courte pause ? », « Can we continue after a short break? » et « 休息一下再继续，好吗？ ».
3. Après **chaque** préécoute, appel ou dictée, ouvrir **Ajouter mes observations sur cet appareil**, renseigner uniquement les vérifications effectuées puis choisir **Exporter les mesures**. Le démarrage suivant et le changement d’identité réinitialisent le recueil. Laisser « Non vérifié » si un test manque. Ne déclarer « Appareil physique » satisfaisant que pour une session réellement observée sur cet appareil.
4. Le navigateur propose un fichier JSON local. Ranger les fichiers dans un dossier privé hors dépôt, distinct par campagne de réception. Consigner séparément la version du système, le navigateur, la voix testée et le routage pour interpréter les résultats. Aucune collecte centrale automatique. Supprimer les exports locaux en fin de campagne suivant le délai convenu.

## Scénarios

- **Autorisations et dictée.** Refuser le micro une première fois. Vérifier le message et l’absence d’écoute. Autoriser ensuite et confirmer que l’interface attend la réception de PCM. Dicter une phrase, modifier le brouillon, passer à un autre mode puis revenir. Vérifier qu’aucun texte n’a été envoyé.
- **Écoute humaine.** Comparer deux voix sur la même phrase. Écouter consonnes, souffle, naturel des silences, intonation, noms et fins de phrase. Refaire au casque puis au haut-parleur. Vérifier les fermetures sur les pauses et l’absence de mouvement provenant du micro. Une forme estimée par phonème ne démontre aucun alignement labial exact.
- **Écho et double parole.** À volume et placement constants, rester silencieux pendant cinq réponses. Compter les interruptions spontanées. Reprendre ensuite la parole cinq fois sur une réponse, et compter les débuts de mots perdus. Répéter avec le casque. Comparer les retours du SDK avec `echoGuard` activé et désactivé sur le même appareil si un test contrôlé de l’algorithme est prévu. Le nombre de trames corrigées ne prouve aucun effet audible.
- **Arrêt et reprise.** Pendant la lecture, interrompre par le bouton puis par la voix. Vérifier l’arrêt du son et de la bouche, l’absence de légende tardive et la reprise sur le bon tour. Mettre le micro en sourdine, changer l’entrée puis réactiver. Couper brièvement le réseau, rétablir et contrôler le nouveau reçu de capture, sans rejeu.
- **Cycle système mobile.** Après « Micro confirmé », changer d’application cinq secondes. Au retour, attendre une nouvelle confirmation avant de reparler. Répéter en sourdine et vérifier qu’il faut toucher « Réactiver le micro ». Essayer aussi le verrouillage pendant plus de 30 secondes. Contrôler que la reprise ne se fait pas en silence sans nouveau geste. Si le navigateur tue la page, consigner le cas séparément. Fermer la session et vérifier la disparition du voyant système du micro lorsqu’aucune autre application ne l’utilise.
- **Casque et Bluetooth.** Faire une lecture au haut-parleur puis avec le casque sélectionné dans les réglages système. À faible volume et sur une phrase publique, retirer le casque pendant la lecture. Noter la sortie effectivement entendue, tout basculement inattendu et l’éventuel message du SDK. Une notification de périphérique ne prouve aucune route acoustique.

## Exploiter les fichiers

Le [collecteur](../sdk/device-check.mjs) conserve en mémoire des compteurs bornés par la durée de la séance et des statistiques agrégées. Le système est déduit de la famille de navigateur, avec possibilité d’erreur. Le rapport omet agent utilisateur brut, identité, appareil précis, clés, réponses, phonèmes, audio et séries temporelles. Les capacités indiquent la présence des API. Les permissions ne sont pas déduites de leur disponibilité.

Depuis la version 3, `timings.call.onsetMs` part de la dernière notification d’entrée RMS ≥ 0,008 entre le début et la fin de parole détectés. Elle s’arrête à la première notification de sortie RMS ≥ 0,015 sur un bloc rendu du même tour. Les deux utilisent `performance.now()` du SDK. La mesure inclut la détection de fin de parole. Elle exige une fin de lecture confirmée. Tout tour interrompu, suspendu, mis en sourdine ou sans niveau admissible est écarté. L’absence de mesure ne vaut pas zéro. Les seuils restent sensibles au bruit. Compter explicitement les échecs et les interruptions avant de comparer des moyennes.

Le champ `animation.distinctVisemes` dénombre les formes distinctes reconnues en cours de lecture pendant les appels, hors repos. Le champ `animation.restAfterPlayback` compte les tours où une bouche ouverte est revenue au repos avant la confirmation de fin de lecture. Les poses calculées à partir des phonèmes peuvent être prédictives. La diversité des formes ne démontre ni l’alignement acoustique ni leur affichage effectif.

Les durées `webRenderMs` et `webSignalMs` comptent du repère du client jusqu’à la notification du premier bloc ou du premier signal. Le délai `manualAckMs` relie la commande locale d’interruption en pleine lecture à son accusé serveur identifié. Il exclut tout délai du haut-parleur. Une sourdine ou une permutation de micro ne remplit pas ce contrôle. Le compteur `speechCuts` exige une interruption automatique pendant un rendu puis une détection de parole sur le même tour. Il ne prouve pas à lui seul que la parole était volontaire. Les mesures serveur restent dans leurs propres repères. Ne pas soustraire les horloges. Chaque entrée donne `count`, `minMs`, `maxMs` et `sumMs`. Les compteurs de poses ne sont pas des nombres de phonèmes ni des images affichées à l’écran. `hardwareVerified` reste à `false`, quelle que soit l’observation humaine.

Avec Node 24, depuis la racine du dépôt, contrôler un ou plusieurs exports. Utiliser les chemins réels des fichiers.

```sh
node tests/device-matrix.mjs
node tests/device-matrix.mjs --require-mobile /chemin/prive/*.json
node tests/device-matrix.mjs --require-all /chemin/prive/*.json
```

Le contrôleur accepte les fichiers JSON `voix-ollobu-device/3` et les anciens exports `voix-ollobu-device/2` et `voix-ollobu-device/1` de 64 Kio au maximum. Il refuse les champs inconnus, exclut les séances sans déclaration physique positive et conserve les échecs. Les nouveaux compteurs `recovery.resumedAfterNetwork` et `recovery.resumedAfterBackground` demandent chacun une première confirmation de micro et un nouveau reçu après reconnexion pour le scénario concerné. Sur iOS et Android, une seule case cochée ou un ancien export ne suffit plus à qualifier le retour au premier plan.

Chaque système est regroupé séparément. Vérifier les versions et les appareils à la main. `observations-collected` indique un recueil complet pour la campagne. Une décision humaine reste requise. `--require-mobile` porte sur iOS et Android, `--require-all` sur les quatre familles. Le code de sortie vaut 2 si une cible manque ou comporte un échec, 1 si un fichier est invalide et 0 pour un recueil complet. Sans fichier, les quatre cibles sont incomplètes.

Pour mesurer une latence au haut-parleur, utiliser un dispositif de référence et une source synthétique autorisée synchronisés sur la même horloge que le signal de référence. Noter le premier signal physique et le seuil choisi, puis comparer au même protocole sans changement de routage. Le navigateur seul ne vérifie ni le délai Bluetooth ni la pression sonore, ni la perception humaine.
