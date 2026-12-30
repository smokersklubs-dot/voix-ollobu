"""Opt-in feedback for the existing voice session. Never store transcripts or audio."""

import json
import re
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone

from .controls import RESPONSES

DAY = 86400
LANGS = ("fr", "en", "zh")
MODES = ("call", "dictation")
MIN_PROOFS = 3
MIN_SAMPLE = 5
LABELS = {
    "incorrect": "Signaler que la correction automatique est erronée",
    "dupont": "Écrire « Dupont » après un indice de commande",
    "foil": "Corriger « d'or ure » en « dorure » dans une commande",
    "mount": "Écrire « contrecollage » dans un contexte packaging",
    "stamp": "Écrire « foil stamping » pour une finition d’emballage",
    "hotfoil": "Corriger « 烫筋 » en « 烫金 » pour la dorure",
    "film": "Corriger « 覆模 » en « 覆膜 » pour le pelliculage",
    "packaging": "Activer le vocabulaire packaging pour la reconnaissance et la diction",
    "language": "Prévoir un essai d’écoute et de transcription dans cette langue",
    "cache": "Réutiliser en mémoire les réponses fixes d’aide et de contrôle audio entre appels",
    "latency": "Examiner les délais supérieurs à une seconde sur ce parcours",
}
# Only registered patterns can cause a change. No replacement supplied by a client.
_CONTEXT = re.compile(
    r"\b(?:commandes?|bo[iî]tes?|devis|client[e]?s?|livraisons?|dossiers?|factures?|"
    r"emballages?|échantillons?|colis|cartons?|sachets?|packaging|dorure|pelliculage|grammage|contrecollage)\b",
    re.I,
)
_TERMS = {
    "fr": _CONTEXT,
    "en": re.compile(
        r"\b(?:order|packaging|boxes|lamination|embossing|foil|carton|grammage)\b", re.I
    ),
    "zh": re.compile("订单|訂單|包装|包裝|烫金|燙金|覆膜|克重|裱纸|裱紙"),
}
_SENSITIVE = re.compile(
    r"[€$¥£%]|\b(?:prix|tarifs?|marges?|coûts?|euros?|dollars?|yuans?|secret[s]?|clé[s]?|"
    r"partag\w*|autorisa\w*|mot de passe|password|token|key|margin|price|cost|share|permissions?)\b|"
    r"价格|成本|利润|密码|秘钥|密钥|分享|授权|权限",
    re.I,
)
_RULES = {
    "dupont": (
        "fr",
        re.compile(
            r"(?P<prefix>\b(?:bo[iî]tes?(?:\s+rigides?)?(?:\s+avec\s+dorures?)?\s+pour\s+|"
            r"(?:commande|client|cliente|devis|dossier|facture|livraison|colis|"
            r"échantillon|boîtes?|emballages?)\s+(?:(?:pour|de|au|du client|pour le client)\s+)?))"
            r"du\s+pont\b(?=\s*(?:$|[.,!?:;…]|(?:est|a|avec|pour|en|sur|sera)\b))",
            re.I,
        ),
        "Dupont",
    ),
    "mount": (
        "fr",
        re.compile(r"(?P<prefix>\b)contre[ -]collage\b", re.I),
        "contrecollage",
    ),
    "stamp": (
        "en",
        re.compile(r"(?P<prefix>\b)foyle stamping\b", re.I),
        "foil stamping",
    ),
    "hotfoil": ("zh", re.compile(r"(?P<prefix>)烫筋"), "烫金"),
    "film": ("zh", re.compile(r"(?P<prefix>)覆模"), "覆膜"),
    "foil": ("fr", re.compile(r"(?P<prefix>\b)d['’]or\s+ure\b", re.I), "dorure"),
}


class Conflict(Exception):
    """The operation no longer matches the state that the user reviewed."""


def code():
    return secrets.token_hex(16)


