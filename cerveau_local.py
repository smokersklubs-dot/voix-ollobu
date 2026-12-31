"""Cerveau local : modèle IA open source sur le serveur Ollobu.

Choix de Bernard, 28 décembre 2026 : confidentialité d'abord,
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

FICHE_POSTE = (
    "Tu es le compagnon Ollobu de Bernard, packaging personnalisé "
    "France-Chine. Réponds en phrases courtes et claires, dans la "
    "langue du client, prêt à être dit à voix haute. Vérifie toujours "
    "dimensions, quantités, prix et dates. Ne partage jamais marge, "
    "coûts internes, mots de passe ni clés. Demande l'accord de "
    "Bernard avant envoi, paiement, publication ou suppression."
)


def adresse_modele():
    return os.environ.get("MODELE_LOCAL_URL", "http://localhost:11434").rstrip("/")


def nom_modele():
    # Choix de Bernard, 28 décembre 2026 : Qwen3 8B en CPU, sans GPU
    return os.environ.get("MODELE_LOCAL_NOM", "qwen3:8b")


def etat_cerveau():
    return (f"Cerveau local : {nom_modele()} sur {adresse_modele()}\n"
            "- Confidentialité : rien ne sort du serveur\n"
            "- Multilingue français et chinois à tester en phrases réelles")


def reflechir(texte, historique=None, langue="fr"):
    """Texte entendu -> réponse du compagnon, par le modèle local."""
    messages = [{"role": "system", "content": FICHE_POSTE}]
    for tour in (historique or [])[-10:]:
        messages.append({"role": "user", "content": tour.get("entendu", "")})
        messages.append({"role": "assistant", "content": tour.get("reponse", "")})
    messages.append({"role": "user", "content": texte})
    corps = json.dumps({"model": nom_modele(), "messages": messages,
                        "stream": False}).encode()
    requete = urllib.request.Request(
        adresse_modele() + "/v1/chat/completions", data=corps,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(requete, timeout=120) as reponse:
            donnees = json.loads(reponse.read().decode())
        texte_reponse = donnees["choices"][0]["message"]["content"]
        if donnees.get("error") or not isinstance(texte_reponse, str) or not texte_reponse.strip():
            return None, "Réponse du modèle vide ou invalide."
        return texte_reponse.strip(), "ok"
    except Exception as erreur:
        return None, (f"Cerveau local injoignable à {adresse_modele()} : "
                      f"{erreur}. Lance le modèle local sur le serveur.")
