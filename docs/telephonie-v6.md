# VOIX-21 · Téléphonie locale avec Asterisk

Le [pont](../engine/phone.py) relie un standard Asterisk au [WebSocket v1](api.md). Il utilise le ticket, la détection de parole, les fournisseurs, les quotas et l’interruption du moteur. Une instance représente une seule ligne et un seul compte. Elle ne s’ouvre jamais avec le studio. Aucun service externe, SDK d’opérateur ou numéro commercial n’est nécessaire au banc.

## Vérification hors opérateur

Depuis la racine, dans l’environnement Python 3.12 du moteur avec FFmpeg et Flite, lancer ces commandes.

```sh
python -W error -m unittest -v tests.test_phone
python -m engine.phone --help
```

[Huit scénarios](../tests/test_phone.py) ont réussi sur Linux. Ils couvrent la désactivation, le rejet avant ticket, l’autorisation sortante, les droits périmés ou détournés, le rééchantillonnage, la saturation, la reprise de parole avec marque tardive et un tour complet. Le dernier nécessite les dépendances d’inférence et `models/ggml-base.bin`. Il est ignoré si le modèle est absent.

| Mesure locale | Résultat |
|---|---|
| Parole synthétique entrante | 1 320 ms, Flite RMS |
| Reconnaissance | whisper.cpp base a reconnu « Can you hear me » |
| Réponse en anglais | 1 740 ms de PCM sortant, Flite SLT, niveau RMS 4 773,6 sur l’échelle int16 |
| Vidage de la file | 10 marques acquittées, `renderConfirmed=false` |

Ces durées mesurent les signaux. Le test injecte les trames en rafale, sans chronométrer une latence au téléphone. Les sockets TCP et WebSocket, le moteur v1, la reconnaissance et la synthèse sont réels. Le pair média et le gestionnaire AMI sont simulés. Le dialogue de ce tour utilise les réponses locales. Le test d’interruption pilote la reconnaissance et le dialogue par des doublures pour provoquer la course avec une marque tardive.

## Installation sur un standard privé

Utiliser un hôte isolé, sans route payante. Le profil cible Asterisk 22.8 ou une version compatible avec les contrôles JSON, `chan_websocket` et `res_websocket_client`. Les fragments suivants décrivent un laboratoire à deux postes privés. Faire vérifier le plan de numérotation sur ce standard avant activation.

1. Lancer le service v1 sur 127.0.0.1, port 8765, avec un compte dédié à ce poste. Réserver un compagnon sans accès aux missions sensibles. Ne pas activer l’apprentissage sur une ligne partagée. Le consentement vocal ne prouve aucune identité.
2. Fournir hors Git des secrets distincts de 24 à 256 caractères ASCII imprimables sans espace. Restreindre les droits des fichiers du standard. Garder les journaux de diagnostic, de paquets, de variables et les enregistrements désactivés pour ce banc.
3. Définir les variables du pont dans son environnement privé. La clé de compte reste exclusivement dans le processus du pont et le service voix.

| Variable | Fonction |
|---|---|
| `VOICE_PHONE_ENABLED` | `1` pour ouvrir le pont sur 127.0.0.1, port 8781 |
| `VOICE_PHONE_BOT`, `VOICE_PHONE_TOKEN` | Identifiant fixe et clé du compte v1 |
| `VOICE_PHONE_PASSWORD` | Secret Basic du client Asterisk, utilisateur fixe `ollobu` |
| `VOICE_PHONE_INBOUND` | Poste appelé autorisé, par exemple `700`. Vide interdit les entrées |
| `VOICE_PHONE_LANG`, `VOICE_PHONE_VOICE` | `fr` par défaut, identifiant de voix facultatif du catalogue |
| `VOICE_PHONE_ALLOW` | Destinations sortantes strictement autorisées, séparées par une virgule. Vide interdit toute sortie |
| `VOICE_AMI_USER`, `VOICE_AMI_SECRET` | Identité AMI locale dédiée, requise uniquement pour la commande sortante |

Dans `websocket_client.conf`, injecter le secret local à la place du repère. Restreindre ce client au contexte protégé.

```ini
[ollobu]
type = websocket_client
uri = ws://127.0.0.1:8781/media
protocols = media
username = ollobu
password = <secret-local-du-standard>
connection_type = per_call_config
reconnect_attempts = 0
tls_enabled = no
```