def iso(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")


def _stats(data, lang, mode):
    rated = [o["satisfied"] for o in data if o["satisfied"] is not None]
    delays = [o["ms"] for o in data if o["ms"] is not None]
    return dict(
        lang=lang,
        mode=mode,
        turns=len(data),
        ratings=len(rated),
        positive=sum(rated),
        corrections=sum(bool(o["correction"]) for o in data),
        measured=len(delays),
        latencyMs=round(sum(delays) / len(delays), 1) if delays else None,
    )


def _regressed(before, after):
    if min(before["turns"], after["turns"]) < MIN_SAMPLE:
        return False
    if (
        after["corrections"] / after["turns"] - before["corrections"] / before["turns"]
        >= 0.2 - 1e-9
    ):
        return True
    if min(before["ratings"], after["ratings"]) >= MIN_SAMPLE:
        if (
            before["positive"] / before["ratings"]
            - after["positive"] / after["ratings"]
            >= 0.2 - 1e-9
        ):
            return True
    if min(before["measured"], after["measured"]) >= MIN_SAMPLE:
        old = before["latencyMs"]
        return after["latencyMs"] > old + max(250, old * 0.30)
    return False


@dataclass(frozen=True)
class Snapshot:
    revision: str
    active: frozenset


class Learning:
    """One attached SQLite database, on the same connection as the preference store."""

    def __init__(self, db, path, clock=time.time):
        self.db = db
        self.clock = clock
        self.phrases = OrderedDict()
        db.execute("ATTACH DATABASE ? AS learn", (path,))
        db.execute("PRAGMA learn.secure_delete=ON")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS learn.scopes(
          account TEXT, bot TEXT, revision TEXT NOT NULL, PRIMARY KEY(account,bot));
        CREATE TABLE IF NOT EXISTS learn.locale(
          account TEXT, bot TEXT, lang TEXT, settings TEXT, PRIMARY KEY(account,bot,lang));
        CREATE TABLE IF NOT EXISTS learn.observations(
          account TEXT, bot TEXT, id TEXT, revision TEXT, at REAL, lang TEXT, mode TEXT,
          domain INTEGER, candidates TEXT, applied TEXT, correction TEXT, satisfied INTEGER,
          ms REAL, PRIMARY KEY(account,bot,id));
        CREATE INDEX IF NOT EXISTS learn.by_time ON observations(account,bot,at DESC);
        CREATE TABLE IF NOT EXISTS learn.proposals(
          account TEXT, bot TEXT, id TEXT, lang TEXT, mode TEXT, rule TEXT, status TEXT,
          proofs INTEGER, baseline TEXT, outcome TEXT, trial TEXT, automatic INTEGER DEFAULT 0,
          PRIMARY KEY(account,bot,id), UNIQUE(account,bot,lang,mode,rule));
        """)
        self.purge()

    async def refresh(self):
        # Daily sweep even if the notebook was left closed. No tenant aggregation.
        import asyncio

        for account, bot in self.db.execute(
            "SELECT account,bot FROM learn.scopes"
        ).fetchall():
            scope = self.scope(account, bot)
            if scope.revision():
                with self.db:
                    scope._generate(scope._events(7))
            await asyncio.sleep(0)

    def purge(self):
        with self.db:
            self.db.execute(
                "DELETE FROM learn.observations WHERE at < ?",
                (self.clock() - 30 * DAY,),
            )

    def scope(self, account, bot):
        return Scope(self, account, bot)

    def forget_audio(self, account, bot=None):
        for key in list(self.phrases):
            if key[0] == account and (bot is None or key[1] == bot):
                del self.phrases[key]

    def erase(self, account, bot=None):
        self.forget_audio(account, bot)
        where = "account=?" if bot is None else "account=? AND bot=?"
        args = (account,) if bot is None else (account, bot)
        for table in ("observations", "proposals", "scopes", "locale"):
            self.db.execute(f"DELETE FROM learn.{table} WHERE {where}", args)


class Scope:
    def __init__(self, owner, account, bot):
        self.owner, self.db, self.key = owner, owner.db, (account, bot)

    def query(self, query, *args):
        return self.db.execute(query, (*self.key, *args))

    def revision(self):
        row = self.query(
            "SELECT revision FROM learn.scopes WHERE account=? AND bot=?"
        ).fetchone()
        return row[0] if row else None

    def snapshot(self):
        revision = self.revision()
        if not revision:
            return None
        active = self.query("""SELECT lang,mode,rule FROM learn.proposals
            WHERE account=? AND bot=? AND status IN ('trial','kept')""")
        return Snapshot(revision, frozenset(active))

    def glossary(self, snap, lang, mode):
        if (
            snap
            and (lang, mode, "packaging") in snap.active
            and snap.revision == self.revision()
        ):
            return {"glossary": "packaging"}
        return {}

    def fixed_audio(self, snap, lang, key, *, save=None, oid=None):
        # The cache contains only immutable public prompts, never arbitrary replies.
        if (
            not snap
            or (lang, "call", "cache") not in snap.active
            or key[3] not in RESPONSES.get(lang, {}).values()
            or snap.revision != self.revision()
        ):
            return None
        cache = self.owner.phrases
        full_key = (*self.key, snap.revision, lang, key)
        if save is not None:
            cache[full_key] = tuple(save)
            if len(cache) > 16:
                cache.popitem(last=False)
            return None
        if full_key not in cache:
            return None
        cache.move_to_end(full_key)
        if oid:
            with self.db:
                row = self.query(
                    "SELECT applied FROM learn.observations WHERE account=? AND bot=? AND id=?",
                    oid,
                ).fetchone()
                if row and "cache" not in (rules := json.loads(row[0])):
                    self.query(
                        "UPDATE learn.observations SET applied=?3 WHERE account=?1 AND bot=?2 AND id=?4",
                        json.dumps(rules + ["cache"]),
                        oid,
                    )
        return cache[full_key]

    def preferences(self, lang):
        row = self.query(
            "SELECT settings FROM learn.locale WHERE account=? AND bot=? AND lang=?",
            lang,
        ).fetchone()
        return json.loads(row[0]) if row else {}

    def save_preferences(self, prefs):
        if self.revision() and prefs.get("lang") in (*LANGS, "auto"):
            allowed = {
                k: prefs[k]
                for k in ("voice", "lang", "style", "speed", "profile")
                if k in prefs
            }
            self.query(
                "INSERT OR REPLACE INTO learn.locale VALUES(?,?,?,?)",
                prefs["lang"],
                json.dumps(allowed),
            )

    @staticmethod
    def transform(snap, text, lang, mode):
        if not snap or lang not in LANGS or mode not in MODES:
            return text, False, [], []
        domain = bool(_TERMS[lang].search(text)) and not _SENSITIVE.search(text)
        candidates, applied = [], []
        if domain:
            for rule, (language, pattern, replacement) in _RULES.items():
                if lang == language and pattern.search(text):
                    if (lang, mode, rule) in snap.active:
                        text = pattern.sub(lambda m: m["prefix"] + replacement, text)
                        applied.append(rule)
                    else:
                        candidates.append(rule)
        return text, domain, candidates, applied

    def observe(self, snap, text, lang, mode, ms=None, glossary_used=False):
        if (
            not snap
            or lang not in LANGS
            or mode not in MODES
            or snap.revision != self.revision()
        ):
            return text, None
        text, domain, candidates, applied = self.transform(snap, text, lang, mode)
        if applied:
            candidates.append("incorrect")
        if glossary_used and (lang, mode, "packaging") in snap.active:
            applied.append("packaging")
        oid, now = code(), self.owner.clock()
        with self.db:
            self.query(
                """INSERT INTO learn.observations VALUES (?,?,?,?,?,?,?,?,?,?,NULL,NULL,?)""",
                oid,
                snap.revision,
                now,
                lang,
                mode,
                int(domain),
                json.dumps(candidates),
                json.dumps(applied),
                ms,
            )
            # Bound a single notebook even when the caller uses long-running dictation.
            self.query(
                """DELETE FROM learn.observations WHERE account=? AND bot=? AND
                        (at<? OR rowid IN (SELECT rowid FROM learn.observations
                        WHERE account=? AND bot=? ORDER BY at DESC,rowid DESC LIMIT -1 OFFSET 2048))""",
                now - 30 * DAY,
                *self.key,
            )
            self._monitor()
        return text, oid

    def rendered(self, oid, ms):
        if not oid or ms is None:
            return
        with self.db:
            self.query(
                """UPDATE learn.observations SET ms=?3 WHERE account=?1 AND bot=?2
                     AND id=?4 AND mode='call' AND ms IS NULL""",
                ms,
                oid,
            )
            self._monitor()

    def _events(self, days=30):
        cur = self.query(
            """SELECT id, revision, at, lang, mode, domain, candidates, applied,
                        correction, satisfied, ms FROM learn.observations
                        WHERE account=? AND bot=? AND at>=? ORDER BY at DESC,rowid DESC""",
            self.owner.clock() - days * DAY,
        )
        names = [col[0] for col in cur.description]
        return [dict(zip(names, row)) for row in cur]

    def _proposals(self):
        cur = self.query("""SELECT id,lang,mode,rule,status,proofs,baseline,outcome,trial,automatic
                     FROM learn.proposals WHERE account=? AND bot=? ORDER BY rowid DESC""")
        names = [col[0] for col in cur.description]
        return [dict(zip(names, row)) for row in cur]

    def _generate(self, events):
        # Evidence is counted once per distinct server-originated turn.
        counts = {}
        start = self.owner.clock() - 7 * DAY
        for o in events:
            if o["at"] < start:
                continue
            for key, yes in (
                (o["correction"], o["correction"] in _RULES),
                ("packaging", o["domain"]),
                ("language", o["satisfied"] == 0),
                ("cache" if o["mode"] == "call" else "latency", (o["ms"] or 0) > 1000),
            ):
                if yes:
                    k = o["lang"], o["mode"], key
                    counts[k] = counts.get(k, 0) + 1
        for (lang, mode, rule), n in counts.items():
            if n >= MIN_PROOFS:
                self.query(
                    """INSERT INTO learn.proposals(account,bot,id,lang,mode,rule,status,proofs)
                     VALUES(?,?,?,?,?,?,'pending',?) ON CONFLICT(account,bot,lang,mode,rule)
                     DO UPDATE SET proofs=excluded.proofs WHERE status='pending' AND proofs<>excluded.proofs""",
                    code(),
                    lang,
                    mode,
                    rule,
                    n,
                )
        for p in self._proposals():
            if (
                p["status"] == "pending"
                and counts.get((p["lang"], p["mode"], p["rule"]), 0) < MIN_PROOFS
            ):
                self.query(
                    "DELETE FROM learn.proposals WHERE account=? AND bot=? AND id=?",
                    p["id"],
                )

    @staticmethod
    def _cohort(events, p, rev):
        # Irrelevant turns must not let the user keep a change that never ran.
        scope = (p["lang"], p["mode"])
        trial = p["trial"] == rev
        eligible = []
        for o in events:
            if o["revision"] != rev or (o["lang"], o["mode"]) != scope:
                continue
            rule = p["rule"]
            if rule in _RULES:
                if rule not in json.loads(o["applied"] if trial else o["candidates"]):
                    continue
            elif rule == "packaging":
                if trial and rule not in json.loads(o["applied"]):
                    continue
                if not trial and not o["domain"]:
                    continue
            elif rule == "cache" and (
                o["ms"] is None or (trial and rule not in json.loads(o["applied"]))
            ):
                continue
            eligible.append(o)
        return _stats(eligible, *scope)

    def _finish(self, p, outcome, status, automatic=False):
        self.owner.forget_audio(*self.key)
        self.query(
            """UPDATE learn.proposals SET status=?3, outcome=?4, automatic=?5
                WHERE account=?1 AND bot=?2 AND id=?6""",
            status,
            json.dumps(outcome),
            int(automatic),
            p["id"],
        )
        self.query(
            "UPDATE learn.scopes SET revision=?3 WHERE account=?1 AND bot=?2", code()
        )

    def _monitor(self):
        for p in self._proposals():
            if p["status"] == "trial":
                after = self._cohort(self._events(), p, p["trial"])
                if _regressed(json.loads(p["baseline"]), after):
                    self._finish(p, after, "rolled_back", True)
                break

    def _feedback(self, data, rev):
        if not ({"satisfied", "correction"} & data.keys()) or data.keys() - {
            "action",
            "id",
            "satisfied",
            "correction",
        }:
            raise ValueError("feedback")
        if "satisfied" in data and type(data["satisfied"]) is not bool:
            raise ValueError("rating")
        if "correction" in data and data["correction"] not in (*_RULES, "incorrect"):
            raise ValueError("rule")
        row = self.query(
            """SELECT candidates,correction,satisfied FROM learn.observations
                   WHERE account=? AND bot=? AND id=? AND revision=? AND at>=?""",
            data["id"],
            rev,
            self.owner.clock() - 7 * DAY,
        ).fetchone()
        if row is None:
            raise Conflict
        allowed, old, score = row
        if ("satisfied" in data and score is not None) or (
            "correction" in data
            and (old is not None or data["correction"] not in json.loads(allowed))
        ):
            raise Conflict
        self.query(
            """UPDATE learn.observations SET correction=?3,satisfied=?4
                   WHERE account=?1 AND bot=?2 AND id=?5""",
            data.get("correction", old),
            data.get("satisfied", score),
            data["id"],
        )
        self._monitor()

    def _decision(self, action, oid, rev):
        events = self._events()
        self._generate(events)
        proposals = self._proposals()
        p = next((p for p in proposals if p["id"] == oid), None)
        if not p:
            raise Conflict
        status = p["status"]
        if action in ("accept", "reject") and status == "pending":
            self.query(
                "UPDATE learn.proposals SET status=?3 WHERE account=?1 AND bot=?2 AND id=?4",
                "accepted" if action == "accept" else "rejected",
                oid,
            )
        elif (
            action == "apply"
            and status == "accepted"
            and p["rule"] not in ("language", "latency")
        ):
            if any(row["status"] == "trial" for row in proposals):
                raise Conflict
            baseline = self._cohort(events, p, rev)
            if baseline["turns"] < MIN_PROOFS:
                raise Conflict
            self.owner.forget_audio(*self.key)
            new = code()
            self.query(
                """UPDATE learn.proposals SET status='trial',baseline=?3,trial=?4
                          WHERE account=?1 AND bot=?2 AND id=?5""",
                json.dumps(baseline),
                new,
                oid,
            )
            self.query(
                "UPDATE learn.scopes SET revision=?3 WHERE account=?1 AND bot=?2", new
            )
        elif action in ("keep", "rollback") and status in ("trial", "kept"):
            if status == "kept" and (
                action == "keep" or any(row["status"] == "trial" for row in proposals)
            ):
                raise Conflict
            after = (
                self._cohort(events, p, p["trial"])
                if status == "trial"
                else json.loads(p["outcome"])
            )
            if action == "keep" and after["turns"] < MIN_SAMPLE:
                raise Conflict
            self._finish(p, after, "kept" if action == "keep" else "rolled_back")
        else:
            raise Conflict

    def update(self, data, *, can_decide=True):
        if not isinstance(data, dict):
            raise ValueError("object")
        action = data.get("action")
        # Consent, feedback, refusal, withdrawal and erasure remain personal.
        # Deny positive decisions before inspecting an ID or mutating evidence.
        if action in ("accept", "apply", "keep") and can_decide is not True:
            raise PermissionError()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            rev = self.revision()
            if action in ("enable", "erase") and set(data) == {"action"}:
                if action == "erase":
                    self.owner.erase(*self.key)
                elif not rev:
                    self.query("INSERT INTO learn.scopes VALUES(?,?,?)", code())
            elif not isinstance(data.get("id"), str) or not re.fullmatch(
                "[0-9a-f]{32}", data["id"]
            ):
                raise ValueError("id")
            elif not rev:
                raise Conflict
            elif action == "feedback":
                self._feedback(data, rev)
            elif action in ("accept", "reject", "apply", "rollback", "keep") and set(
                data
            ) == {"action", "id"}:
                self._decision(action, data["id"], rev)
            else:
                raise ValueError("action")
        return self.report(can_decide=can_decide)

    def report(self, *, can_decide=True):
        rev, now = self.revision(), self.owner.clock()
        result = dict(
            enabled=bool(rev),
            canDecide=can_decide is True,
            scope=self.key[1],
            weekly=[],
            monthly=[],
            recent=[],
            proposals=[],
        )
        if not rev:
            return result
        events = self._events()
        with self.db:
            self._generate(events)
        for key, days in [("weekly", 7), ("monthly", 30)]:
            window = [o for o in events if o["at"] >= now - days * DAY]
            for lang, mode in sorted({(o["lang"], o["mode"]) for o in window}):
                group = [o for o in window if (o["lang"], o["mode"]) == (lang, mode)]
                result[key].append(_stats(group, lang, mode))
        for o in events[:10]:
            editable = o["revision"] == rev and o["at"] >= now - 7 * DAY
            result["recent"].append(
                dict(
                    id=o["id"],
                    at=iso(o["at"]),
                    lang=o["lang"],
                    mode=o["mode"],
                    latencyMs=o["ms"],
                    satisfied=bool(o["satisfied"])
                    if o["satisfied"] is not None
                    else None,
                    correction=o["correction"],
                    editable=editable,
                    candidates=[
                        dict(id=k, label=LABELS[k]) for k in json.loads(o["candidates"])
                    ]
                    if editable
                    else [],
                    applied=[LABELS[k] for k in json.loads(o["applied"])],
                )
            )
        proposals = self._proposals()
        busy = any(p["status"] == "trial" for p in proposals)
        for p in proposals:
            status = p["status"]
            kind = (
                "correction"
                if p["rule"] in _RULES
                else "vocabulary"
                if p["rule"] == "packaging"
                else p["rule"]
            )
            baseline = json.loads(p["baseline"]) if p["baseline"] else None
            after = (
                self._cohort(events, p, p["trial"])
                if status == "trial"
                else (json.loads(p["outcome"]) if p["outcome"] else None)
            )
            result["proposals"].append(
                dict(
                    id=p["id"],
                    lang=p["lang"],
                    mode=p["mode"],
                    kind=kind,
                    label=LABELS[p["rule"]],
                    proofs=p["proofs"],
                    status=status,
                    before=baseline,
                    after=after,
                    automatic=bool(p["automatic"]),
                    canApply=can_decide is True
                    and status == "accepted"
                    and kind in ("correction", "vocabulary", "cache")
                    and not busy
                    and self._cohort(events, p, rev)["turns"] >= MIN_PROOFS,
                    canKeep=can_decide is True
                    and status == "trial"
                    and after["turns"] >= MIN_SAMPLE,
                    canRollback=status == "trial" or (status == "kept" and not busy),
                )
            )
        return result
