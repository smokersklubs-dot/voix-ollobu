# GPU cloud temporaire (T4 / P100)

N'utiliser qu'un quota gratuit effectivement disponible (Colab ou Kaggle), sans
achat de crédits ou d'abonnement. Le script ne provisionne jamais de runtime.
Si le compte consomme des unités payantes, ne pas démarrer. Les capacités et
quotas des fournisseurs sont variables.

Le notebook `notebooks/voice-free-gpu.ipynb` clone la branche brouillon publique,
contrôle CUDA, compile les deux moteurs pour la bonne architecture SM75 (T4)
ou SM60 (P100), et exécute les 150 tours appariés. Un toolkit incompatible,
un modèle manquant ou une preuve de chargement CUDA absente doit faire échouer
la campagne, jamais déclencher une substitution CPU. P100 peut nécessiter un
toolkit CUDA plus ancien compatible; aucune installation système automatique.

Le même code utilise le profil RTX 4060/SM89 exclusivement pour le PC physique.
L'archive donne la cible, le commit et les informations matérielles et ne
contient pas de clé, UUID, donnée privée, enregistrement micro physique ou
modèle. L'environnement virtuel est associé au profil et doit être recréé
si le type de GPU change.

Le banc n'est pas une qualification RTX 4060 ni une validation iPhone/Samsung.
Le seuil de 95 % reste soumis à la revue sémantique; aucune mesure cloud
n'est validée avant exécution réelle sur ce matériel.
