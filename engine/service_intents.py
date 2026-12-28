"""Finite read vocabulary. No side effects, arbitrary text, tenant or stored audio."""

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
