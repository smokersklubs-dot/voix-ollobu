"""Checks with synthetic WAVs and subprocesses. No weights or downloads required."""

import hashlib
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import CancelledError, ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from engine import direct
from engine.audio import pcm_info, wav
from engine.isolate import offline

INPUT = wav(b"\x00\x10" * 8000)


def floats(samples, rate=24000):
    raw = np.asarray(samples, dtype="<f4").tobytes()
    return (
        struct.pack(
            "<4sI8sIHHIIHH4sI",
            b"RIFF",
            len(raw) + 36,
            b"WAVEfmt ",
            16,
            3,
            1,
            rate,
            rate * 4,
            4,
            32,
            b"data",
            len(raw),
        )
        + raw
    )


class Direct(unittest.TestCase):
    def test_strict_input(self):
        for sample in (
            None,
            b"",
            wav(bytes(16000)),
            wav(bytes(6400), 8000),
            INPUT + b"x",
            INPUT[1:],
            wav(b"\x80\x11" * (15 * 16000 + 1)),
            wav(b"\x01\x02" * 3199),
        ):
            with (
                self.subTest(length=sample and len(sample)),
                self.assertRaises(ValueError),
            ):
                direct.respond(sample, Path("."))

    def test_float_wav_conversion(self):
        data = direct._convert(floats([2, -2, 0]))
        raw, rate = pcm_info(data)
        self.assertEqual(rate, 24000)
        self.assertEqual(struct.unpack("<hhh", raw), (32767, -32767, 0))
        for bad in (
            b"RIFF",
            INPUT,
            floats([1])[:-1],
            floats([0]),
            floats([1], 16000),
            floats([1, np.nan]),
            floats([np.inf]),
            bytes(direct.MAX_REPLY + 1),
        ):
            with self.assertRaises(ValueError):
                direct._convert(bad)

    def test_pins_and_private_volatile_audio(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            name = direct.RUNNER + ".zip"
            target = folder / name
            with ZipFile(target, "w") as archive:
                archive.writestr(direct.RUNNER + "/llama-liquid-audio-cli", b"test")

            def inspect(args, cwd, runner, fds, cancel):
                self.assertIn("--offline", args)
                self.assertIn("Respond with interleaved text and audio.", args)
                self.assertEqual(os.pread(fds[0], len(INPUT), 0), INPUT)
                self.assertTrue((cwd / "input.wav").is_symlink())
                os.pwrite(fds[1], floats([0, 0.1]), 0)
                return 0

            blob = target.read_bytes()
            files = {name: (len(blob), hashlib.sha256(blob).hexdigest())}
            with (
                patch.dict(direct.FILES, files, clear=True),
                patch.object(direct, "_execute", side_effect=inspect) as cli,
            ):
                answer = direct.respond(INPUT, folder)
                self.assertEqual(pcm_info(answer.audio)[1], 24000)
                self.assertFalse(cli.call_args.args[1].exists())
                target.write_bytes(b"X" * len(blob))
                with self.assertRaises(ValueError):
                    direct.respond(INPUT, folder)
                self.assertEqual(cli.call_count, 1)
            self.assertEqual(list(folder.iterdir()), [target])

    def test_cancellation_before_model_load(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(CancelledError):
            direct.respond(INPUT, Path("."), cancel=stop)

    def test_child_cannot_create_socket_and_is_killed_on_cancel(self):
        with (
            tempfile.TemporaryDirectory() as work,
            tempfile.TemporaryFile() as x,
            tempfile.TemporaryFile() as y,
            ThreadPoolExecutor(1, initializer=offline) as pool,
        ):
            folder = Path(work)
            fds = [x.fileno(), y.fileno()]
            stop = threading.Event()

            def launch(code):
                return pool.submit(
                    direct._execute,
                    [sys.executable, "-I", "-c", code],
                    folder,
                    folder,
                    fds,
                    stop,
                )

            check = launch(
                "import socket, sys\ntry: socket.socket()\nexcept PermissionError: sys.exit(0)\nsys.exit(1)"
            )
            self.assertGreater(check.result(timeout=3), 0)
            child = launch(
                "import time,os,pathlib\npathlib.Path('pid').write_text(str(os.getpid()))\ntime.sleep(5)"
            )
            marker = folder / "pid"
            for _ in range(100):
                if marker.exists() and marker.stat().st_size:
                    break
                time.sleep(0.01)
            stop.set()
            with self.assertRaises(CancelledError):
                child.result(timeout=1)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(marker.read_text()), 0)
