"""Cerveau local : modèle IA open source sur le serveur Ollobu.

Choix du client, 28 décembre 2026 : confidentialité d'abord,
modèle local, des dizaines de clients au démarrage.

Le modèle tourne sur le serveur, rien ne sort. Le compagnon lui
parle par une API locale compatible OpenAI, comme Ollama ou
llama.cpp. Adresse et modèle hors du code :

    MODELE_LOCAL_URL   ex http://localhost:11434
    MODELE_LOCAL_NOM   ex qwen3, llama, mistral, selon le serveur

Famille conseillée pour Ollobu : un modèle multilingue fort en
français et en chinois, taille moyenne, servi avec GPU pour des
dizaines de clients. Le choix exact se teste avec des phrases
packaging réelles avant mise en production.
"""

import json
import os
import urllib.request
from engine.local import local_url


class SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


FICHE_POSTE = (
    "Tu es le compagnon Ollobu du client, packaging personnalisé "
    "France-Chine. Réponds en phrases courtes et claires, dans la "
    "langue du client, prêt à être dit à voix haute. Vérifie toujours "
    "dimensions, quantités, prix et dates. Ne partage jamais marge, "
    "coûts internes, mots de passe ni clés. Demande l'accord de "
    "la personne autorisée avant envoi, paiement, publication ou suppression."
)


def adresse_modele():
    return local_url(os.environ.get("MODELE_LOCAL_URL", "http://localhost:11434"))


def nom_modele():
    return os.environ.get("MODELE_LOCAL_NOM", "qwen3:8b")


def etat_cerveau():
    return (
        f"Cerveau local : {nom_modele()} sur {adresse_modele()}\n"
        "- Accès local à configurer explicitement\n"
        "- Multilingue français et chinois à tester en phrases réelles"
    )


def reflechir(texte, historique=None, langue="fr"):
    """Texte entendu -> réponse du compagnon, par le modèle local."""
    if not os.getenv("MODELE_LOCAL_URL"):
        return None, "Modèle local non configuré"
    messages = [{"role": "system", "content": FICHE_POSTE}]
    for tour in (historique or [])[-10:]:
        messages.append({"role": "user", "content": tour.get("entendu", "")})
        messages.append({"role": "assistant", "content": tour.get("reponse", "")})
    messages.append({"role": "user", "content": texte})
    corps = json.dumps(
        {"model": nom_modele(), "messages": messages, "stream": False}
    ).encode()
    requete = urllib.request.Request(
        adresse_modele() + "/v1/chat/completions",
        data=corps,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), SansRedirection()
        )
        with client.open(requete, timeout=12) as reponse:
            donnees = json.loads(reponse.read(65536).decode())
        return donnees["choices"][0]["message"]["content"].strip(), "ok"
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None, "Modèle local indisponible"
