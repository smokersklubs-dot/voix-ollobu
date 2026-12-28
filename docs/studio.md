# Studio local Voix-Ollobu

Le studio utilise une connexion WebSocket du SDK par session et restitue le PCM dans le même AudioWorklet. Les essais ne touchent ni les personnages d’Ollobu, ni ses messages, ni ses autorisations de tâches.

## Tester un compagnon

1. Ouvrir la racine du serveur sur localhost ou en HTTPS. Utiliser une clé de laboratoire et l’identifiant du compagnon. Pour relire ses préférences avant un appel, choisir **Charger mes réglages**. Le changement de clé ou de compagnon efface les données de session de la page et décoche les autorisations.
2. Choisir la langue et ouvrir **Catalogue**. La recherche porte sur le nom, l’identifiant, la langue et le moteur. Une voix désactivée reste visible mais ne peut pas être lancée. Le compteur représente les entrées configurées localement. Une configuration ne garantit ni la présence du modèle ni la qualité du son. Les variantes mixtes ne correspondent pas à des locuteurs supplémentaires.
3. En **Écoute A/B**, choisir deux voix et utiliser le même texte et les mêmes réglages pour les deux. Les boutons A et B du catalogue sélectionnent la voix correspondante. Le mode ne demande aucun accès au micro. Une modification du texte ou des paramètres réinitialise la comparaison.
4. En **Conversation**, choisir le style de parole et l’expression visuelle. Le profil automatique associe le style neutre à une expression concentrée, le style calme à une expression paisible, le style chaleureux à une expression bienveillante et le style dynamique à une expression enjouée. Un profil manuel modifie aussi le ton demandé au modèle local de conversation. Le choix de style reste appliqué à la synthèse. En appel, le serveur conserve les réglages par compte et par compagnon. L’étiquette d’une réplique indique le style reçu du serveur pour ce tour.
5. Le voyant du micro ne devient actif qu’après confirmation de réception. La bouche s’ouvre sur le rendu mesuré. La légende distingue une piste acoustique validée, une forme estimée à partir d’un phonème et l’amplitude du signal. Le texte ne pilote jamais l’animation. L’arrêt, la sourdine ou une coupure invalident le rendu courant. Les courbes montrent les niveaux RMS maximaux des blocs de chaque intervalle. Leurs valeurs en dBFS ne mesurent pas la pression acoustique dans la pièce.
6. La **Dictée** ajoute les phrases au brouillon éditable. Elle ne soumet aucun message au moteur de dialogue.

## Tâche locale en parallèle de la parole

Cocher **Comparer les niveaux pendant que je parle** avant de prononcer une phrase. Au prochain début de parole, un Web Worker reçoit les niveaux RMS des trames d’entrée, à raison d’une trame de 20 ms. Il ne reçoit ni le signal PCM, ni le texte, ni des identifiants. Il met à jour des compteurs et une somme de carrés sans conserver de série temporelle. Le seuil d’activité est 0,015. Le calcul demande au moins cinq trames actives et s’arrête au plus tard après 2 000 trames.

Le diagnostic indique le niveau quadratique moyen des trames actives et la plus forte de ces trames. Les conseils de placement sont indicatifs. La mesure ne détecte pas à elle seule une saturation des crêtes, une mauvaise transcription ou un défaut du haut-parleur.

Le module `agentResults` associe la promesse au compte authentifié, au compagnon et à l’appel. La synthèse continue pendant le calcul. Un résultat prêt attend une fin de lecture confirmée et une pause de 350 ms avant de s’afficher. Un arrêt, une sourdine, une coupure, la fermeture ou l’expiration annulent la notification. Le résultat reste visuel. Le studio ne crée aucune mission métier Ollobu. Le branchement de missions réelles devra utiliser les identifiants et autorisations de l’hôte et ne pourra réutiliser cette démonstration comme autorisation.

## Rapport de session

Avant la session suivante, ouvrir **Ajouter mes observations sur cet appareil**, renseigner uniquement les vérifications faites puis **Exporter les mesures**. Les réponses manuelles sont séparées des mesures du logiciel et n’accordent aucune certification automatique. Le JSON ne contient ni texte prononcé, ni audio, ni clé d’accès. Les champs repartent de zéro au prochain démarrage ou changement d’identité.

## Vérification

Depuis la racine du dépôt, sur le serveur local de test et un compte jetable, après installation des dépendances du navigateur, les commandes suivantes contrôlent le diagnostic et sa restitution.

```sh
node --test tests/sdk-mic-diagnostic.mjs tests/sdk-results.mjs
python tests/browser_studio.py
python tests/browser_studio_v3.py
```

Utiliser la variable d’environnement `VOICE_TEST_KEY` et, si nécessaire, `VOICE_TEST_URL` pour la boucle locale et `CHROMIUM_PATH` pour l’exécutable. Le test standard crée un WAV synthétique anglais avec Flite. Pour un autre échantillon synthétique, fournir `VOICE_TEST_LANG`, `VOICE_TEST_WAV` et `VOICE_TEST_PAIR`. L’essai V3 écrit dans le profil de test `browser-diagnostic`. Il vérifie la restitution de l’expression, la recherche, le rendu du portrait, le calcul du Worker, la remise différée du résultat et l’absence de contenu de la conversation dans l’export.

Pour isoler l’interface et la lecture du coût des modèles, `python tests/browser_studio_local.py` lance les deux parcours avec un compte éphémère, une base en mémoire et un port libre sur la boucle locale. Il faut Python avec les dépendances du service et Playwright, Chromium et FFmpeg avec Flite. La reconnaissance et la réponse sont des doubles de test. L’entrée WAV, la détection de parole, la synthèse Flite, le rendu du navigateur, l’animation et le calcul des niveaux sont réellement exécutés. Ce contrôle n’évalue ni la transcription ni la qualité du dialogue.
