"""Cloud runner policy tests; no GPU or paid compute is allocated."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CloudGpuPolicy(unittest.TestCase):
    def run_fake(self, name, *, profile=None, target="cloud-t4-p100"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            smi = root / "nvidia-smi"
            smi.write_text('#!/bin/bash\ncase "$*" in\n*--query-gpu=uuid,name*) echo "GPU-test, $FAKE_NAME";;\n*--query-gpu=name*) echo "$FAKE_NAME";;\n*--query-gpu=uuid*) echo GPU-test;;\nesac\n')
            smi.chmod(0o700)
            work = root / "work"
            (work / "venv/bin").mkdir(parents=True)
            python = work / "venv/bin/python"
            python.write_text("#!/bin/sh\nexit 99\n")
            python.chmod(0o700)
            if profile:
                (work / "profile.txt").write_text(profile + "\n")
            env = dict(os.environ, PATH=str(root) + ":" + os.environ["PATH"],
                       FAKE_NAME=name, OLL_GPU_TARGET=target)
            return subprocess.run(
                ["bash", str(ROOT / "scripts/qualify_rtx4060.sh"), "run", str(work)],
                env=env, text=True, capture_output=True, check=False)

    def test_paid_or_unknown_accelerator_rejected(self):
        for name in ("NVIDIA A100", "NVIDIA L4", "NVIDIA H100", "CPU"):
            result = self.run_fake(name)
            self.assertEqual(result.returncode, 2)
            self.assertIn("GPU cloud non autorisé", result.stdout)

    def test_profile_cannot_be_reused_across_architectures(self):
        for name, profile in (("Tesla T4", "rtx4060:89"),
                              ("Tesla P100-PCIE-16GB", "cloud-t4-p100:75")):
            result = self.run_fake(name, profile=profile)
            self.assertEqual(result.returncode, 2)
            self.assertIn("Environnement non préparé", result.stdout)

    def test_physical_profile_refuses_cloud_gpu(self):
        result = self.run_fake("Tesla T4", target="rtx4060")
        self.assertEqual(result.returncode, 2)
        self.assertIn("RTX 4060", result.stdout)
