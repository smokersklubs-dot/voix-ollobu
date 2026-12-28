"""Read-only demo host. Only the server identity selects the order."""

import re
import sqlite3

from engine.host import FinalTurn

QUESTIONS = {
    "fr": {
        "où est ma commande",
        "quel est le statut de ma commande",
        "où en est ma commande",
    },
    "en": {"where is my order", "where's my order", "what is the status of my order"},
    "zh": {"我的订单在哪里", "我的订单在哪儿", "我的订单到哪了"},
}
STATUS = {
    "packed": {
        "fr": "Votre commande est prête.",
        "en": "Your order is ready.",
        "zh": "您的订单已备好。",
    },
    "shipped": {
        "fr": "Votre commande est en route.",
        "en": "Your order is on its way.",
        "zh": "您的订单已发货。",
    },
}
HELP = {
    "fr": "Je peux consulter le statut de votre commande.",
    "en": "I can check the status of your order.",
    "zh": "我可以查询您的订单状态。",
}


class OrderDesk:
    def __init__(self):
        # Fictional tenants share a bot name. Only a fixed server-side query may read.
        self.permissions = {("alpha", "support"), ("beta", "support")}
        self.db = sqlite3.connect(":memory:")
        self.db.execute(
            "CREATE TABLE orders(owner TEXT PRIMARY KEY, status TEXT NOT NULL)"
        )
        self.db.executemany(
            "INSERT INTO orders VALUES (?,?)",
            [("alpha", "packed"), ("beta", "shipped")],
        )
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")

    def close(self):
        self.db.close()

    def allows(self, account: str, bot_id: str) -> bool:
        return (account, bot_id) in self.permissions

    async def read(self, request: FinalTurn) -> str:
        if not self.allows(request.account, request.bot_id):
            raise PermissionError()
        phrase = re.sub(
            r"[.?!。？！,，]+$", "", request.text.strip().casefold()
        ).strip()
        if phrase not in QUESTIONS[request.language]:
            return HELP[request.language]
        row = self.db.execute(
            "SELECT status FROM orders WHERE owner=?", (request.account,)
        ).fetchone()
        if row is None:
            raise LookupError()
        return STATUS[row[0]][request.language]
