import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from engine.server import State
from scripts.backup import snapshot


class PreferencesBackup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = self.root / "données #1.db"
        self.copy = self.root / "archives" / "snapshot.db"
        self.restored = self.root / "restored.db"
        self.a = dict(lang="fr", voice="ff_siwis", speed=1.1, style="warm")
        self.b = dict(lang="zh", voice="espeak-zh-m", speed=1, style="neutral")
        self.state = self.open_state(self.live)
        self.state.save("a", "demo", self.a)
        self.state.save("b", "demo", self.b)

    def open_state(self, path):
        s = State({"a": "x" * 30, "b": "y" * 30}, path, None)
        self.addCleanup(s.db.close)
        return s

    def test_backup_live_wal_then_restore_and_reopen(self):
        self.state.db.execute("PRAGMA journal_mode=WAL")
        self.state.save("a", "other", self.b)
        self.assertEqual(snapshot(self.live, self.copy), 3)
        self.state.save("a", "demo", self.b)
        self.assertEqual(snapshot(self.copy, self.restored), 3)
        restored = self.open_state(self.restored)
        self.assertEqual(restored.prefs("a", "demo"), self.a)
        self.assertEqual(restored.prefs("b", "demo"), self.b)
        self.assertEqual(restored.prefs("a", "other"), self.b)
        self.assertEqual(restored.prefs("b", "other"), {})
        for path in (self.copy, self.restored):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(b"x" * 30, path.read_bytes())

    def test_cli_deletion_exclusions_and_fresh_backup(self):
        cmd = [sys.executable, "-m", "scripts.backup"]
        subprocess.run(
            cmd + ["backup", self.live, self.copy], capture_output=True, check=True
        )
        with self.state.db:
            self.state.db.execute("DELETE FROM prefs WHERE account='a'")
        self.assertEqual(snapshot(self.live, self.root / "updated.db"), 1)
        exclude = self.root / "removed.txt"
        exclude.write_text("a\n", encoding="utf-8")
        subprocess.run(
            cmd + ["restore", self.copy, self.restored, "--exclude-file", exclude],
            capture_output=True,
            check=True,
        )
        restored = self.open_state(self.restored)
        self.assertEqual(restored.prefs("a", "demo"), {})
        self.assertEqual(restored.prefs("b", "demo"), self.b)

    def test_never_overwrite_existing_file_symlink_or_journal(self):
        self.restored.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            snapshot(self.live, self.restored)
        self.assertEqual(self.restored.read_bytes(), b"existing")
        alias = self.root / "symlink.db"
        os.symlink(self.restored, alias)
        with self.assertRaises(FileExistsError):
            snapshot(self.live, alias)
        (self.root / "destination.db-wal").touch()
        with self.assertRaises(FileExistsError):
            snapshot(self.live, self.root / "destination.db")

    def test_no_restored_consent_or_orphaned_notebook(self):
        book = self.state.learning.scope("a", "demo")
        book.update({"action": "enable"})
        book.observe(book.snapshot(), "Commande du pont.", "fr", "dictation", 550)
        snapshot(self.live, self.copy)
        orphan = Path(str(self.restored) + ".learning.db")
        orphan.write_bytes(b"existing private notebook")
        with self.assertRaises(FileExistsError):
            snapshot(self.copy, self.restored)
        self.assertEqual(orphan.read_bytes(), b"existing private notebook")
        fresh = self.root / "clean.db"
        snapshot(self.copy, fresh)
        self.assertFalse(
            self.open_state(fresh).learning.scope("a", "demo").report()["enabled"]
        )

    def test_corrupted_schema_or_data_never_published(self):
        self.state.save("a", "demo", {**self.a, "private": "unexpected"})
        with self.assertRaises(ValueError):
            snapshot(self.live, self.copy)
        self.state.save("a", "demo", self.a)
        self.state.db.execute("CREATE TABLE unrelated(secret TEXT)")
        with self.assertRaises(ValueError):
            snapshot(self.live, self.copy)
        broken = self.root / "broken.db"
        broken.write_bytes(b"not sqlite")
        with self.assertRaises(sqlite3.DatabaseError):
            snapshot(broken, self.copy)
        self.assertFalse(self.copy.exists())
