# Recette sur appareil

Le studio permet de rapprocher les observations d’une personne et les mesures de Web Audio. La machine de développement n’avait aucun appareil physique à qualifier. Le tableau de réception initial est donc vide. Le navigateur sans interface et le micro synthétique vérifient le logiciel.

| Cible | Parcours à effectuer sur l’appareil | Réception physique |
| --- | --- | --- |
| iPhone avec Safari | Lancement au toucher, autorisation du site, haut-parleur, écouteurs, verrouillage puis retour à l’écran | À faire |
| Android avec Chrome | Autorisation du micro pour le navigateur et le site, sortie intégrée et Bluetooth, passage à une autre application | À faire |
| Windows avec Chrome ou Edge | Accès au micro du système et du site, micro USB, casque, retrait de périphérique et reconnexion | À faire |
| macOS avec Safari ou Chrome | Autorisation système et du site, sortie système ou sélection dans le studio, changement de route et mise en veille | À faire |

Le test concerne la version web sur ces systèmes. Les applications natives requièrent un essai séparé du pont et du lecteur de chaque hôte. Consulter le [plan d’intégration](integration.md) avant de brancher Ollobu.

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
- **Cycle système.** Changer d’application, verrouiller l’appareil ou retirer le casque. Vérifier que le système affiche une erreur claire ou exige un nouveau geste si nécessaire. Au retour, contrôler les permissions, le routage puis fermer la session. Le voyant système du micro doit se libérer lorsque plus aucune application ne l’utilise.

## Exploiter les fichiers

Le [collecteur](../sdk/device-check.mjs) conserve en mémoire des compteurs bornés par la durée de la séance et des statistiques agrégées. Le système est déduit de la famille de navigateur, avec possibilité d’erreur. Le rapport omet agent utilisateur brut, identité, appareil précis, clés, réponses, phonèmes, audio et séries temporelles. Les capacités indiquent la présence des API. Les permissions ne sont pas déduites de leur disponibilité.

Les durées `webRenderMs` et `webSignalMs` comptent du repère du client jusqu’à la notification du premier bloc ou du premier signal. Le délai `manualAckMs` relie la commande locale d’interruption en pleine lecture à son accusé serveur identifié. Il exclut tout délai du haut-parleur. Une sourdine ou une permutation de micro ne remplit pas ce contrôle. Le compteur `speechCuts` exige une interruption automatique pendant un rendu puis une détection de parole sur le même tour. Il ne prouve pas à lui seul que la parole était volontaire. Les mesures serveur restent dans leurs propres repères. Ne pas soustraire les horloges. Chaque entrée donne `count`, `minMs`, `maxMs` et `sumMs`. Les compteurs de poses ne sont pas des nombres de phonèmes ni des images affichées à l’écran. `hardwareVerified` reste à `false`, quelle que soit l’observation humaine.

Avec Node 24, depuis la racine du dépôt, contrôler un ou plusieurs exports. Utiliser les chemins réels des fichiers.

```sh
node tests/device-matrix.mjs
node tests/device-matrix.mjs --require-all /chemin/prive/*.json
```

Le contrôleur accepte les fichiers JSON du schéma `voix-ollobu-device/1` de 64 Kio au maximum. Il refuse les champs inconnus, exclut les séances sans déclaration physique positive, conserve les échecs et rapproche les observations des compteurs indispensables. Les résultats se regroupent par système. Les navigateurs et appareils individuels restent à examiner séparément. `observations-collected` indique un recueil complet pour la campagne. Une décision humaine reste requise. `--require-all` renvoie 2 si une cible manque ou comporte un échec, 1 si un fichier est invalide et 0 si le recueil des quatre familles est complet. Sans fichier, les quatre cibles sont incomplètes.

Pour mesurer une latence au haut-parleur, utiliser un dispositif de référence et une source synthétique autorisée synchronisés sur la même horloge que le signal de référence. Noter le premier signal physique et le seuil choisi, puis comparer au même protocole sans changement de routage. Le navigateur seul ne vérifie ni le délai Bluetooth ni la pression sonore, ni la perception humaine.