Dans `extensions.conf`, réserver le poste 701 à un terminal PJSIP local, sans transfert externe. Installer un message audio autorisé `ollobu-consent.wav` dans le répertoire indiqué. Il doit identifier l’assistant vocal, expliquer le traitement et demander la touche 1 pour consentir. La direction, le poste et le consentement proviennent exclusivement du plan de numérotation. Le préfixe simple `_` transmet ces variables au canal média enfant.

```ini
[ollobu-in]
exten => 700,1,Answer()
 same => n,Set(_VOICE_DIR=in)
 same => n,Set(_VOICE_DEST=700)
 same => n,Goto(ollobu-consent,s,1)

[ollobu-out]
exten => 701,1,Dial(PJSIP/701,20)
 same => n,Hangup()

[ollobu-answer]
exten => s,1,Set(_VOICE_DIR=out)
 same => n,Set(_VOICE_DEST=${OLL_DEST})
 same => n,Set(_VOICE_GRANT=${OLL_GRANT})
 same => n,Goto(ollobu-consent,s,1)

[ollobu-consent]
exten => s,1,Set(TIMEOUT(absolute)=180)
 same => n,GotoIf($[${STAT(e,/var/lib/asterisk/sounds/ollobu-consent.wav)} != 1]?done)
 same => n,Read(CHOICE,/var/lib/asterisk/sounds/ollobu-consent,1,,1,6)
 same => n,GotoIf($["${READSTATUS}" != "OK"]?done)
 same => n,GotoIf($["${CHOICE}" != "1"]?done)
 same => n,Set(_VOICE_CONSENT=1)
 same => n,Dial(WebSocket/ollobu/c(slin16)f(json),8)
 same => n(done),Hangup()
```

**Entrée.** Lancer `python -m engine.phone`. Seul le contexte entrant doit être accessible au poste autorisé. Le pont rejette toute origine navigateur, les paramètres d’URL, un secret incorrect, une autre ligne ou un format non conforme. Le standard reste responsable de la validation de l’appelant et de son consentement.

**Sortie.** Réserver AMI à la boucle locale sur le port 5038 avec les droits minimaux d’origine d’appel. Avant ouverture du pont, sélectionner le seul poste de laboratoire 701 dans la liste des autorisations. Lancer `python -m engine.phone --outbound` à la place du mode entrant simple. L’opérateur saisit la destination puis la confirme à l’identique avec le préfixe demandé. Le programme ouvre le pont et transmet une demande AMI unique. Une réponse AMI positive indique la mise en file. Une autorisation de raccordement, liée à la destination et valable 60 secondes, est consommée lors du retour média. Aucune recomposition automatique. En cas d’incertitude, vérifier le standard avant une nouvelle demande. La CLI ne propose aucune API accessible à un modèle pour déclencher un appel.

## Fluidité et limites

Le flux mono PCM16 à 16 kHz rejoint directement la capture v1. Le retour convertit les WAV en trames de 20 ms, filtre avant décimation et rassemble les fragments pour éviter les trous au milieu d’un mot. Une fin de bloc incomplète attend jusqu’à 25 ms le paquet suivant. Le standard cadence l’émission.

La voix entrante continue pendant la synthèse. Une reprise de parole ou la touche étoile fait purger la file par `FLUSH_MEDIA`. Une marque traitée libère un crédit `played` à la frontière du standard. Les anciennes marques sont ignorées après interruption. Le pont ne produit jamais de `rendered` ni de preuve d’écoute. Les réponses sans preuve de rendu ne sont donc pas intégrées à l’historique des phrases entendues. En cas de saturation `MEDIA_XOFF`, le pont coupe la session. Durée maximale de 15 minutes, éventuellement réduite par le standard.

Restent à qualifier un vrai Asterisk, l’héritage des variables, la cadence et l’écho sur terminaux physiques, les pannes SIP, les coûts, le transfert humain et les règles locales avant tout accès au réseau public. Le format international est accepté par le validateur, le plan fourni n’autorise que le poste privé 701. Aucun appel public n’a été passé.

## Documentation officielle

- [Commandes JSON, événements, codecs et files du canal WebSocket](https://docs.asterisk.org/Configuration/Channel-Drivers/WebSocket/)
- [Connexion sortante du standard](https://docs.asterisk.org/Latest_API/API_Documentation/Module_Configuration/res_websocket_client/)
- [Héritage des variables](https://docs.asterisk.org/Configuration/Dialplan/Variables/Channel-Variables/Variable-Inheritance/)
- [AMI Login](https://docs.asterisk.org/Latest_API/API_Documentation/AMI_Actions/Login/) et [AMI Originate](https://docs.asterisk.org/Latest_API/API_Documentation/AMI_Actions/Originate/)
