"""Optional first-party order desk. A receipt can never execute a mission."""

import re
import secrets
import time
from dataclasses import dataclass

from aiohttp import web

from .controls import normalize
from .metering import Meter, Plan
from .service_intents import STATUS, consultation

FOLLOW = {
    "fr": {"et maintenant", "et elle", "et ma dernière commande"},
    "en": {"and now", "what about it now"},
    "zh": {"现在呢", "那现在呢"},
}
REQUEST = {
    "fr": {"prépare un rappel", "prépare une relance", "prépare un rappel de relance"},
    "en": {"prepare a reminder", "prepare a follow up"},
    "zh": {"准备一个提醒", "准备提醒"},
}
REVIEW = {
    "fr": "Confirmez la relance dans vos missions. Aucun message envoyé.",
    "en": "Review the follow-up in your tasks. No message sent.",
    "zh": "请在任务中确认跟进。尚未发送消息。",
}
HELP = {
    "fr": "Vous pouvez demander où est votre commande.",
    "en": "You can ask where your order is.",
    "zh": "您可以查询订单状态。",
}
NAME = re.compile(r"[a-zA-Z0-9_-]{1,80}")


@dataclass(frozen=True)
class Member:
    tenant: str
    bot: str
    role: str
    order: str
    status: str
    daily_calls: int = 50

    def __post_init__(self):
        if (
            not all(NAME.fullmatch(v) for v in (self.tenant, self.bot, self.order))
            or self.role not in ("reader", "operator")
            or self.status not in STATUS
            or type(self.daily_calls) is not int
            or not 1 <= self.daily_calls <= 100000
        ):
            raise ValueError("Membre ou limites invalides")


