# Atelier vocal interne

L’atelier sert à écouter des extraits de référence, préparer une session et suivre les vérifications de la V16. Le studio de conversation continue d’utiliser le SDK, les mêmes tickets et les mêmes modèles. Aucune nouvelle chaîne de dialogue n’est créée.

## Utilisation sans serveur

Ouvrir le fichier privé `Atelier-Ollobu.html` dans Chrome ou Edge. Si une application de messagerie ne présente qu’un aperçu statique, télécharger le fichier et l’ouvrir dans un navigateur. Les quatre extraits sont inclus. Appuyer sur une voix pour la lire. L’animation de fond est décorative. La petite piste sous l’animation et le niveau du micro utilisent des échantillons audio.

- **Atelier vocal** règle la vitesse de lecture et permet de suspendre ou déplacer la lecture. Le test micro est volontaire. Il s’arrête au bout de 20 secondes, en quittant l’écran ou en masquant l’onglet. Il ne fait ni enregistrement ni transcription. L’accès micro peut être bloqué pour un fichier local.
- **Comparaison** lit deux extraits au même débit. Seules Amélie et Théo disent la même phrase dans la même langue. Les deux autres voix en donnent la traduction.
- **Appel et dictée** prépare un lien vers un studio de confiance déjà démarré. L’adresse doit être une origine HTTPS ou HTTP sur la boucle locale. Le navigateur n’envoie ni clé ni audio pour préparer le lien. L’utilisateur choisit sa clé, son compagnon et son consentement une fois dans le studio. Vérifier la disponibilité des voix après le chargement du catalogue. Le mode Synthèse A/B permet de saisir son texte.
- **Performances** affiche le [comparatif Qwen V17](../v17/latence.md) si le bilan accompagne le studio, puis les [quatre essais du banc V16](rendu.json), sans confusion avec un appel sur l’appareil utilisé. Importer localement un JSON du studio, un bilan Bluetooth ou un relevé du banc V16 de 1 Mio au maximum. Les valeurs calculées sont limitées aux mesures disponibles. Un export agrégé ne permet généralement pas de reconstruire les délais par tour, la médiane ou le 90ᵉ percentile. Recharger la page pour revenir aux mesures de référence. Le comparatif des modèles reprend les [neuf questions par variante](https://github.com/smokersklubs-dot/voix-ollobu/actions/runs/52313356605/job/161789244092).
- **Construction** distingue les résultats connus et neuf vérifications personnelles. Seules les cases cochées sont gardées dans le stockage local du navigateur si disponible. Réinitialiser sur un appareil partagé. L’export de cette liste ne constitue pas une attestation matérielle. L’état du chantier est celui de la version fournie, sans synchronisation GitHub automatique.

## Recréer les extraits et le fichier privé

Sur le poste Linux du studio, après [installation des dépendances et des modèles](../../README.md), activer l’environnement Python 3.12. Prévoir les poids Kokoro et Kitten Pico français dans `models/`. Utiliser des chemins neufs dans un dossier privé hors du dépôt.

```sh
. .venv/bin/activate
umask 077
D="$(mktemp -d)"
python -m scripts.atelier_samples "$D/extraits"
python -m scripts.atelier "$D/extraits" "$D/Atelier-Ollobu.html"
printf '%s\n' "$D/Atelier-Ollobu.html"
```

Le générateur accepte quatre profils et vérifie leur format PCM, durée, niveau et empreinte. Les WAV, l’export autonome, les préférences et les clés restent hors Git. Ne pas remplacer les extraits par des conversations privées. Pour les droits de distribution, consulter [Kitten](../kitten-fr.md) et [Kokoro](../voix.md). L’usage interne ne vaut pas autorisation de revendre les voix.

## Ouvrir depuis le moteur installé

Sur le poste de test, conserver le compte de studio existant. Si le fichier `.env` est absent, créer le compte avec `python -m scripts.init`. Garder la clé confidentielle. Dans le même terminal, avec le répertoire généré plus haut, démarrer le service.

```sh
VOICE_ATELIER_DIR="$D/extraits" VOICE_KITTEN_FR=pico python -m scripts.studio
```

Ouvrir [l’atelier local](http://127.0.0.1:8765/atelier). Un lien de retour apparaît dans le studio entre deux sessions. Le mode embarqué est réservé au lancement local depuis les sources. Sans répertoire configuré, la route répond 404. La route refuse les adresses distantes, les noms d’hôtes externes et les en-têtes usuels de relais. Ne pas exposer cette route par un proxy. Les clips sont accessibles aux autres processus du même poste. Sur le VPS, laisser cette option inactive et ouvrir le fichier autonome pour rejoindre un studio préalablement protégé. Le port du service d’inférence reste privé.

## Vérifications

```sh
python -m unittest tests.test_atelier
node --test tests/sdk-atelier*.mjs
python -m tests.browser_atelier
```

Le test Chromium emploie des signaux synthétiques. Il vérifie le passage au studio sans ouverture automatique de micro, les restrictions de la route, l’absence de requête distante dans l’édition autonome, le sélecteur de voix, la lecture successive et les imports. La [qualification audio](qualification.md) reste distincte.
