"""Model-free isolation and lifecycle checks for the optional paired speech pack."""

import asyncio
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from engine import pc_audio as audio
from scripts import pc_audio_install as installer


class Pack(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / ".ollobu-owned").write_text(
            "Ollobu.Windows.VoiceAgent.v1", encoding="utf-8"
        )
        self.fetch = self.enterContext(patch.object(installer, "fetch"))

    def test_exact_hashes_and_mutually_exclusive_runtimes(self):
        for cuda in (True, False):
            names = set()
            suffix = "-cuda" if cuda else ""
            for file in ("-common", suffix):
                lock = audio.ROOT / f"requirements-pc-audio{file}.txt"
                for line in lock.read_text().splitlines():
                    if not line.startswith(
                        ("#", "-r requirements-pc-audio-common.txt")
                    ):
                        self.assertRegex(
                            line, r"^[\w.-]+==[\w.]+ --hash=sha256:[a-f0-9]{64}$"
                        )
                        name = re.split("==", line)[0]
                        self.assertNotIn(name, names)
                        names.add(name)
            self.assertTrue(
                {"pywhispercpp", "kokoro-onnx", "numpy", "espeakng-loader"}.issubset(
                    names
                )
            )
            self.assertEqual(
                names.intersection({"onnxruntime", "onnxruntime-gpu"}),
                {"onnxruntime-gpu" if cuda else "onnxruntime"},
            )

    def test_no_publication_on_failed_download_or_mismatched_hash(self):
        self.fetch.side_effect = RuntimeError("hash")
        with patch.object(installer.subprocess, "run") as process:
            with self.assertRaises(RuntimeError):
                installer.install(self.root)
            process.assert_not_called()
        self.assertFalse((self.root / ".pc-audio").exists())
        (self.root / audio.STT).write_bytes(b"corrupted")
        with self.assertRaises(RuntimeError):
            audio._verified(self.root, audio.STT)

    def test_wheels_verified_before_switch_and_alternate_profiles(self):
        def install(command, *, check):
            self.assertTrue(check)
            self.assertIn("--require-hashes", command)
            self.assertIn("--no-deps", command)
            self.assertIn("--only-binary=:all:", command)
            self.assertIn("--isolated", command)
            tmp = Path(command[command.index("--target") + 1])
            tmp.mkdir()

        with patch.object(installer.subprocess, "run", side_effect=install) as process:
            for cuda in (False, True, False):
                installer.install(self.root, cuda)
                mode = "cuda" if cuda else "cpu"
                self.assertEqual((self.root / ".pc-audio").read_text(), mode)
                self.assertTrue(audio.library_for(self.root, mode).is_dir())
            self.assertEqual(process.call_count, 2)
        self.assertEqual(
            [x.args[1] for x in self.fetch.call_args_list], list(audio.PACK) * 3
        )
        self.assertIsNone(audio.library_for(self.root, "../bad"))

    def test_unowned_runtime_refused(self):
        (self.root / ".ollobu-owned").write_text("unknown", encoding="ascii")
        with self.assertRaises(RuntimeError):
            installer.install(self.root)
        self.fetch.assert_not_called()

    def test_cuda_requires_provider_and_checks_loaded_session(self):
        rt = Mock()
        rt.get_available_providers.return_value = ["CPUExecutionProvider"]
        with self.assertRaises(RuntimeError):
            audio._onnx(rt, "test", True)
        rt.InferenceSession.assert_not_called()
        rt.get_available_providers.return_value.append("CUDAExecutionProvider")
        rt.InferenceSession.return_value.get_providers.return_value = [
            "CPUExecutionProvider"
        ]
        with self.assertRaises(RuntimeError):
            audio._onnx(rt, "test", True)
        rt.preload_dlls.assert_called_once()
        rt.InferenceSession.return_value.get_providers.return_value = [
            "CUDAExecutionProvider",
            "CPUExecutionProvider",
        ]
        audio._onnx(rt, "test", True)
        rt.InferenceSession.return_value.disable_fallback.assert_called_once()

    def test_missing_cuda_dll_retries_cpu_once(self):
        pc = audio.PCAudio()
        fake_kokoro = SimpleNamespace(Kokoro=Mock())
        fake_rt = Mock()
        fake_rt.get_available_providers.return_value = [
            "CUDAExecutionProvider",
            "CPUExecutionProvider",
        ]
        fake_rt.preload_dlls.side_effect = OSError("Missing DLL")
        fake_rt.InferenceSession.return_value.get_providers.return_value = [
            "CPUExecutionProvider"
        ]
        with (
            patch.dict(
                sys.modules, {"onnxruntime": fake_rt, "kokoro_onnx": fake_kokoro}
            ),
            patch.object(audio, "_verified", return_value="test"),
            patch.object(pc, "_render") as rendering,
        ):
            self.assertEqual(pc._warm_tts(True), "onnx-cpu")
            self.assertEqual(rendering.call_count, 2)
            self.assertEqual(
                fake_rt.InferenceSession.call_args.kwargs["providers"],
                ["CPUExecutionProvider"],
            )


class NativeLanes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pc = audio.PCAudio()
        self.addAsyncCleanup(self.pc.close)

    async def test_stt_stays_available_if_voices_unavailable(self):
        with (
            patch.object(audio.sys, "platform", "darwin"),
            patch.object(self.pc, "_warm_stt", return_value="whisper.cpp-cpu") as stt,
            patch.object(self.pc, "_warm_tts", side_effect=RuntimeError("unavailable")),
        ):
            self.assertEqual(await self.pc.warm(), {"stt"})
            self.assertEqual(await self.pc.warm(), {"stt"})
            stt.assert_called_once()
        await self.pc.close()
        self.assertEqual(await self.pc.warm(), set())

    async def test_no_inference_on_oversize_or_invalid_inputs(self):
        self.pc.backend.update(stt="cpu", tts="cpu")
        with patch.object(self.pc, "_run") as native:
            for raw, lang in [
                (bytes(6401), "fr"),
                (bytes(384002), "en"),
                (bytes(6400), "zh"),
                (b"RIFF" + bytes(6400), "fr"),
            ]:
                with self.assertRaises(ValueError):
                    await self.pc.transcribe(raw, lang)
            for args in [
                ("A" * 241, "af_heart", 1),
                ("Hello", "../voice", 1),
                ("\0", "ff_siwis", 1),
                ("a", "ff_siwis", float("nan")),
                ("a", "af_heart", False),
            ]:
                with self.assertRaises(ValueError):
                    await self.pc.speak(*args)
            native.assert_not_called()

    async def test_cancel_does_not_queue_late_work_or_hold_forever(self):
        began = threading.Event()
        end = threading.Event()

        def compute():
            began.set()
            end.wait(3)
            return b"discarded"

        task = asyncio.create_task(self.pc._run("stt", compute))
        try:
            self.assertTrue(await asyncio.to_thread(began.wait, 1))
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            with self.assertRaises(RuntimeError):
                await self.pc._run("stt", lambda: "stale")
            self.assertEqual(await self.pc._run("tts", lambda: "fresh"), "fresh")
        finally:
            end.set()
        async with asyncio.timeout(2):
            while self.pc._pending:
                await asyncio.sleep(0.01)
        self.assertEqual(await self.pc._run("stt", lambda: "new"), "new")
        await asyncio.sleep(0)
        self.assertFalse(self.pc._pending)
