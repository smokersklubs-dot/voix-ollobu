# Studio de commandes et missions internes

Ce parcours est destiné aux applications qui ont besoin d’un service de consultation. Le même WebSocket v1 sert au studio et au parcours. Dans Ollobu, garder le propriétaire actuel de la conversation, les agents, les tickets, l’historique et les validations de l’application. Suivre le [contrat d’intégration](../integration.md). Ne jamais ouvrir deux micros pour un appel.

## Essayer sur un poste de test

Suivre d’abord [l’installation](../../README.md) et l’initialisation de la clé `studio` et du pack Pico. Dans le terminal Linux où cet environnement Python est actif, lancer le studio pour un compte fictif avec un statut fourni par configuration.

```sh
export VOICE_WORKSPACE_JSON='{"studio":{"tenant":"atelier","bot":"demo","role":"operator","order":"O1","status":"packed","daily_calls":50}}'
export VOICE_KITTEN_FR=pico VOICE_WARM_STATUS=1 VOICE_SHORT_READS=1
python -m scripts.studio
```

Sous Compose, les mêmes variables sont lues par `docker compose up --build`. Ne pas exécuter les deux lanceurs simultanément. Conserver la clé de `.env` sur ce poste.

1. Ouvrir [le studio](http://127.0.0.1:8765), saisir la clé et sélectionner le compagnon `demo`. Déplier **Commandes et missions**. Choisir **Activer la mémoire** uniquement si la conservation de la référence pendant 24 h est souhaitée.
2. Choisir français, Amélie ou Théo, débit 1 et style neutre. Autoriser l’audio et démarrer. Dire « Où est ma commande ? ». Après lecture intégrale et consentement, la reprise est disponible au prochain appel du même compte avec ce compagnon. Dire « Et maintenant ? » pour refaire la consultation.
3. Dire « Prépare un rappel ». Après la lecture et ses accusés, ouvrir la proposition. **Créer la tâche** inscrit une tâche interne, **Refuser** la clôt sans création. Vérifier la référence avant toute décision. **Marquer comme faite** clôt la tâche. Aucune action externe, aucun envoi ni appel client.
4. **Oublier la commande et désactiver** efface immédiatement la référence mémorisée. Les tâches sont séparées. La suppression du compte vocal efface aussi les tâches. Pour revenir au dialogue Qwen, arrêter le studio puis relancer après `unset VOICE_WORKSPACE_JSON VOICE_WARM_STATUS VOICE_SHORT_READS`.

## Connecter un statut vivant

La configuration du studio est un exemple. Pour consulter une source réelle, fournir une fonction asynchrone serveur à [Workspace](../../engine/workspace.py). Enregistrer un identifiant interne stable par compte, distinct même si deux entreprises utilisent le même nom. Charger clés et membres depuis le serveur. Le code ci-dessous illustre le raccord à une couche de données autorisée par l’application.

```python
from engine.server import app_for
from engine.workspace import Workspace

def make_service(keys, members, orders):
    async def lookup(tenant, account, reference):
        return await orders.authorized_status(tenant, account, reference)
    host = Workspace(members, short_reads=True, lookup=lookup)
    return app_for(keys, "data/pilot.db", host=host)
```

La source vérifie les trois identifiants. Elle renvoie uniquement `pending`, `packed` ou `shipped`. Elle ne reçoit aucun texte, audio ou secret du client. Sans fonction, le statut de configuration est réservé au banc. Avec une fonction, une erreur ne se rabat jamais sur ce statut. Le test [browser_status](../../tests/browser_status.py) raccorde à cette interface la base SQLite fictive de [l’exemple commandes](../../examples/orders.py).

Le profil rapide ne peut anticiper que la transcription. La première pause déclenche un calcul révocable après 100 ms. La fin de tour à 380 ms est réservée aux formulations complètes reconnues, en français avec la langue fixée. Toute reprise détectée avant la décision annule le résultat. Les formulations inconnues et les demandes de rappel reviennent au décodage ordinaire. Ne pas utiliser cette optimisation comme autorisation d’action. Les mots de statut ne sont mis en cache qu’au démarrage pour deux voix Pico, en style neutre. Leur liste est publique et finie. Aucune réponse libre n’alimente ce cache.

## API et SDK

Le serveur publie `workspace: true` dans `GET /v1/voices` si l’option est active. Chaque requête du bureau exige le jeton du compte et le bon compagnon. Utiliser une passerelle applicative pour un déploiement client. Les clés permanentes du banc ne doivent jamais être livrées dans une application distribuée.

| Opération | Requête | Effet |
|---|---|---|
| Lire | `GET /v1/workspace/{bot}` | Rôle, mémoire activée, possibilité de reprise, solde de tickets et tâches personnelles |
| Consentir ou oublier | `POST /v1/workspace/{bot}` avec `{"action":"remember"}` ou `{"action":"forget"}` | La mémoire est désactivée initialement |
| Décider | Même route avec `{"action":"approve","id":"…"}` ou `decline` | Transition unique pour l’opérateur concerné |
| Clôturer | Même route avec `{"action":"complete","id":"…"}` | Tâche ouverte vers tâche terminée |
| Effacer | `DELETE /v1/me` | Ferme les appels, révoque les tickets, efface les données personnelles du service |

Exemple de branchement du [SDK de consultation](../../sdk/workspace.mjs) dans une application de test de même origine. Le gestionnaire de clic passe l’identifiant affiché et vérifié par la personne. Ne jamais appeler `decide` à partir de la transcription.

```js
import {createWorkspace} from '/sdk/workspace.mjs';

export function orderPanel(botId, authorize) {
  const desk = createWorkspace({botId, authorize});
  return {
    refresh: desk.status,
    optIn: desk.remember,
    eraseMemory: desk.forget,
    approveFromButton: id => desk.decide('approve', id),
    declineFromButton: id => desk.decide('decline', id),
    completeFromButton: id => desk.decide('complete', id)
  };
}
```

Le rôle `reader` peut consulter et gérer sa propre mémoire. Le rôle `operator` peut aussi décider pour ses propres missions. Les entrées non attendues sont rejetées. Les erreurs 401, 403, 409 et 429 correspondent à une identité invalide, un accès refusé, une décision périmée ou déjà traitée, et une limite atteinte. Après une coupure, relire l’état avant toute nouvelle décision. Le SDK ne réémet pas de validation automatiquement.

## Durées, quotas et limites

- Le compteur journalier partagé par entreprise compte les tickets d’appel émis, y compris les reconnexions. Une émission consomme une unité même si le ticket expire. Les aperçus et dictées conservent leurs limites de débit propres. Le compteur change de jour à minuit UTC. Il ne contient aucun identifiant de personne et survit aux effacements individuels.
- La proposition de mission expire après 10 minutes. Une tâche ouverte reste disponible sept jours. Une décision de refus ou de clôture reste visible dix minutes. Une seule tâche ou proposition active existe par entreprise, compte, compagnon et référence. Aucun rappel planifié n’est expédié.
- Le serveur écrit la référence ou la proposition seulement après les accusés de rendu et de lecture des blocs, sans interruption. Un accusé logiciel ne prouve ni l’identité du locuteur ni l’écoute physique. Les états expirés sont exclus à la lecture. La purge physique s’exécute au démarrage et quotidiennement.
- Le fichier SQLite annexe `.desk.db` contient les associations, compteurs, références consenties et missions. L’effacement ne supprime pas les données sources de l’application. La sauvegarde des préférences exclut les deux bases annexes et refuse une destination déjà associée à ces fichiers. Prévoir des répertoires distincts par installation. Ne jamais réaffecter un compte sans l’effacer ni échanger une base de préférences seule entre entreprises.
- Ce pilote mono-processus n’assure pas une facturation, un annuaire fédéré, la disponibilité multi-région ou un droit commercial sur les modèles. Pour intégrer Ollobu, remplacer la source d’exemple et présenter la décision à son moteur de missions authentifié. La téléphonie de test reste sur une ligne séparée, sans accès à ces décisions.
