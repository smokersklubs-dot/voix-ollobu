# Quelles langues peut-on proposer dans Ollobu ?

**État du 28 décembre 2026.** Le studio d’appel dispose de trois langues de travail. Le service d’inférence privé a synthétisé puis retranscrit une phrase dans sept langues. Pour étendre les appels, il faudra encore vérifier le dialogue, les permissions, les voix, la dictée, la ponctuation, la reprise et la bouche dans chaque langue.

[Inventaire du studio](catalogue.json) · [66 essais et transcriptions](langues.json) · [Conditions de qualification](qualification.md) · [Voix françaises](../kitten-fr.md)

## Ce que l’on peut écouter

| Langue | Profils neuronaux essayés | Texte retrouvé¹ | Parcours | Prochain contrôle |
| --- | ---: | ---: | --- | --- |
| Français | 17 | 16 | Studio | Baptiste donne « livaison » dans la transcription. Contrôler les liaisons et les noms de sociétés. |
| Anglais | 29 | 28 | Studio | Alice donne le pluriel « deliveries ». Refaire séparément les séries US et GB. |
| Mandarin | 8 | 3 | Studio | Quatre autres sorties ont les bons mots en écriture traditionnelle. Xiaoni donne une suite erronée. Distinguer mandarin, langues régionales et écriture. |
| Espagnol | 3 | 3 | API privée | Tester accents européens et latino-américains avec des locuteurs différents. |
| Italien | 2 | 2 | API privée | Valider quantités, noms, élisions et changements de langue. |
| Portugais du Brésil | 3 | 1 | API privée | Dora et Santa donnent « para a entrega » au lieu de « para entrega ». Garder le portugais européen distinct. |
| Hindi | 4 | 0 | API privée | Différences de voyelles et de transcription. Revoir séparément synthèse et reconnaissance avec des locuteurs avant ouverture. |
| **Total** | **66** | **53** | Une phrase par langue | **Aucune certification commerciale par ce seul contrôle.** |

¹ Le test fixe la langue de Whisper, utilise une voix synthétique locale et compare des lettres, marques et chiffres après normalisation Unicode NFC et de casse. Ponctuation et espaces sont ignorés. Aucun dictionnaire ne remplace un mot ou ne transforme les caractères traditionnels. La phrase mandarine simplifiée est « 你好，你的订单已经准备好了。 ». Quatre résultats disent « 你好你的訂單已經準備好了 » après retrait de la ponctuation. Leur sens est conservé. Ils restent hors des 53 correspondances strictes. L’essai mesure la chaîne combinée. Il ne permet pas d’attribuer l’erreur à la voix ou à Whisper, de calculer un taux d’erreur représentatif ou de déduire une préférence humaine.

Dans cette écoute, Dora en espagnol et Sara en italien distinguent bien la salutation du reste. Yunxi est plus intelligible que Xiaoni sur la phrase testée. L’appréciation porte sur quelques extraits synthétiques. Il manque un jury bilingue indépendant et des appels avec de vrais micros.

### Trois comptages utiles

- Le studio `GET /v1/voices` peut afficher **62 profils configurables**. Le noyau est de 52 profils neuronaux natifs, dont 15 Kitten français, et deux mélanges Nacre et Amber. Les six variantes eSpeak et deux Flite servent de repli. La détection d’un moteur ne garantit aucune qualité.
- Dans la configuration testée avec les trois packs FR, `GET /v1/audio/voices` a fourni **54 profils** aux adaptateurs existants d’Ollobu. Le serveur privé ne compte pas les huit replis du studio.
- Le pilote privé ajoute **12 profils** du fichier Kokoro déjà installé. Le total de 66 comprend 64 profils natifs et deux mélanges. Impossible d’en déduire 66 personnes distinctes. Les cinq vecteurs japonais de cette archive restent désactivés, faute de frontal japonais validé.

### Utiliser le pilote sans élargir les appels clients

Sur le processus `models` uniquement, définir `VOICE_EXTRA_LANGS=es,it,pt,hi` ou un sous-ensemble séparé par des virgules. La valeur par défaut est vide. En Compose, renseigner la variable dans l’environnement de cette instance de test et recréer le service. Conserver ce service sur le réseau privé. Il refuse les requêtes provenant directement du navigateur.

