# Guide de déploiement — serveur vocal Ollobu, CPU 16 Go, HTTPS

Guide pas à pas pour mettre le moteur vocal Ollobu sur un serveur
hébergé **sans GPU, 16 Go de RAM** : cerveau Qwen3 8B quantifié via
Ollama (repli Qwen3 4B si la latence voix est trop haute), oreilles
Whisper `small`, voix Piper français, le tout derrière HTTPS.

Aucun secret réel dans ce guide : tout ce qui ressemble à un secret est
un **exemple à remplacer**, à garder hors du code et hors du chat.

```
Internet
  |  443 HTTPS (et 80 pour le certificat + redirection)
  v
Caddy (reverse proxy, certificat automatique)
  |  réseau interne / 127.0.0.1 uniquement
  +--> serveur_vocal.py        port 8770  (jamais public)
  +--> Ollama  qwen3:8b        port 11434 (jamais public)
  +--> Whisper small           port 8080  (jamais public)
  +--> Piper fr_FR-siwis       port 5000  (jamais public)
```

## 1. Prérequis

- Un serveur hébergé : **16 Go de RAM minimum**, 4 vCPU ou plus
  conseillés, 60 Go de disque SSD minimum (modèles : Qwen3 8B
  quantifié ≈ 5 Go, Qwen3 4B ≈ 2,5 Go, Whisper small ≈ 500 Mo,
  images Docker, journaux, sauvegardes).
- Système : Ubuntu 24.04 LTS (ou Debian 12), à jour.
- Un **nom de domaine** que vous contrôlez, par exemple
  `voix.exemple.fr` (exemple à remplacer par le vrai domaine).
- Accès SSH par clé, un compte administrateur non-root avec `sudo`.
- Docker Engine + plugin Compose installés (documentation officielle
  Docker), utilisateur ajouté au groupe `docker` si souhaité.
- Python 3.11+ sur le serveur pour `serveur_vocal.py` (bibliothèque
  standard uniquement, rien à installer).
- Le dépôt `voix-ollobu` cloné sur le serveur, par exemple dans
  `/opt/ollobu/voix-ollobu`.

Dimensionnement honnête : Qwen3 8B quantifié sur CPU répond, mais pas
instantanément ; c'est le choix « confidentialité d'abord, dizaines de
clients » de Bernard. La latence réelle se mesure (étape 9), et le
repli `qwen3:4b` existe si l'appel vocal est trop lent.

## 2. DNS

