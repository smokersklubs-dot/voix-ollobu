"""Install and re-check tiny synthetic files. Never contact an external service."""

import hashlib
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from engine import world
from scripts import install_world

MODEL = b"small test fixture"
LICENSE = b"fixture notice"
SAMPLE = "onnx/small.onnx"


def marker(data):
    return [len(data), hashlib.sha256(data).hexdigest()]


class Reply(io.BytesIO):
    def geturl(self):
        return "https://cas-bridge.xethub.hf.co/part"


class Installer(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "world"
        self.path = self.root / world.SUPER / SAMPLE
        self.license = self.root / world.SUPER / "LICENSE"
        self.enterContext(
            patch.dict(
                world.FILES,
                {
                    world.SUPER: {SAMPLE: marker(MODEL), "LICENSE": marker(LICENSE)},
                    world.MINI: {"voices_de.npz": marker(MODEL)},
                },
            )
        )
        self.network = self.enterContext(patch.object(install_world, "build_opener"))
        self.open = self.network.return_value.open

    def test_explicit_download_pinned_and_idempotent(self):
        self.open.side_effect = [Reply(MODEL), Reply(LICENSE)]
        self.assertEqual(install_world.install(self.root, "super"), 2)
        owner, rev = world.REVISION[world.SUPER]
        self.assertEqual(
            [x.args[0] for x in self.open.call_args_list],
            [
                f"https://huggingface.co/{owner}/{world.SUPER}/resolve/{rev}/{name}"
                for name in (SAMPLE, "LICENSE")
            ],
        )
        self.assertEqual(self.path.read_bytes(), MODEL)
        self.assertEqual(self.license.read_bytes(), LICENSE)
        self.assertFalse((self.root / world.MINI).exists())
        self.network.reset_mock()
        self.assertEqual(install_world.install(self.root, "super"), 2)
        self.assertEqual(install_world.install(self.root, "super", check=True), 2)
        self.network.assert_not_called()

    def test_check_does_not_create_or_download(self):
        with self.assertRaises(FileNotFoundError):
            install_world.install(self.root, "kitten", check=True)
        self.assertFalse(self.root.exists())
        self.network.assert_not_called()

    def test_kitten_is_separate_and_check_cli_does_not_activate_runtime(self):
        self.open.return_value = Reply(MODEL)
        with patch.dict(os.environ, {"VOICE_WORLD": ""}):
            install_world.install(self.root, "kitten")
            self.network.reset_mock()
            output = io.StringIO()
            with redirect_stdout(output):
                install_world.main(
                    ["--pack", "kitten", "--check", "--dir", str(self.root)]
                )
            self.assertIn(
                "Fichiers vérifiés (taille et SHA-256) · 1", output.getvalue()
            )
            self.assertFalse(world.languages())
        self.assertFalse(self.path.parent.exists())
        self.network.assert_not_called()

    def test_existing_corrupt_file_stops_before_missing_download(self):
        self.license.parent.mkdir(parents=True)
        for old in (b"x", b"x" * len(LICENSE)):
            self.license.write_bytes(old)
            for check in (False, True):
                with self.assertRaises((ValueError, FileNotFoundError)):
                    install_world.install(self.root, "super", check=check)
            self.assertEqual(self.license.read_bytes(), old)
        self.assertFalse(self.path.exists())
        self.network.assert_not_called()

    def test_bad_reply_never_published(self):
        for bad in (b"x", b"x" * len(MODEL), MODEL + b"!"):
            self.open.return_value = Reply(bad)
            with self.assertRaises(ValueError):
                install_world.install(self.root, "super")
            self.assertFalse(self.path.exists())
            self.assertFalse(self.license.exists())
            self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_concurrent_file_not_clobbered(self):
        def late(*args, **kwargs):
            self.path.write_bytes(b"other writer")
            return Reply(MODEL)

        self.open.side_effect = late
        with self.assertRaises(FileExistsError):
            install_world.install(self.root, "super")
        self.assertEqual(self.path.read_bytes(), b"other writer")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_symlink_allowed_only_for_read_only_check(self):
        self.path.parent.mkdir(parents=True)
        self.license.write_bytes(LICENSE)
        other = self.root / "blob"
        other.write_bytes(MODEL)
        self.path.symlink_to(other)
        self.assertEqual(install_world.install(self.root, "super", check=True), 2)
        with self.assertRaises(ValueError):
            install_world.install(self.root, "super")
        other.unlink()
        for check in (True, False):
            with self.assertRaises(ValueError):
                install_world.install(self.root, "super", check=check)
        self.assertTrue(self.path.is_symlink())
        self.network.assert_not_called()

    def test_unknown_origin_and_unsafe_filename_blocked(self):
        for link in (
            "http://huggingface.co/data",
            "https://hf.co.invalid/x",
            "https://unknown.example",
            "https://a@hf.co/a",
            "https://hf.co:8080/a",
        ):
            with self.assertRaises(ValueError):
                install_world._Redirects().redirect_request(
                    None, None, 302, "", {}, link
                )
        with (
            patch.dict(world.FILES, {world.SUPER: {"../other": marker(MODEL)}}),
            self.assertRaises(ValueError),
        ):
            install_world.install(self.root, "super")
        self.network.assert_not_called()

    def test_failure_does_not_log_remote_parameters(self):
        self.open.side_effect = OSError("private URL parameter")
        output = io.StringIO()
        with (
            redirect_stdout(output),
            redirect_stderr(output),
            self.assertRaises(SystemExit) as exc,
        ):
            install_world.main(["--pack", "super", "--dir", str(self.root)])
        self.assertEqual(exc.exception.code, 1)
        self.assertNotIn("private URL parameter", output.getvalue())
        self.assertFalse(self.path.exists())
