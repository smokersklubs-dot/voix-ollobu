"""Optional, local monthly allowances for Workspace. No monetary transactions."""

import calendar
import time
from collections import Counter
from dataclasses import dataclass

from aiohttp import web


@dataclass(frozen=True)
class Plan:
    modes: tuple[str, ...]
    expires_at: int
    max_parallel: int
    monthly_sessions: int
    monthly_input_seconds: int
    monthly_preview_chars: int

    @classmethod
    def parse(cls, raw):
        if not isinstance(raw, dict):
            raise TypeError("Forfait invalide")
        try:
            plan = cls(**raw)
        except TypeError as exc:
            raise ValueError("Champs du forfait invalides") from exc
        modes = plan.modes
        if (
            not isinstance(modes, list)
            or not modes
            or any(m not in ("call", "preview", "dictation") for m in modes)
            or len(modes) != len(set(modes))
            or type(plan.expires_at) is not int
            or not 1 <= plan.expires_at <= 253402300799
            or type(plan.max_parallel) is not int
            or not 1 <= plan.max_parallel <= 100000
            or any(
                type(n) is not int or not 0 <= n <= 10**12
                for n in (
                    plan.monthly_sessions,
                    plan.monthly_input_seconds,
                    plan.monthly_preview_chars,
                )
            )
        ):
            raise ValueError("Modes, échéance ou plafonds invalides")
        return cls(**{**raw, "modes": tuple(sorted(modes))})


def period(now):
    current = time.gmtime(now)
    return current.tm_year * 12 + current.tm_mon - 1


def start(month):
    year, offset = divmod(month, 12)
    return calendar.timegm((year, offset + 1, 1, 0, 0, 0))


class Meter:
    """One event loop for admissions, a single durable row per tenant and month."""

    def __init__(self, db, plans, clock):
        self.db = db
        self.plans = plans
        self.clock = clock
        self.active = Counter()
        db.execute("""CREATE TABLE IF NOT EXISTS desk.traffic(
            tenant TEXT NOT NULL, month INTEGER NOT NULL,
            sessions INTEGER NOT NULL, seconds INTEGER NOT NULL, chars INTEGER NOT NULL,
            PRIMARY KEY(tenant,month))""")

    def purge(self, now):
        self.db.execute("DELETE FROM desk.traffic WHERE month < ?", (period(now) - 1,))

    def totals(self, tenant, month):
        row = self.db.execute(
            "SELECT sessions,seconds,chars FROM desk.traffic WHERE tenant=? AND month=?",
            (tenant, month),
        ).fetchone()
        return row

    def report(self, member, *, previous=False):
        if member.role != "operator":
            raise web.HTTPForbidden()
        tenant = member.tenant
        plan = self.plans[tenant]
        if plan is None:
            raise web.HTTPNotFound()
        now = self.clock()
        month = period(now) - int(previous)
        row = self.totals(tenant, month)
        if previous:
            if row is None:
                # A missing statement is not proof of no activity.
                raise web.HTTPNotFound()
            return {
                "periodStart": start(month),
                "periodEnd": start(month + 1),
                "sessions": row[0],
                "inputSecondsStarted": row[1],
                "previewCharacters": row[2],
            }
        sessions, seconds, chars = row or (0, 0, 0)

        def budget(used, limit):
            return {"used": used, "limit": limit, "remaining": max(0, limit - used)}

        return {
            "periodStart": start(month),
            "periodEnd": start(month + 1),
            "expiresAt": plan.expires_at,
            "expired": now >= plan.expires_at,
            "modes": list(plan.modes),
            "concurrent": budget(self.active[tenant], plan.max_parallel),
            "sessions": budget(sessions, plan.monthly_sessions),
            "inputSecondsStarted": budget(seconds, plan.monthly_input_seconds),
            "previewCharacters": budget(chars, plan.monthly_preview_chars),
        }

    def authorize(self, member, mode):
        tenant = member.tenant
        plan = self.plans[tenant]
        if plan is None:
            return None
        now = self.clock()
        if now >= plan.expires_at or mode not in plan.modes:
            raise web.HTTPForbidden(text="Accès vocal expiré ou mode non autorisé")
        month = period(now)
        sessions, seconds, chars = self.totals(tenant, month) or (0, 0, 0)
        if self.active[tenant] >= plan.max_parallel:
            raise web.HTTPTooManyRequests(text="Limite de sessions simultanées")
        if (
            sessions >= plan.monthly_sessions
            or (mode == "preview" and chars >= plan.monthly_preview_chars)
            or (mode != "preview" and seconds >= plan.monthly_input_seconds)
        ):
            raise web.HTTPTooManyRequests(text="Quota mensuel de l’entreprise atteint")
        return plan

    def debit(self, tenant, plan, *, sessions=0, seconds=0, chars=0):
        """Check only the unit being debited. A last session can still receive PCM."""
        now = self.clock()
        if now >= plan.expires_at:
            raise web.HTTPForbidden()
        month = period(now)
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO desk.traffic VALUES (?,?,0,0,0)", (tenant, month)
            )
            updated = self.db.execute(
                """UPDATE desk.traffic SET sessions=sessions+?,seconds=seconds+?,chars=chars+?
                   WHERE tenant=? AND month=?
                   AND (?=0 OR sessions+?<=?)
                   AND (?=0 OR seconds+?<=?)
                   AND (?=0 OR chars+?<=?)""",
                (
                    sessions,
                    seconds,
                    chars,
                    tenant,
                    month,
                    sessions,
                    sessions,
                    plan.monthly_sessions,
                    seconds,
                    seconds,
                    plan.monthly_input_seconds,
                    chars,
                    chars,
                    plan.monthly_preview_chars,
                ),
            )
            if updated.rowcount != 1:
                raise web.HTTPTooManyRequests(
                    text="Quota mensuel de l’entreprise atteint"
                )
        return month

    def admit(self, member, mode):
        plan = self.authorize(member, mode)
        if plan is None:
            return None
        month = self.debit(member.tenant, plan, sessions=1)
        self.active[member.tenant] += 1
        return Admission(self, member.tenant, plan, month)


@dataclass
class Admission:
    meter: Meter
    tenant: str
    plan: Plan
    month: int
    samples_left: int = 0

    def input(self, size):
        # Only unmuted, valid mono PCM16 reaches this method. Start a second
        # before forwarding its first sample, even for a fractional packet.
        if period(self.meter.clock()) != self.month:
            self.samples_left = 0
        count = size // 2
        if count > self.samples_left:
            self.month = self.meter.debit(self.tenant, self.plan, seconds=1)
            self.samples_left += 16000
        self.samples_left -= count

    def preview(self, text):
        self.meter.debit(self.tenant, self.plan, chars=len(text.strip()))

    def release(self):
        self.meter.active[self.tenant] -= 1
