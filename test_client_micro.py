"""Tests statiques du chantier micro + déploiement Ollobu.

Lancement : python3 test_client_micro.py

Vérifications sans navigateur : fichiers présents, fonctions clés du
client micro, aucune clé en dur, HTTPS et consentement mentionnés,
guide de déploiement complet (pare-feu, sauvegarde, retour arrière).
Le vrai micro en navigateur reste à tester à la main (voir
INTEGRATION_MICRO.md).
"""
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))


def lire(nom):
    chemin = os.path.join(ICI, nom)
    assert os.path.isfile(chemin), f"fichier manquant : {nom}"
    with open(chemin, encoding="utf-8") as fichier:
        return fichier.read()


def contient(texte, morceaux, ou):
    for morceau in morceaux:
        assert morceau in texte, f"« {morceau} » absent de {ou}"


# 1. Fichiers présents et non vides
js = lire("client_micro.js")
integration = lire("INTEGRATION_MICRO.md")
guide = lire("GUIDE_DEPLOIEMENT_CPU_HTTPS.md")
for nom, texte in [("client_micro.js", js),
                   ("INTEGRATION_MICRO.md", integration),
                   ("GUIDE_DEPLOIEMENT_CPU_HTTPS.md", guide)]:
    assert len(texte) > 1000, f"{nom} trop court, probablement incomplet"

# 2. Fonctions et comportements clés du client micro
contient(js, [
    "getUserMedia",            # capture micro
    "MediaRecorder",           # enregistrement des segments
    "afficherIndicateur",      # indicateur d'écoute visible
    "Micro en écoute",         # texte de l'indicateur
    "demarrerPushToTalk",      # mode push-to-talk
    "arreterPushToTalk",
    "brancherBouton",
    "demarrerMainsLibres",     # mode mains-libres
    "arreterMainsLibres",
    "seuilParole",             # détection de parole par niveau sonore
    "silenceFinMs",            # silence de fin de phrase
    "niveauSonore",
    '"/dictee"',               # routes existantes du serveur vocal
    '"/appel"',
    "X-Voix-Jeton",            # en-tête jeton client
    "audio_base64",            # envoi de l'audio
    "interrompreLecture",      # interruption quand l'utilisateur reparle
    "demanderConsentement",    # consentement avant première écoute
    "httpsRequis",             # HTTPS requis, erreur en français
    "microRefuse",
    "serveurInjoignable",
    "obtenirJeton",            # configuration passée par l'application
    "export",                  # module ES exportable
    "window.OllobuMicro",      # usage en balise script
    "arreterTout",
], "client_micro.js")

# Aucune dépendance externe dans le client micro
assert "require(" not in js, "client_micro.js ne doit pas utiliser require"
assert not re.search(r'from\s+["\']https?://', js), \
    "client_micro.js ne doit importer aucune bibliothèque distante"

# 3. Aucune clé en dur : pas de secret, pas de jeton littéral
motifs_interdits = [
    r"sk-[A-Za-z0-9]{16,}",                    # clé type OpenAI
    r"ghp_[A-Za-z0-9]{16,}",                   # jeton GitHub
    r"AKIA[0-9A-Z]{16}",                       # clé AWS
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",     # clé privée
    r"""(?i)(jeton|token|api[_-]?key|secret|motdepasse|password)\s*[:=]\s*["'][^"']{8,}["']""",
]
for nom, texte in [("client_micro.js", js),
                   ("INTEGRATION_MICRO.md", integration),
                   ("GUIDE_DEPLOIEMENT_CPU_HTTPS.md", guide)]:
    for motif in motifs_interdits:
        # Les exemples du guide sont marqués « à remplacer » : on les
        # retire avant le contrôle pour ne pas les confondre avec de
        # vrais secrets, tout le reste doit être propre.
        texte_controle = "\n".join(
            ligne for ligne in texte.splitlines()
            if "exemple" not in ligne.lower()
            and "à remplacer" not in ligne.lower()
            and "a-remplacer" not in ligne.lower())
        trouve = re.search(motif, texte_controle)
        assert not trouve, f"secret possible en dur dans {nom} : {trouve.group(0)[:40]}"

# Le jeton vient de la configuration, jamais d'une valeur écrite ici
assert "this.config.obtenirJeton" in js
assert "this.config.urlServeur" in js

# 4. Intégration : HTTPS, consentement, indicateur, reste natif
contient(integration, [
    "HTTPS obligatoire",
    "Consentement avant la première écoute",
    "Indicateur d'écoute visible obligatoire",
    "getUserMedia",
    "push-to-talk",
    "mains-libres",
    "X-Voix-Jeton",
    "/dictee",
    "/appel",
    "audio_base64",
    "Application native",
    "NSMicrophoneUsageDescription",
    "RECORD_AUDIO",
    "Jamais de clé en dur",
], "INTEGRATION_MICRO.md")

# 5. Guide de déploiement : pare-feu, sauvegarde, retour arrière, etc.
contient(guide, [
    "16 Go",
    "pare-feu",
    "80",
    "443",
    "jamais être exposés",      # Ollama/Whisper/Piper jamais publics
    "11434",
    "8080",
    "5000",
    "8770",
    "127.0.0.1",
    "docker-compose.cpu.yml",
    "qwen3:8b",
    "qwen3:4b",                  # repli
    "ggml-small.bin",            # Whisper small
    "Caddy",
    "reverse_proxy",
    "VOIX_JETON",                # variables hors du code
    "chmod 600",
    "Sauvegarde",
    "restauration",
    "latence.py",                # mesure de latence, autre chantier
    "Retour arrière",
    "Checklist de mise en ligne",
    "DNS",
    "domaine",
], "GUIDE_DEPLOIEMENT_CPU_HTTPS.md")

# Aucun secret réel dans le guide : les exemples sont marqués
assert "exemple" in guide.lower() and "à remplacer" in guide.lower()

print("test_client_micro : OK "
      "(fichiers, fonctions clés, aucune clé en dur, "
      "HTTPS/consentement, pare-feu/sauvegarde/retour arrière)")
print("Rappel honnête : micro non testé en vrai navigateur ici, "
      "tests statiques uniquement.")
sys.exit(0)