Chez le registrar du domaine, créer l'enregistrement qui pointe vers
le serveur (adresses d'exemple, à remplacer) :

```
voix.exemple.fr.   A     203.0.113.10     <- IPv4 du serveur, à remplacer
voix.exemple.fr.   AAAA  2001:db8::10     <- seulement si IPv6 configurée
```

Attendre la propagation, vérifier depuis l'extérieur :
`dig +short voix.exemple.fr` doit rendre l'adresse du serveur.
Sans DNS correct, Caddy ne pourra pas obtenir le certificat HTTPS.

## 3. Pare-feu : seuls 80 et 443 publics

Règle d'or : **Ollama (11434), Whisper (8080), Piper (5000) et le
serveur vocal (8770) ne doivent jamais être exposés sur internet.**
Seuls le reverse proxy (80/443) et SSH (22, restreint si possible)
sont publics.

Avec UFW, par exemple :

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp comment 'SSH'
# Mieux, si votre adresse est fixe :
# sudo ufw allow from 198.51.100.5 to any port 22 proto tcp  # exemple à remplacer
sudo ufw allow 80/tcp comment 'HTTP certificat et redirection'
sudo ufw allow 443/tcp comment 'HTTPS Ollobu voix'
sudo ufw enable
sudo ufw status verbose
```

Attention Docker : Docker publie ses ports **en contournant UFW**
(règles iptables propres). Le pare-feu seul ne suffit donc pas :
il faut aussi lier les ports des conteneurs à `127.0.0.1` (étape 5).
Vérification finale depuis une autre machine, ces ports doivent être
fermés : `8770`, `8080`, `5000`, `11434`.

## 4. Variables d'environnement, hors du code

Créer `/opt/ollobu/voix-ollobu/.env`, jamais commité dans Git,
permissions `600`. Exemples à remplacer :

```bash
# Jeton du serveur vocal : long, aléatoire, généré sur le serveur.
# Générer : openssl rand -hex 32   (ne jamais le coller dans un chat)
VOIX_JETON=exemple-a-remplacer-par-un-long-secret-aleatoire
VOIX_PORT=8770

# Cerveau local (Ollama, réseau interne uniquement)
MODELE_LOCAL_URL=http://127.0.0.1:11434
MODELE_LOCAL_NOM=qwen3:8b

# Oreilles et voix (réseau interne uniquement)
VOICE_STT_URL=http://127.0.0.1:8080
VOICE_TTS_URL=http://127.0.0.1:5000

# Dossier du modèle Whisper sur le serveur
WHISPER_MODELE=/opt/ollobu/modeles
```

```bash
chmod 600 /opt/ollobu/voix-ollobu/.env
grep -qxF '.env' /opt/ollobu/voix-ollobu/.gitignore || echo '.env' >> /opt/ollobu/voix-ollobu/.gitignore
```

`VOIX_API_CLE` / `VOIX_NOM` (voix neuronale externe) restent vides dans
cette pile 100 % locale : aucun appel payant, rien ne sort du serveur.

## 5. Pile Docker CPU, ports liés à 127.0.0.1

`docker-compose.cpu.yml` du dépôt publie les ports sur toutes les
interfaces (pratique en local, dangereux en production). Sur le
serveur, ajouter un fichier de surcharge
`docker-compose.production.yml` qui relie chaque port à `127.0.0.1`
uniquement :

```yaml
# docker-compose.production.yml — surcharge production, ports internes
services:
  cerveau:
    ports:
      - "127.0.0.1:11434:11434"
  oreilles:
    ports:
      - "127.0.0.1:8080:8080"
  voix:
    ports:
      - "127.0.0.1:5000:5000"
```

Note honnête : selon la version de Compose, les listes `ports` des
deux fichiers peuvent s'additionner au lieu de se remplacer. Vérifier
avec `docker compose config` que chaque port n'apparaît qu'en
`127.0.0.1` ; si ce n'est pas le cas, éditer la copie serveur de
`docker-compose.cpu.yml` pour y mettre directement les liaisons
`127.0.0.1:` ci-dessus. Le contrôle qui compte est celui de l'étape 3,
depuis l'extérieur.

Modèle Whisper `small`, à télécharger une fois dans le dossier pointé
par `WHISPER_MODELE` (le conteneur `oreilles` attend
`/modeles/ggml-small.bin`) :

```bash
sudo mkdir -p /opt/ollobu/modeles
cd /opt/ollobu/modeles
# Modèle ggml-small.bin du projet whisper.cpp (dépôt Hugging Face ggerganov)
curl -L -o ggml-small.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin
ls -lh ggml-small.bin   # environ 500 Mo
```

Démarrage de la pile :

```bash
cd /opt/ollobu/voix-ollobu
docker compose -f docker-compose.cpu.yml -f docker-compose.production.yml up -d
docker compose -f docker-compose.cpu.yml -f docker-compose.production.yml ps
```

Téléchargement des modèles du cerveau (une fois, puis ils vivent dans
le volume `ollama-modeles`) :

```bash
# Modèle principal choisi par Bernard
docker compose -f docker-compose.cpu.yml exec cerveau ollama pull qwen3:8b
# Repli voix rapide, à télécharger aussi pour pouvoir basculer sans délai
docker compose -f docker-compose.cpu.yml exec cerveau ollama pull qwen3:4b
docker compose -f docker-compose.cpu.yml exec cerveau ollama list
```

Vérifications internes, depuis le serveur uniquement :

```bash
curl -s http://127.0.0.1:11434/api/tags | head -c 300; echo
curl -s http://127.0.0.1:8080/ | head -c 200; echo
ss -tlnp | grep -E '11434|8080|5000|8770'   # doit montrer 127.0.0.1, pas 0.0.0.0
```

## 6. Serveur vocal Ollobu

Lancer `serveur_vocal.py` avec les variables de `.env`, en service
systemd pour qu'il redémarre tout seul. Exemple
`/etc/systemd/system/ollobu-voix.service` :

```ini
[Unit]
Description=Serveur vocal Ollobu
After=network.target docker.service

[Service]
WorkingDirectory=/opt/ollobu/voix-ollobu
EnvironmentFile=/opt/ollobu/voix-ollobu/.env
ExecStart=/usr/bin/python3 serveur_vocal.py
Restart=on-failure
User=ollobu

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ollobu-voix
sudo systemctl status ollobu-voix
# Test interne, jeton lu depuis .env sans l'afficher :
set -a; . /opt/ollobu/voix-ollobu/.env; set +a
curl -s -H "X-Voix-Jeton: $VOIX_JETON" http://127.0.0.1:8770/etat; echo
```

Limite connue : `serveur_vocal.py` écoute sur `0.0.0.0:8770`. Le
pare-feu (étape 3) bloque donc l'accès extérieur, et seul Caddy, sur la
même machine, l'atteint. Ne jamais ouvrir le port 8770. À terme, lier
le serveur à `127.0.0.1` dans le code serait plus propre.

## 7. Reverse proxy HTTPS avec Caddy

Caddy obtient et renouvelle le certificat Let's Encrypt tout seul,
à condition que le DNS (étape 2) et les ports 80/443 (étape 3) soient
en place. Installer Caddy (paquet officiel), puis
`/etc/caddy/Caddyfile` :

```
# Exemple à adapter : remplacer le domaine par le vrai.
voix.exemple.fr {
    encode gzip

    # Taille maximale d'un segment audio envoyé en base64.
    request_body {
        max_size 25MB
    }

    reverse_proxy 127.0.0.1:8770

    log {
        output file /var/log/caddy/voix-ollobu.log
        # Ne jamais journaliser les en-têtes : le jeton y transite.
    }
}
```

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
curl -s https://voix.exemple.fr/etat   # 401 attendu sans jeton : c'est bon signe
curl -s -H "X-Voix-Jeton: $VOIX_JETON" https://voix.exemple.fr/etat; echo
```

Le micro navigateur exige HTTPS : c'est ce certificat qui rend
`client_micro.js` utilisable (voir `INTEGRATION_MICRO.md`). HTTP ne
sert qu'à la redirection et au défi de certificat.

## 8. Sauvegarde et restauration

À sauvegarder, hors du serveur (autre machine ou stockage objet) :

- le dépôt et sa configuration serveur : `Caddyfile`,
  `docker-compose.production.yml`, le service systemd ;
- `.env` : dans un gestionnaire de secrets, jamais dans Git ;
- les données clients (registre `clients.py`, apprentissage) ;
- le volume Docker `ollama-modeles` et `/opt/ollobu/modeles`
  (re-téléchargeables, mais la sauvegarde évite des gigaoctets).

Exemple de sauvegarde datée, à adapter :

```bash
sudo tar czf /var/backups/ollobu-voix-$(date +%F).tar.gz \
  /etc/caddy/Caddyfile \
  /etc/systemd/system/ollobu-voix.service \
  /opt/ollobu/voix-ollobu
docker run --rm -v voix-ollobu_ollama-modeles:/modeles:ro \
  -v /var/backups:/sauvegarde alpine \
  tar czf /sauvegarde/ollama-modeles-$(date +%F).tar.gz -C /modeles .
```

Restauration : réinstaller le serveur (étapes 1 à 7), décompresser
l'archive à sa place, restaurer `.env` depuis le gestionnaire de
secrets, restaurer le volume modèles ou re-télécharger les modèles
(étape 5), puis relancer pile + service + Caddy et re-vérifier
`/etat` en HTTPS. Tester la restauration une fois avant l'ouverture
aux clients : une sauvegarde non testée n'existe pas.

## 9. Mesurer la latence

La latence décide entre `qwen3:8b` et le repli `qwen3:4b`. Elle se
mesure avec **`latence.py`** (en cours de création par un autre
chantier du dépôt : il chronomètre chaque maillon — oreilles Whisper,
cerveau, voix — et le tour d'appel complet).

```bash
cd /opt/ollobu/voix-ollobu
set -a; . ./.env; set +a
python3 latence.py    # dès que le fichier est livré dans le dépôt
```

En attendant sa livraison, mesures manuelles minimales :

```bash
time curl -s http://127.0.0.1:11434/api/generate -d '{
  "model": "qwen3:8b", "prompt": "Dis bonjour en une phrase courte.",
  "stream": false}' | head -c 300; echo
```

Objectif du projet : première phrase de réponse sous environ une
seconde en appel. Sur CPU 16 Go, ce sera probablement plus lent avec
le 8B : mesurer, puis choisir en connaissance de cause — 8B pour la
qualité, 4B pour la voix si l'attente casse la conversation
(`MODELE_LOCAL_NOM=qwen3:4b` dans `.env`, redémarrer le service).

## 10. Retour arrière

Avant chaque changement (nouveau code, nouveau modèle, nouvelle
configuration) : noter la version en place (`git rev-parse HEAD`,
`ollama list`), faire une sauvegarde (étape 8).

Retour arrière type :

```bash
cd /opt/ollobu/voix-ollobu
git log --oneline -5
git checkout <commit-precedent>        # exemple : le commit d'avant
sudo systemctl restart ollobu-voix
docker compose -f docker-compose.cpu.yml -f docker-compose.production.yml up -d
curl -s -H "X-Voix-Jeton: $VOIX_JETON" https://voix.exemple.fr/etat; echo
```

Modèle : rebasculer `MODELE_LOCAL_NOM` sur l'ancien modèle dans
`.env` et redémarrer le service. Configuration Caddy : restaurer
l'ancien `Caddyfile`, `caddy validate`, `systemctl reload caddy`.
Si le retour arrière échoue, restaurer la sauvegarde complète
(étape 8) plutôt qu'improviser en production.

## 11. Checklist de mise en ligne

- [ ] Domaine réel choisi, DNS A (et AAAA si IPv6) propagé
- [ ] Serveur 16 Go à jour, SSH par clé, compte non-root
- [ ] Pare-feu actif : seuls 22 (restreint), 80, 443 publics
- [ ] Ports 8770, 8080, 5000, 11434 fermés vus de l'extérieur,
      liés à `127.0.0.1` vus de l'intérieur (`ss -tlnp`)
- [ ] `.env` en `600`, hors Git, jeton long et aléatoire
- [ ] Modèles présents : `qwen3:8b`, `qwen3:4b`, `ggml-small.bin`
- [ ] Pile Docker démarrée, redémarrage automatique vérifié
      (redémarrer le serveur une fois, tout doit revenir seul)
- [ ] `ollobu-voix` actif, `/etat` répond en interne avec jeton,
      `401` sans jeton
- [ ] HTTPS valide sur le domaine, `/etat` répond en HTTPS avec jeton
- [ ] Latence mesurée (`latence.py`), choix 8B/4B tranché sur mesures
- [ ] Sauvegarde faite **et restauration testée**
- [ ] Journaux sans secrets (pas d'en-têtes, pas de jetons)
- [ ] Tests du dépôt verts : `python3 test_moteur_vocal.py`,
      `python3 test_client_micro.py`
- [ ] Essai réel navigateur : micro, dictée, appel, interruption
      (voir `INTEGRATION_MICRO.md`)

## 12. Ce qui reste, exactement, hors de ce guide

Ce guide ne crée aucun compte et ne déploie rien tout seul. Restent
à la charge de Bernard, dans l'ordre :

1. **Domaine** : choisir et acheter le domaine (ou sous-domaine d'un
   domaine existant), accès à la zone DNS.
2. **Serveur** : louer le serveur CPU 16 Go chez l'hébergeur choisi,
   compte hébergeur, paiement, clé SSH.
3. **Comptes et secrets** : générer `VOIX_JETON` sur le serveur, le
   ranger dans un gestionnaire de secrets ; créer les comptes clients
   et leurs jetons révocables (`clients.py`) — le jeton serveur n'est
   pas un jeton client.
4. **Branchement audio serveur** : décoder `audio_base64` sur
   `/dictee` et `/appel` et appeler Whisper (voir
   `INTEGRATION_MICRO.md`, « État honnête »).
5. **Application Ollobu** : intégrer `client_micro.js`, écran de
   consentement, interface push-to-talk / mains-libres.
6. **Légal et clients** : consentements, conservation des
   enregistrements, mentions légales, limites par client, facturation.
7. **Mesures réelles** : latence avec `latence.py`, phrases de test
   par langue, réglage du seuil micro en conditions réelles.

Aucun de ces points n'est fait par ce guide : il décrit le chemin,
exactement, pour le jour où Bernard donne le feu vert au déploiement.
