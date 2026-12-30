# Apprentissage vocal sous contrôle · V5

L’apprentissage du studio est **désactivé par défaut**. Il personnalise des règles de transcription et des réglages. Les poids de Whisper, du modèle de conversation et des voix restent identiques. Une correction d’orthographe ne prouve ni l’identité du client ni l’exactitude d’une commande.

[Démarrer le studio](README.md) · [API du carnet](docs/api.md#apprentissage-facultatif) · [Résultats V5](docs/qualification-v5.md)

## Essayer avec une commande

1. Dans **Accès au studio**, renseigner la clé de test et un compagnon. Ouvrir **Gérer l’apprentissage facultatif**. Lire les données retenues, cocher l’autorisation puis activer le carnet. L’autorisation du micro reste distincte.
2. Choisir le français dans **Dictée**, autoriser le micro et dire « Prépare la commande Dupont ». Le brouillon reste modifiable. Si le texte contient « commande du pont », ouvrir **Journal** et signaler la correction correspondante. Une transcription déjà correcte n’a pas à être corrigée.
3. Après trois signalements sur trois tours différents dans les sept derniers jours, ouvrir **Propositions**. Le compte, le compagnon, la langue et le mode délimitent les preuves. L’application ne transforme jamais le texte à partir du seul nombre de signalements.
4. Appuyer sur **Valider**, puis essayer une autre dictée. La transcription reste identique. Un refus est conservé dans **Décisions passées** et la même règle ne réapparaît pas automatiquement dans ce périmètre.
5. Appuyer sur **Lancer l’essai**. Les nouveaux tours admissibles peuvent maintenant écrire « commande Dupont ». La formule « près du pont » n’est pas une commande. Pour les appels, répéter le parcours dans le mode Conversation. L’autorisation de corriger les dictées ne s’étend pas aux appels.
6. Regarder les colonnes avant et pendant l’essai. Signaler une erreur de remplacement ou un avis négatif si nécessaire. **Revenir en arrière** est disponible immédiatement. **Garder** nécessite au moins cinq tours comparables pendant l’essai.
7. Consulter **Bilan** sur 7 ou 30 jours. L’actualisation quotidienne et la consultation du carnet repèrent les motifs récurrents. **Désactiver et effacer** supprime les observations, les réglages par langue et les propositions de ce compagnon. La préférence générale du studio reste accessible séparément.

## Ce qui peut changer

| Preuve dans une fenêtre glissante de sept jours | Action possible après décision |
|---|---|
| Trois corrections identiques et admissibles | Essai d’une règle précise du catalogue. Exemples « commande du pont » vers « commande Dupont » et « 烫筋 » vers « 烫金 » dans un contexte packaging. |
| Trois tours à vocabulaire métier | Essai du [lexique français, anglais ou mandarin](docs/lexique-packaging.md) dans Whisper et dans la préparation du texte à prononcer. Sélectionner la langue explicitement pour les indices de reconnaissance. |
| Trois appels dont le rendu confirmé dépasse une seconde après la fin détectée | Essai du cache des phrases de service publiques entre appels. Seules les réponses prédéfinies d’Ollobu sont admissibles. |
| Trois dictées lentes ou trois avis négatifs dans la même langue et le même mode | Demande de vérification à traiter hors ligne. La validation garde la demande visible. Aucun modèle, droit, fournisseur ou paramètre de langue n’est remplacé. |

Une règle de nom suppose un contexte précis. La liste est finie. Le serveur compare le texte aux règles fournies par le code et expose uniquement des identifiants de corrections possibles. Il exclut des contextes sensibles reconnus avant la substitution. Il ne propose aucune réécriture de chiffres, de montants, de secrets ou de permissions. Il ne reçoit aucun champ de texte libre dans l’API du carnet. Un nouveau terme hors catalogue nécessite une règle revue et des tests de contexte. Les phrases de dictée et les messages complets ne constituent jamais un corpus d’entraînement.

Pour tester une demande de qualité linguistique, lancer `python -m tests.glossary_audio` puis vérifier les phrases témoins hors métier et entendre les timbres proposés dans le studio. Une variation du nombre de termes reconnus ne garantit pas une phrase correcte. Ne publier un changement de langue qu’après une recette séparée.

## Mesurer sans masquer les échecs

- Les avis absents sont exclus du taux de satisfaction. Une correction validée manuellement et un avis au plus sont acceptés par tour pendant sa phase et sous sept jours. Le journal montre les dix tours les plus récents.
- Le texte de la dictée est chronométré à partir de la décision de fin de parole. En appel, le délai est arrêté par le premier accusé de rendu Web Audio du lecteur courant. Un accusé absent laisse une valeur inconnue. Ce délai exclut le silence précédant la décision et n’atteste pas le premier mot utile au haut-parleur.
- Un seul changement est à l’essai par compte et compagnon. La référence est figée au lancement à partir de la phase précédente, avec au moins trois observations comparables. Les corrections comparent les tours candidats puis les tours ayant effectivement subi la substitution. Le lexique compare les mentions métier avant activation et les tours avec confirmation d’indice. Le cache compare les appels mesurés à ceux ayant réutilisé une réponse fixe. Ces groupes peuvent avoir des contenus différents. Les mesures ne prouvent pas à elles seules un effet causal.
- Le retour automatique pendant l’essai nécessite cinq tours dans chaque groupe. Il se déclenche si la part de tours corrigés augmente d’au moins 20 points, si la satisfaction baisse d’au moins 20 points sur cinq avis ou plus de chaque côté, ou si le délai moyen dépasse la référence de plus de 30 % **et** de plus de 250 ms sur cinq mesures ou plus de chaque côté. Ces seuils sont des choix de pilote. Avec trois ou quatre tours de référence, seul le retour manuel est disponible.
- La décision **Garder** reste humaine. Un réglage gardé peut encore être retiré hors d’un autre essai. Après retour, le carnet garde la décision et le bilan de l’essai. Les bilans courants sur 7 et 30 jours se consultent dans le studio, sans envoi externe.

## Confidentialité et migration

Le service conserve une base annexe `<VOICE_DB>.learning.db`. Le mode `:memory:` utilise une base temporaire. Une observation contient un identifiant aléatoire, la phase, l’heure, le mode, la langue, le délai mesuré, les catégories de termes, des codes du catalogue et les retours choisis. Le compte et le compagnon sont issus du contexte authentifié. Ces métadonnées restent privées. Aucun partage global entre comptes. Il n’y a ni reconnaissance biométrique ni copie de la voix.

Le journal est limité aux 2 048 dernières observations par compte et compagnon. Les consultations ignorent celles de plus de 30 jours. Au démarrage, chaque heure en fonctionnement et à la prochaine observation du carnet, le service purge les entrées expirées. Le service arrêté n’exécute pas de tâche de nettoyage. Le consentement, les réglages, les décisions et les bilans agrégés des essais restent présents jusqu’à l’effacement. Le cache supplémentaire se limite à 16 rendus en mémoire dans le processus, avec séparation du compte, compagnon, révision, langue, voix, style, vitesse et profil de diction. Le cache privé de la session ordinaire est libéré à la fermeture de l’appel.

Le code historique utilisait un JSON commun et pouvait exécuter des corrections avant validation. **Ne pas réimporter ce fichier partagé.** Le module Python `apprentissage.py` est aujourd’hui une façade de test du même moteur. Il demande un client explicite, un appel à `activer()` et des décisions par identifiant stable. Le format historique et les décisions par index ne sont plus acceptés. Un ancien fichier reste sur le poste tant que son propriétaire ne l’a pas retiré. Il reste exclu de Git. La [sauvegarde des préférences](docs/sauvegarde.md) n’inclut pas les carnets.
