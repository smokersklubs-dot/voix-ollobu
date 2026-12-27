"""Qualité sans défaut : contrôles automatiques avant chaque livraison.

Aucun outil n'est parfait par magie. Il le devient par contrôles :
tests automatiques, phrases réelles par langue, latence mesurée,
erreurs journalisées, et rien annoncé aux clients avant d'être testé.
"""
import time

PHRASES_TEST = {
    "fr": "Bonjour, votre commande de cinq cents boîtes est prête.",
    "zh": "您好，您的五百个盒子订单已经准备好了。",
    "en": "Hello, your order of five hundred boxes is ready.",
    "es": "Hola, su pedido de quinientas cajas está listo.",
    "de": "Hallo, Ihre Bestellung von fünfhundert Schachteln ist bereit.",
}


def verifier_phrases():
    """Chaque langue prête a ses phrases de test réelles."""
    from langues import langues_pretes
    manquantes = [c for c in langues_pretes() if c not in PHRASES_TEST]
    return {"phrases_presentes": sorted(PHRASES_TEST),
            "langues_sans_phrase": manquantes}


def mesurer_latence(fonction, *args):
    debut = time.time()
    resultat = fonction(*args)
    return resultat, round(time.time() - debut, 3)


def rapport_qualite():
    from langues import decrire_langues
    phrases = verifier_phrases()
    lignes = [
        "Rapport qualité moteur vocal Ollobu",
        decrire_langues(),
        f"Phrases de test : {', '.join(phrases['phrases_presentes'])}",
    ]
    if phrases["langues_sans_phrase"]:
        lignes.append("À compléter avant annonce client, phrases manquantes : "
                      + ", ".join(phrases["langues_sans_phrase"]))
    lignes.append("Objectif latence appel : première phrase sous une seconde.")
    lignes.append("Règle : rien n'est annoncé parfait avant test réel par langue.")
    return "\n".join(lignes)
