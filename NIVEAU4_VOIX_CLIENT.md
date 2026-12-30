# Niveau 4 · Préparer la voix d’un client

**État du 28 décembre 2026** — Registre local de démonstration. Aucune voix cliente n’a été créée, clonée ou mise en service. Les voix entendues lors des essais du studio sont issues des modèles publics du catalogue.

Le module [voix_client.py](voix_client.py) gère des métadonnées hors ligne. Ses enregistrements JSON sont séparés du carnet d’apprentissage et de l’API du studio. Le module n’a pas d’authentification réseau ni de vérificateur de pièces justificatives. Le réserver aux exemples synthétiques.

## Ce qui fonctionne

- L’indicateur de consentement doit être le booléen `True`. Une chaîne de caractères ou un entier ne suffit pas. Cet indicateur ne constitue aucune preuve juridique.
- Cinq phrases d’enregistrement sont proposées en français et cinq en chinois. Le registre conserve des références saisies. Il ne valide ni la présence ni la qualité des fichiers.
- À partir de trois références, `dossier_renseigne` devient vrai. `pret_a_cloner` reste faux. Les droits, les médias et l’identité restent à vérifier.
- Une version conserve un score de démonstration de 0 à 1. La référence du registre ne change que si le score progresse et que `validation=True` accompagne la décision. Ce mécanisme de comparaison n’active aucun modèle audio.
- La révocation retire les métadonnées du registre. Elle ne supprime pas les fichiers sources, leurs éventuelles copies ou un profil créé chez un fournisseur.

## Avant tout usage client

1. Obtenir et vérifier l’accord écrit du titulaire, les droits d’usage, les usages autorisés et leur durée. Séparer cette autorisation de celle du microphone et du carnet d’apprentissage.
2. Prévoir un stockage protégé par client, des contrôles d’accès et un circuit de retrait étendu à chaque copie et fournisseur, avec preuve d’effacement.
3. Vérifier les enregistrements autorisés et le fournisseur envisagé. L’adaptateur Voicebox du prototype n’a pas été qualifié sur une voix client.
4. Organiser une écoute contrôlée et des mesures par langue sur des phrases indépendantes. Revoir la décision avant activation, signaler la nature synthétique de la voix, conserver le retour arrière.
5. Contrôler à nouveau les droits et la révocation avant chaque évolution de version.
