# V18 · Choix de la réponse entre le PC et le serveur

La V18 propose un réglage expérimental pour les appels utilisant l’[agent Windows](../v16/comparatif.md) déjà associé au compte. Le PC conserve ses contrôles de modèle et de présence en mémoire GPU. Le serveur compare les réponses avant toute restitution. L’option ne modifie ni l’installation Windows ni les autorisations du client.

## Essayer le réglage

Définir `VOICE_V18_PC_CLAUSE=1` côté studio et relancer ce service. L’option prend effet à l’ouverture d’un appel autorisé à employer le PC. Pour revenir au comportement initial, la régler à `0` ou l’enlever, puis relancer le studio. Les téléchargements, le choix du modèle, l’accès au PC et le transfert des extraits audio restent distincts.

| Situation | Option désactivée | Option activée |
|---|---|---|
| PC disponible | Le PC dispose de 85 ms d’avance. Le premier fragment CPU non vide peut emporter le tour. | Le CPU commence immédiatement. Le PC peut gagner jusqu’à la première proposition CPU prête à dire. |
| PC absent, périmé, occupé ou non associé au compte | Flux CPU direct | Flux CPU direct |
| Réponse PC invalide ou connexion perdue | Repli CPU | Transmission des fragments déjà disponibles puis de la suite du même flux CPU |
| Réponse du PC toujours absente après 550 ms | Abandon du PC | Abandon du PC, sans attendre une ponctuation supplémentaire pour libérer les fragments |
| Reconnaissance et synthèse | Autorisations et délais audio existants | Inchangés |

La réponse du PC doit être complète, valide et reçue dans le délai. Le studio observe le premier découpage fourni par [le découpeur déjà utilisé pour la voix](../../engine/providers.py), y compris ses précautions pour les négations et reprises de question. En l’absence de ponctuation, la fin du texte CPU suffit. Le tampon temporaire est limité à 24 fragments ou 256 caractères. À la limite, le CPU prend la main même si la proposition est incomplète. Un fragment individuel trop long passe intact, sans copie dans ce tampon. Le découpeur de restitution garde la décision de démarrer la synthèse.

Le serveur transmet les fragments originaux du seul flux retenu. Les espaces et le reste d’un fragment contenant plusieurs propositions sont préservés. Une interruption ferme les tâches, libère le PC et invalide toute réponse tardive. Aucun texte n’est ajouté aux compteurs. L’option peut augmenter la charge du serveur car le CPU travaille même si le PC répond immédiatement.

## Lecture des résultats

Les indicateurs existants sont conservés. `answer` désigne la réponse PC, `cpu_first` la décision en faveur du CPU, `offline` et `busy` un démarrage directement sur CPU, `unavailable` une indisponibilité après envoi, `timeout` un dépassement du délai PC. Les 550 ms concernent la seule compétition de génération, depuis l’envoi de la demande au PC. Avec cette option, `firstTokenMs` mesure la mise à disposition du premier fragment sélectionné. Ce temps ne mesure ni le tout premier calcul interne du CPU ni le début de la voix.

Le test de vitesse reste celui du rendu audio depuis la fin de parole. Un choix de route favorable ne prouve ni le rendu utile en moins de 800 ms ni la justesse de la réponse. Deux décodages ont un coût de calcul. Comparer les appels avec et sans l’option en gardant les autres réglages, les entrées, la charge du serveur et le réseau identiques.

## Vérification logicielle

```bash
python -B -W error -m unittest -v tests.test_v18_pc tests.test_pc_pool
```

Les 13 scénarios V18 utilisent des connexions HTTP et WebSocket locales, des comptes, tickets et appairages temporaires. Le flux CPU et les messages du PC sont produits par des doubles de test. Sont notamment couverts le PC plus rapide que la première proposition, l’ordre exact des fragments CPU, la déconnexion, le délai dépassé, la reprise de parole, les réponses tardives, les deux limites du tampon et les routes audio. Aucune carte graphique physique ne participe à ces tests.
