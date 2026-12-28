"""Private, logical SQLite snapshots of Voix-Ollobu preferences only."""

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from contextlib import closing

_SCHEMA = "CREATE TABLE prefs(account TEXT,bot TEXT,vals TEXT,PRIMARY KEY(account,bot))"
_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


def _check(db):
    db.execute("PRAGMA trusted_schema=OFF")
    schema = db.execute(
        "SELECT type,name,sql FROM sqlite_schema ORDER BY type,name"
    ).fetchmany(3)
    if schema != [
        ("index", "sqlite_autoindex_prefs_1", None),
        ("table", "prefs", _SCHEMA),
    ]:
        raise ValueError("Schéma de préférences inconnu")
    if db.execute("PRAGMA integrity_check").fetchmany(2) != [("ok",)]:
        raise ValueError("Intégrité SQLite invalide")


def _preferences(raw):
    if not isinstance(raw, str) or len(raw) > 1024:
        raise ValueError("Préférences illisibles")
    values = json.loads(raw)
    if (
        not isinstance(values, dict)
        or set(values) - {"profile"} != {"voice", "lang", "style", "speed"}
        or values.get("profile", "auto")
        not in ("auto", "calm", "bright", "focused", "gentle")
        or values["lang"] not in ("fr", "en", "zh", "auto")
        or values["style"] not in ("neutral", "calm", "warm", "lively")
        or not isinstance(values["voice"], str)
        or (values["voice"] and not _ID.fullmatch(values["voice"]))
        or type(values["speed"]) not in (int, float)
        or not 0.7 <= values["speed"] <= 1.4
    ):
        raise ValueError("Préférences invalides")
    return json.dumps(values, allow_nan=False)


def snapshot(source, destination, excluded=()):
    """Rebuild only live rows in a private file, then publish without overwriting."""
    src, dst = Path(source), Path(destination)
    excluded = set(excluded)
    if any(not _ID.fullmatch(a) for a in excluded):
        raise ValueError("Identifiant exclu invalide")
    if src.is_symlink() or not src.is_file():
        raise ValueError("Base source absente ou non régulière")
    if any(
        os.path.lexists(str(dst) + database + suffix)
        for database in ("", ".learning.db", ".desk.db", ".pc.db")
        for suffix in ("", "-wal", "-shm", "-journal")
    ):
        raise FileExistsError("Destination déjà utilisée")
    dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as temp:
        path = Path(temp, "prefs.db")
        path.touch(mode=0o600, exist_ok=False)
        path.chmod(0o600)
        if path.stat().st_mode & 0o777 != 0o600:
            raise OSError("Un volume POSIX privé est requis")
        count = 0
        with (
            closing(
                sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True)
            ) as inp,
            closing(sqlite3.connect(path)) as out,
        ):
            inp.execute("PRAGMA query_only=ON")
            inp.execute("BEGIN")
            _check(inp)
            with out:
                out.execute(_SCHEMA)
                for account, bot, vals in inp.execute(
                    "SELECT account,bot,vals FROM prefs"
                ):
                    if not all(
                        isinstance(s, str) and _ID.fullmatch(s) for s in (account, bot)
                    ):
                        raise ValueError("Identifiant invalide")
                    if account in excluded:
                        continue
                    out.execute(
                        "INSERT INTO prefs VALUES (?,?,?)",
                        (account, bot, _preferences(vals)),
                    )
                    count += 1
            _check(out)
            if out.execute("SELECT COUNT(*) FROM prefs").fetchone()[0] != count:
                raise ValueError("Copie incomplète")
        # Hard linking on the same filesystem fails atomically on existing targets.
        os.link(path, dst)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--exclude-file", type=Path, help="Fichier privé, un compte supprimé par ligne"
    )
    args = parser.parse_args()
    try:
        excluded = (
            args.exclude_file.read_text(encoding="utf-8").splitlines()
            if args.exclude_file
            else ()
        )
        count = snapshot(args.source, args.destination, excluded)
    except (sqlite3.Error, OSError, ValueError):
        parser.exit(
            1,
            "Échec de la copie. Vérifier la source, le schéma, les exclusions et la destination neuve.\n",
        )
    print(json.dumps({"action": args.action, "preferences": count, "integrity": "ok"}))


if __name__ == "__main__":
    main()