| Code | Locale du profil | Identifiants de synthèse |
| --- | --- | --- |
| es | es-ES | `ef_dora`, `em_alex`, `em_santa` |
| it | it-IT | `if_sara`, `im_nicola` |
| pt | pt-BR | `pf_dora`, `pm_alex`, `pm_santa` |
| hi | hi-IN | `hf_alpha`, `hf_beta`, `hm_omega`, `hm_psi` |

Les profils marqués `experimental` exigent la présence du vecteur et l’activation de la langue. Depuis le serveur de l’application, employer `POST /v1/audio/speech` avec `voice`, `input` et `response_format` (`wav` ou `pcm`). Pour `POST /inference`, utiliser un formulaire multipart avec un WAV mono 16 kHz PCM16 dans `file` et le code court dans `language`. Les langues du studio, les réponses métier, le glossaire et les règles de consentement gardent leurs limites antérieures. Retirer la variable et redémarrer pour revenir à la configuration précédente.

### Reproduire sur la machine du moteur

Installer les dépendances d’inférence et les trois [packs Kitten](../kitten-fr.md) puis utiliser FFmpeg et les modèles Kokoro v1.0 et Whisper Small Q5_1 du projet. Les sorties audio restent dans le répertoire temporaire.

```sh
python -m scripts.voice_coverage
python -m scripts.voice_coverage --configured
out="$(mktemp -d)"
MODEL_THREADS=2 python -m scripts.qualify_languages "$out/monde"
VOICE_KITTEN_FR=all VOICE_KITTEN_LEVELS=1 python -m scripts.calibrate_kitten_levels "$out/fr"
python -m scripts.voice_showcase "$out/fr" "$out/studio.html" --world "$out/monde"
python -m tests.browser_showcase "$out/studio.html"
```

Le [contrôle Chromium hors ligne](ecoute.json) vérifie les durées des 90 WAV français, déclenche la lecture des 15 voix, des 66 essais multilingues et des deux références optionnelles, puis vérifie l’export des favoris. Aucune requête HTTP. La liste française compare le signal brut, le volume ajusté et une intonation chaleureuse ou enjouée appliquée à la même source avec le moteur du dépôt. Le tracé d’énergie normalisé reste fixe pour comparer les rendus. La conversation en direct ajoute ses propres pauses et variations de débit.

Chaque nouvelle exécution refuse de remplacer un dossier de mesures. Le test du navigateur demande Playwright et Chromium. Le générateur accepte aussi `--v2 fichier.html` pour ajouter deux références privées Siwis et Nacre. Il extrait uniquement les pistes MPEG attendues et ne recopie aucun script. Ne pas publier le résultat avec ces références.

## Quelles voix libres récupérer ensuite ?

La priorité est de qualifier un petit nombre de voix par marché. Les chiffres ci-dessous viennent des éditeurs et se recoupent entre modèles. Ils ne s’ajoutent pas au compteur Ollobu. Aucun achat, téléchargement supplémentaire ou appel distant n’est nécessaire pour reproduire les 66 essais avec les ressources déjà en place.

