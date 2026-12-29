"""Finite read vocabulary. No side effects, arbitrary text, tenant or stored audio."""

import re

from .controls import normalize

QUERIES = {
    "fr": {
        "où est ma commande",
        "où en est ma commande",
        "quel est le statut de ma commande",
        "ou est ma commande",
        "ou en est ma commande",
        "quelle est le statut de ma commande",
    },
    "en": {"where is my order", "where s my order", "what is the status of my order"},
    "zh": {"我的订单在哪里", "我的订单在哪儿", "我的订单到哪了"},
}
STATUS = {
    "packed": {"fr": "Prête.", "en": "Ready.", "zh": "已备好。"},
    "shipped": {"fr": "Expédiée.", "en": "Shipped.", "zh": "已发货。"},
    "pending": {"fr": "En préparation.", "en": "In preparation.", "zh": "准备中。"},
}


def consultation(text, lang):
    candidate = normalize(text)
    if lang == "zh":
        candidate = candidate.replace(" ", "")
    return candidate in QUERIES.get(lang, ())


def tracking_question(text):
    """Recognize common French status questions without enabling host actions."""
    question = normalize(text)
    if len(question) > 160:
        return False
    return consultation(text, "fr") or bool(re.fullmatch(
        r"(?:(?:est ce que |peux tu (?:me )?(?:dire|confirmer) si )?"
        r"(?:ma commande|mon colis|ma livraison|mon envoi) "
        r"(?:(?:est|a)(?: elle| il| t il| t elle)? (?:déjà )?(?:été )?"
        r"(?:parti|expédié|envoyé|livré|arrivé|validé|préparé)e?)"
        r"|(?:ou|où) (?:est|en est|se trouve) (?:mon colis|ma livraison|mon envoi))"
        r"(?: s il (?:te|vous) plaît)?", question,
    ))