class Workspace:
    """One stable account per person. Only server configuration maps identities."""

    def __init__(self, members, *, short_reads=False, clock=time.time, lookup=None):
        self.lookup = lookup
        self.members = {}
        self.plans = {}
        for account, config in members.items():
            fields = dict(config)
            plan = Plan.parse(fields.pop("plan")) if "plan" in fields else None
            member = Member(**fields)
            self.members[account] = member
            if self.plans.setdefault(member.tenant, plan) != plan:
                raise ValueError("Forfait incohérent pour cette entreprise")
        if not self.members or not all(NAME.fullmatch(a) for a in self.members):
            raise ValueError("Comptes invalides")
        limits = {}
        for m in self.members.values():
            if limits.setdefault(m.tenant, m.daily_calls) != m.daily_calls:
                raise ValueError("Quota incohérent pour cette entreprise")
        self.short_reads = short_reads
        self.clock = clock

    def bind(self, db, path, accounts):
        if set(self.members) != set(accounts):
            raise ValueError("Chaque compte doit être rattaché à une entreprise")
        self.db = db
        db.execute("ATTACH DATABASE ? AS desk", (path,))
        db.execute("PRAGMA desk.secure_delete=ON")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS desk.binding(account TEXT PRIMARY KEY, tenant TEXT);
        CREATE TABLE IF NOT EXISTS desk.usage(tenant TEXT,day INTEGER,calls INTEGER,
          PRIMARY KEY(tenant,day));
        CREATE TABLE IF NOT EXISTS desk.memory(tenant TEXT, account TEXT, bot TEXT,
          ref TEXT, expires INTEGER, PRIMARY KEY(tenant,account,bot));
        CREATE TABLE IF NOT EXISTS desk.missions(tenant TEXT, account TEXT, bot TEXT,
          id TEXT PRIMARY KEY, ref TEXT, state TEXT, expires INTEGER,
          UNIQUE(tenant,account,bot,ref));
        """)
        self.meter = Meter(db, self.plans, self.clock)
        with db:
            for a in self.members:
                self.claim(a)
        self.purge()

    def claim(self, account):
        tenant = self.members[account].tenant
        row = self.db.execute(
            "SELECT tenant FROM desk.binding WHERE account=?", (account,)
        ).fetchone()
        if row and row[0] != tenant:
            raise ValueError(
                "Changement d’entreprise interdit sans effacement du compte"
            )
        if not row:
            self.db.execute("INSERT INTO desk.binding VALUES(?,?)", (account, tenant))

    def purge(self):
        now = int(self.clock())
        with self.db:
            self.meter.purge(now)
            self.db.execute("DELETE FROM desk.usage WHERE day < ?", (now // 86400,))
            self.db.execute("DELETE FROM desk.missions WHERE expires<=?", (now,))
            self.db.execute(
                "UPDATE desk.memory SET ref=NULL,expires=NULL WHERE expires<=?", (now,)
            )

    def allows(self, account, bot):
        member = self.members.get(account)
        return bool(member and member.bot == bot)

    def scope(self, account, bot):
        if not self.allows(account, bot):
            raise PermissionError()
        m = self.members[account]
        return m, (m.tenant, account, bot)

    def can_decide_learning(self, account, bot, initial):
        """Only for this member's notebook, never another person's proposals."""
        member, _ = self.scope(account, bot)
        if (initial.tenant, initial.bot) != (member.tenant, member.bot):
            raise web.HTTPForbidden()
        return initial.role == member.role == "operator"

    def reserve(self, account):
        m = self.members[account]
        with self.db:
            row = self.db.execute(
                """INSERT INTO desk.usage VALUES (?,?,1)
                ON CONFLICT(tenant,day) DO UPDATE SET calls=calls+1 WHERE calls<?""",
                (m.tenant, int(self.clock()) // 86400, m.daily_calls),
            )
            if row.rowcount != 1:
                raise web.HTTPTooManyRequests(
                    text="Quota quotidien de l’entreprise atteint"
                )

    def memory(self, scope):
        return self.db.execute(
            """SELECT ref,expires FROM desk.memory
             WHERE tenant=? AND account=? AND bot=?""",
            scope,
        ).fetchone()

    async def status(self, account, m, lang):
        value = (
            m.status
            if self.lookup is None
            else await self.lookup(m.tenant, account, m.order)
        )
        # Revalidate a remote result after suspension. No free text crosses this boundary.
        current, _ = self.scope(account, m.bot)
        if current != m or not isinstance(value, str) or value not in STATUS:
            raise LookupError("Commande indisponible")
        return STATUS[value][lang]

    async def read(self, request):
        m, scope = self.scope(request.account, request.bot_id)
        lang = request.language
        phrase = normalize(request.text)
        if consultation(request.text, lang):
            return await self.status(request.account, m, lang)
        if phrase in FOLLOW[lang]:
            row = self.memory(scope)
            if row and row[0] == m.order and row[1] > self.clock():
                return await self.status(request.account, m, lang)
        if phrase in REQUEST[lang] and m.role == "operator":
            return REVIEW[lang]
        return HELP[lang]

    def acknowledge(self, request, spoken):
        """Only after server drain. Consent is a separate, authenticated operation."""
        m, scope = self.scope(request.account, request.bot_id)
        lang = request.language
        now = int(self.clock())
        with self.db:
            if consultation(request.text, lang) and spoken in {
                v[lang] for v in STATUS.values()
            }:
                self.db.execute(
                    """UPDATE desk.memory SET ref=?,expires=?
                   WHERE tenant=? AND account=? AND bot=?""",
                    (m.order, now + 86400, *scope),
                )
            if (
                m.role == "operator"
                and normalize(request.text) in REQUEST[lang]
                and spoken == REVIEW[lang]
            ):
                self.db.execute(
                    """INSERT INTO desk.missions VALUES(?,?,?,?,?,'review',?)
                    ON CONFLICT(tenant,account,bot,ref) DO UPDATE SET
                    id=excluded.id,state='review',expires=excluded.expires
                    WHERE expires<=?""",
                    (*scope, secrets.token_urlsafe(18), m.order, now + 600, now),
                )

    def erase(self, account):
        for table in ("memory", "missions", "binding"):
            self.db.execute(f"DELETE FROM desk.{table} WHERE account=?", (account,))

    def view(self, account, bot):
        m, scope = self.scope(account, bot)
        now = int(self.clock())
        row = self.memory(scope)
        usage = self.db.execute(
            "SELECT calls FROM desk.usage WHERE tenant=? AND day=?",
            (m.tenant, now // 86400),
        ).fetchone()
        missions = []
        if m.role == "operator":
            for key, state, expiry in self.db.execute(
                """SELECT id,state,expires FROM desk.missions
               WHERE tenant=? AND account=? AND bot=? AND ref=? AND expires>?""",
                (*scope, m.order, now),
            ):
                missions.append(
                    {
                        "id": key,
                        "state": state,
                        "expiresAt": expiry,
                        "order": m.order,
                        "kind": "internal_follow_up",
                    }
                )
        return {
            "role": m.role,
            "memory": row is not None,
            "canResume": bool(row and row[0] == m.order and row[1] > now),
            "callsRemaining": max(0, m.daily_calls - (usage[0] if usage else 0)),
            "missions": missions,
        }

    def change(self, account, bot, body):
        m, scope = self.scope(account, bot)
        if not isinstance(body, dict):
            raise web.HTTPBadRequest()
        act = body.get("action")
        with self.db:
            if body == {"action": "remember"}:
                self.db.execute(
                    "INSERT OR IGNORE INTO desk.memory VALUES(?,?,?,NULL,NULL)", scope
                )
            elif body == {"action": "forget"}:
                self.db.execute(
                    "DELETE FROM desk.memory WHERE tenant=? AND account=? AND bot=?",
                    scope,
                )
            elif (
                act in ("approve", "decline", "complete")
                and set(body) == {"action", "id"}
                and isinstance(body["id"], str)
                and len(body["id"]) == 24
            ):
                if m.role != "operator":
                    raise web.HTTPForbidden()
                now = int(self.clock())
                target = {"approve": "open", "decline": "declined", "complete": "done"}[
                    act
                ]
                required = "open" if act == "complete" else "review"
                updated = self.db.execute(
                    """UPDATE desk.missions SET state=?,expires=? WHERE
                    tenant=? AND account=? AND bot=? AND id=? AND ref=? AND state=? AND expires>?""",
                    (
                        target,
                        now + (604800 if target == "open" else 600),
                        *scope,
                        body["id"],
                        m.order,
                        required,
                        now,
                    ),
                )
                if not updated.rowcount:
                    raise web.HTTPConflict(
                        text="Proposition indisponible ou déjà traitée"
                    )
            else:
                raise web.HTTPBadRequest()
        return self.view(account, bot)