| Priorité | Ressource et sources de l’éditeur | Intérêt | Travail et condition |
| --- | --- | --- | --- |
| 1 | KittenTTS 2 [Mini](https://huggingface.co/KittenML/kitten-tts-2-mini), [Pico](https://huggingface.co/KittenML/kitten-tts-2-pico), [Nano](https://huggingface.co/KittenML/kitten-tts-2-nano) | Mini annonce 118 voix dans 16 langues, dont les huit françaises déjà comptées. Pico en annonce 30 et Nano 37, chacun sur huit langues. ONNX local sur CPU. | Les fiches indiquent Apache-2.0. Épingler chaque révision, contrôler les empreintes des vecteurs et les règles de prononciation. Commencer par allemand et espagnol. Ne pas additionner des variantes portant le même nom. |
| 2 | [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) et [code](https://github.com/OpenBMB/VoxCPM) | 30 langues annoncées dont l’arabe, le russe, le coréen, le japonais et le mandarin. Conception de voix par description sans enregistrement de référence. | Code et poids annoncés Apache-2.0. Comparer à Kitten en charge, mesurer la mémoire et convertir le flux 48 kHz. Créer des timbres originaux, sans usurper une identité. |
| 3 | [Qwen3-TTS CustomVoice 1,7B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) | Dix langues, neuf timbres et contrôle de style par consigne. Utile pour l’intonation et les échanges Chine-Europe. | Fiche Apache-2.0. Tester consonnes françaises et mandarin avec des natifs. Aucune mesure locale de latence pour ce modèle. |
| 4 | [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), [voix par langue](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md) | Le japonais compléterait la huitième langue source du modèle. La conversion phonétique demande un frontal particulier. | Poids annoncés Apache-2.0. Préserver la provenance des voix et examiner les mentions CC BY, notamment SIWIS. Vérifier séparément [ONNX](https://github.com/thewh1teagle/kokoro-onnx) et [eSpeak NG](https://github.com/espeak-ng/espeak-ng). |
| À examiner | [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) et [banque Kyutai](https://huggingface.co/kyutai/tts-voices) | Voix sous plusieurs régimes. L’éditeur signale 228 dons vérifiés sous CC0, et d’autres lots séparés. | Accès au modèle conditionné, fiche CC BY 4.0. Les dons sont des enregistrements. Vérifier que le consentement couvre l’usage voulu avant tout clonage. Exclure les lots non commerciaux. |
| À examiner | [Piper](https://github.com/OHF-Voice/piper1-gpl), [exemple SIWIS](https://huggingface.co/rhasspy/piper-voices/blob/main/fr/fr_FR/siwis/medium/MODEL_CARD) | Solution CPU pour certaines langues ou machines limitées. | Examiner chaque fiche de voix et la licence du moteur distribué. La fiche du jeu de données SIWIS indique CC BY 4.0. |
| Hors offre commerciale sans autres droits | [Meta MMS TTS français](https://huggingface.co/facebook/mms-tts-fra) | Exemple de couverture large dont les conditions empêchent de conclure à un usage commercial libre. | Le poids consulté indique CC BY-NC 4.0. Aucune activation dans ce projet. |

**Pour comprendre les autres langues**, comparer le système [Whisper](https://github.com/openai/whisper) déjà intégré via [whisper.cpp](https://github.com/ggml-org/whisper.cpp) à [Omnilingual ASR 300M](https://huggingface.co/facebook/omniASR-CTC-300M). Meta annonce plus de 1 600 langues pour sa famille de reconnaissance, sous Apache-2.0 pour le modèle consulté. Cette couverture concerne la transcription. Elle ne fournit ni les voix, ni le dialogue, ni les appels.

### Déploiement linguistique proposé

1. **France et Chine**. Consolider le français, l’anglais et le mandarin. Ajouter le choix d’écriture chinoise. Tester noms, devises, quantités, changements de langue et bruit avec de vrais locuteurs. Interdire toute commande réelle sans récapitulatif et validation.
2. **Europe et Brésil**. Qualifier espagnol, italien et portugais brésilien puis allemand. Étendre l’interface des appels, les messages d’erreur, les évaluations, la dictée et l’apprentissage avant toute ouverture par compte.
3. **Autres marchés**. Brancher arabe, japonais, coréen, hindi et russe suivant la demande. Prévoir l’écriture droite à gauche, la segmentation, la lecture des nombres et les changements de langue au milieu d’un appel.
4. **Gérer explicitement chaque capacité**. Afficher pour chaque langue si elle est transcrite, parlée ou validée en appel. Signaler un repli et demander un choix lorsqu’une voix manque. Une langue non vérifiée reste en essai.

Avant une livraison client, consigner modèle, empreinte, liste de voix, provenance, dépendances, consentement éventuel et usage autorisé par version. Fournir les textes, attributions et mentions applicables à la distribution, dont les éléments requis par la [section 4 d’Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) et par [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Faire vérifier séparément l’hébergement et la redistribution du moteur complet, notamment les composants sous GPL. Aucune autorisation commerciale globale n’est déduite des étiquettes de modèles.
