"""Finite local model inventory shared by installer, worker and studio."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT = "qwen3:0.6b"


@dataclass(frozen=True)
class Profile:
    label: str
    filename: str
    size: int
    digest: str
    instruct: bool = False

    @property
    def url(self):
        if self.filename == "Qwen3-0.6B-Q8_0.gguf":
            return "https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/main/" + self.filename
        # The digest is that of the GGUF layer, not that of the Ollama manifest.
        return "https://registry.ollama.ai/v2/library/qwen3/blobs/sha256:" + self.digest

    def checked(self, root: Path) -> Path:
        path = root / self.filename
        if not path.is_file() or path.is_symlink() or path.stat().st_size != self.size:
            raise RuntimeError(f"Poids manquants ou incomplets pour {self.label}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != self.digest:
                raise RuntimeError(f"Empreinte invalide pour {self.label}")
        return path


PROFILES = {
    DEFAULT: Profile(
        "Qwen3 0.6B Q8",
        "Qwen3-0.6B-Q8_0.gguf",
        639446688,
        "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031",
    ),
    "qwen3:1.7b": Profile(
        "Qwen3 1.7B Q4_K_M",
        "Qwen3-1.7B-Q4_K_M.gguf",
        1359279776,
        "3d0b790534fe4b79525fc3692950408dca41171676ed7e21db57af5c65ef6ab6",
    ),
    "qwen3:4b-instruct": Profile(
        "Qwen3 4B Instruct 2507 Q4_K_M",
        "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        2497280480,
        "85e4a5b7b8ef0e48af0e8658f5aaab9c2324c76c1641493f4d1e25fce54b18b9",
        instruct=True,
    ),
}


def selected():
    key = os.getenv("VOICE_QWEN_PROFILE", DEFAULT)
    if key not in PROFILES:
        raise ValueError("VOICE_QWEN_PROFILE inconnu")
    return key


def check_dialogue(health):
    """Refuse a stale process or a model other than the one the studio expects."""
    key = selected()
    info = health.get("dialogue") if isinstance(health, dict) else None
    if not isinstance(info, dict) or (
        info.get("profile") != key or info.get("sha256") != PROFILES[key].digest
    ):
        raise ValueError(f"Le moteur local doit avoir chargé le profil {key}")
    if info.get("backend") not in ("cpu", "cuda"):
        raise ValueError("Matériel de calcul non confirmé")
    if os.getenv("VOICE_DEVICE") in ("cuda-llm", "cuda") and info["backend"] != "cuda":
        raise ValueError("Le dialogue exige CUDA sur ce banc")
