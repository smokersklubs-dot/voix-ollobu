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


_SHIPMENT = r"(?:ma commande|mon colis|ma livraison|mon envoi)(?: (?:(?:n|numéro) )?\d{1,20})?"
_ASK = r"(?:(?:peux tu|tu peux|pouvez vous) (?:me )?(?:dire|confirmer) |tu sais )?"
_TRACKING = re.compile(
    _ASK + r"(?:"
    r"(?:(?:est ce que|si) )?" + _SHIPMENT + r" (?:"
    r"(?:est|a)(?: elle| il| t il| t elle)? (?:déjà )?(?:été )?"
    r"(?:(?:parti|expédié|envoyé|livré|arrivé|validé|préparé)e?|en route|en retard|en transit|ou|où)"
    r"|(?:arrive|sera livré[e]?) quand)"
    r"|(?:ou|où) (?:est|en est|se trouve) " + _SHIPMENT +
    r"|(?:quel est )?(?:le statut|le suivi|la date de livraison) de " + _SHIPMENT +
    r"|(?:quand|à quelle heure) (?:arrive |va arriver |vais je recevoir |je vais recevoir |"
    r"sera livrée? )" + _SHIPMENT +
    r"|(?:quand|à quelle heure) " + _SHIPMENT + r" (?:arrive|va arriver|sera livrée?)"
    r")(?: s il (?:te|vous) plaît)?"
)


def tracking_question(text):
    """Unconnected fallback only. Never expand the host permission vocabulary."""
    question = normalize(text)
    return len(question) <= 160 and (
        consultation(text, "fr") or bool(_TRACKING.fullmatch(question))
    )
