# Préécoute dans une application Unity

L’exemple reçoit une phrase autorisée, la synthétise sur le service v1, puis lit ses fragments dans Unity. Il permet de couper la voix sans démarrer le microphone. Il ne contient ni clé de compte, ni poids de modèle, ni moteur de dialogue. Pour un appel ou une dictée, consulter le [contrat v1](api.md).

**État vérifié** — L’essai local avec un client Python et le vrai serveur a validé le parcours de préécoute, les WAV et l’interruption. Le code C# et son contrôle dans l’éditeur restent à compiler et à exécuter. Cette machine ne dispose ni d’Unity, ni de .NET ou Mono. Aucun appareil physique n’a été essayé.

## Intégration dans une scène

1. Cibler d’abord Unity 6.0 dans l’éditeur ou sur ordinateur avec le [profil .NET Standard 2.1](https://docs.unity3d.com/6000.0/Documentation/Manual/dotnet-profile-support.html). Copier les fichiers [VoicePreview.cs](../examples/unity/Runtime/VoicePreview.cs) et [PreviewAudio.cs](../examples/unity/Runtime/PreviewAudio.cs) dans `Assets/Ollobu/Runtime/`. Pour le contrôle facultatif, copier [PreviewChecks.cs](../examples/unity/Editor/PreviewChecks.cs) dans `Assets/Ollobu/Editor/`. Conserver les fichiers Python sur le serveur.
2. Sur un objet dédié, ajouter `VoicePreview`. Le composant demande un `AudioSource`. Laisser le clip vide, désactiver la lecture au démarrage, conserver une hauteur de 1 et les effets actifs. Utiliser une sortie audible et un `AudioListener` actif dans la scène. Le composant réserve cette source et lui affecte temporairement un clip silencieux en boucle.
3. Définir `Origin` dans l’inspecteur. La valeur de développement `ws://127.0.0.1:8765` suppose que le studio tourne sur le même ordinateur. Pour une autre machine, choisir une origine WSS administrée, telle que `wss://voix.example.org`, sans chemin, identifiant, paramètres ou redirection. Relayer la route `/v1/voice/{botId}` vers le serveur. Conserver la vérification TLS du système. La destination doit être fixée par l’application.
4. Choisir une voix activée dans `GET /v1/voices` avec sa langue. Exemple anglais `flite-slt` si le serveur propose Flite. Exemple français `ff_siwis` si le serveur local Kokoro est configuré. Le lecteur accepte `fr`, `en` et `zh`, conserve un débit de 1 et le style neutre. Il refuse un repli vers une autre voix afin de préserver la comparaison.
5. Raccorder le bouton de préécoute à `PlayAsync` et le bouton d’arrêt à `Interrupt()`. Appeler ces méthodes sur le fil principal. Désactiver le lancement pendant `IsBusy` et attendre le résultat de la demande précédente avant de relancer. Ne jamais bloquer la boucle Unity avec `.Wait()` ou `.Result`.

Cette fonction s’insère dans un contrôleur de scène. Le délégué `envoyerAvecSession` utilise le canal déjà authentifié de l’application. Il envoie du JSON au serveur hôte et renvoie la chaîne du seul ticket. Les identifiants de service ne transitent pas par ce canal.

```csharp
using System;
using System.Threading;
using System.Threading.Tasks;
using UnityEngine;
using Ollobu.Voice;

public static class Ecoute
{
    public static Task<PreviewResult> LireAsync(
        VoicePreview lecteur, string phrase, bool consentement,
        Func<string, CancellationToken, Task<string>> envoyerAvecSession)
    {
        return lecteur.PlayAsync("guide", phrase, "fr", "ff_siwis", consentement,
            (demande, annulation) =>
                envoyerAvecSession(JsonUtility.ToJson(demande), annulation));
    }
}
```

Le texte doit être non vide, sans espaces périphériques et limité à 360 unités UTF-16 dans ce client. Un symbole hors du plan multilingue de base peut occuper deux unités. Le serveur compare le texte exact du ticket avec celui de la demande. Éviter les transformations intermédiaires.

## Émission du ticket par l’application hôte

Utiliser la version du serveur qui accepte `mode` et `text` dans `POST /v1/tickets`. Activer `VOICE_REQUIRE_SCOPE=1` pour imposer le mode. Le serveur hôte doit en plus imposer la phrase. Un ancien serveur peut ignorer les restrictions. Vérifier la version déployée et exécuter un test de refus avant d’ouvrir l’accès aux clients.

Le [module Python du serveur hôte](../examples/unity/host_ticket.py) ne fournit aucun point d’accès public. Le raccorder au gestionnaire de session existant suivant ces étapes.

1. Authentifier la personne, vérifier ses droits sur le compagnon et son consentement, approuver la phrase exacte et appliquer les quotas. Déterminer le compte et sa clé de service d’après la session authentifiée. Ne jamais déduire l’autorisation des seuls champs envoyés par Unity.
2. Passer à `issue_preview` un client `aiohttp.ClientSession` avec une origine de confiance et un délai fini. Le client contacte uniquement le service v1. Le module envoie le mode `preview`, le compagnon, la phrase approuvée et le consentement, puis écarte les préférences et le nom du compte.
3. Retourner uniquement le ticket à l’application par sa connexion sécurisée, avec interdiction de cache. Ne journaliser ni texte, ni ticket, ni en-têtes. Limiter le nombre d’émissions et annuler l’appel si la session applicative est fermée.

```python
from examples.unity.host_ticket import issue_preview

async def ticket_pour_la_scene(client_voix, autorisation, corps):
    return await issue_preview(
        client_voix,
        service_key=autorisation.cle_serveur,
        allowed_bot=autorisation.compagnon,
        approved_text=autorisation.phrase,
        request=corps,
    )
```

Le ticket expire après 30 secondes et s’utilise une seule fois à l’ouverture du socket. Avec `mode` et `text`, une seule préécoute de cette phrase est admise. La restriction couvre le mode et le texte. Si le choix de la voix, du style ou du débit est lui-même soumis à autorisation, filtrer aussi les commandes du socket dans une passerelle de confiance. La validation par l’interface Unity seule ne garantit pas cette restriction.

## Ce qui déclenche une confirmation

Le client envoie `hello` dans le WebSocket, avec le ticket, `mode="preview"` et `sampleRate=16000` requis par v1. Il attend `ready` avant d’envoyer `preview`. Aucun PCM de capture n’est produit. La fréquence de restitution est lue séparément dans chaque WAV.

Chaque en-tête `audio` doit être suivi d’un message binaire WAV complet, même si le WebSocket fragmente ce message. Le décodeur accepte le format canonique du service avec un en-tête de 44 octets, en mono PCM16 little-endian de 8 à 48 kHz. Il vérifie l’ordre des identifiants et limite chaque fragment à une seconde et 96 044 octets. L’interpolation linéaire est effectuée avant le rappel audio. Elle convient à cet exemple de préécoute. Les conversions de haute fidélité et le changement de fréquence à chaud restent à qualifier.

- Le chemin audio dispose de huit emplacements. Le rappel `OnAudioFilterRead` recopie les échantillons vers les canaux entrelacés. Une file vide produit du silence. Aucun envoi réseau ni allocation volontaire dans ce rappel.
- Le premier bloc écrit permet `rendered`. La dernière écriture permet `played`. Les envois sont sérialisés. Le résultat `RenderConfirmed` exige aussi un événement `drained` du même tour avec `renderConfirmed=true`. La confirmation concerne l’écriture dans le graphe audio. Le mixeur, le volume, la latence Bluetooth et l’audibilité physique restent hors mesure.
- `Interrupt()` neutralise la file et arrête la source sans attendre le réseau. Après ouverture, le client envoie `interrupt` et attend au plus trois secondes l’accusé `barge_in` associé. `InterruptedConfirmed` signale cet accusé. `StoppedLocally` indique un arrêt local sans preuve distante. Un bloc déjà confié au système peut rester audible.
- Une suspension, un changement de configuration audio ou la désactivation du composant invalide la lecture. Il faut une action explicite et un nouveau ticket pour réécouter. Aucun rejeu automatique. Les autres résultats distinguent refus d’accès, limite atteinte, voix indisponible, délai dépassé, flux invalide et perte de connexion.

## Vérification

Depuis la racine du dépôt sous Linux, avec les dépendances Python et FFmpeg incluant Flite, lancer la commande suivante.

```sh
python3 -B -m examples.unity.check_preview
```

Le [banc local](../examples/unity/check_preview.py) utilise un compte temporaire en mémoire et une écoute sur la boucle locale uniquement. Les demandes de mode, de compagnon, de consentement ou de texte incompatibles sont refusées par l’adaptateur hôte. Sur ce poste, la voix SLT a produit 23 WAV conformes pour la première phrase. Le client Python a simulé 23 crédits de fin et obtenu `drained`. Le deuxième parcours a reçu la confirmation de l’interruption sans crédit de fin. Aucune restitution sonore ni exécution du client C# dans ce banc.

Dans Unity, lancer **Ollobu → Vérifier le lecteur de préécoute**. Ce contrôle local injecte des WAV synthétiques dans la classe de rendu, vérifie les échantillons signés, le passage de 24 à 48 kHz, deux canaux, les frontières, les crédits, l’arrêt et les entrées invalides. Il reste à réaliser, puis à compléter en mode lecture avec le service réel. Tester le casque, le haut-parleur, le retrait d’une sortie, l’arrêt pendant la phrase et l’absence de reprise après mise en arrière-plan. Répéter sur chaque cible native, notamment pour IL2CPP, les certificats et le cycle de vie mobile.

## Sources et licences

- [Profils .NET de Unity](https://docs.unity3d.com/6000.0/Documentation/Manual/dotnet-profile-support.html) et [envois ClientWebSocket](https://learn.microsoft.com/dotnet/api/System.Net.WebSockets.ClientWebSocket.SendAsync). La disponibilité d’une API à la compilation doit être vérifiée sur chaque lecteur cible.
- [Rappel audio de Unity](https://docs.unity3d.com/6000.0/Documentation/ScriptReference/MonoBehaviour.OnAudioFilterRead.html), [fréquence de sortie](https://docs.unity3d.com/6000.0/Documentation/ScriptReference/AudioSettings-outputSampleRate.html) et [changement de configuration](https://docs.unity3d.com/6000.0/Documentation/ScriptReference/AudioSettings.OnAudioConfigurationChanged.html). Le rappel s’exécute sur le fil audio.
- [Réseau des builds Web de Unity](https://docs.unity3d.com/6000.0/Documentation/Manual/webgl-networking.html). Unity Web ne fournit pas ces deux API de rendu et de transport. Le composant est exclu des builds Web. Pour ces builds, prévoir un pont JavaScript vers le [SDK navigateur](sdk.md).
- [Conditions de l’éditeur Unity](https://unity.com/legal/editor-terms-of-service/software). Vérifier le plan applicable, les droits de distribution du lecteur et, si nécessaire, les droits propres à l’activité de prestataire. L’exemple contient du code original et n’inclut aucun binaire Unity. Son accès ne confère aucune licence Unity ni droit de redistribution distinct du dépôt.
- La synthèse reste côté serveur. Voir les [conditions de Flite](https://github.com/festvox/flite/blob/master/COPYING), celles de [FFmpeg](https://ffmpeg.org/legal.html), le [texte de licence d’eSpeak NG](https://github.com/espeak-ng/espeak-ng/blob/master/COPYING) et la [fiche des poids Kokoro](https://huggingface.co/hexgrad/Kokoro-82M). FFmpeg dépend des options de compilation, eSpeak NG fournit la GPL v3 et la fiche des poids Kokoro indique Apache 2.0. Vérifier séparément les droits sur les voix, les données et le contenu avant diffusion. Aucun serveur ni modèle n’est copié dans le projet Unity par cet exemple.
