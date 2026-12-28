"""Launch an isolated Linux workstation session from an initialized repository."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener


def main():
    os.umask(0o077)
    config = Path(".env").read_text(encoding="utf-8").strip()
    if not config.startswith("VOICE_KEYS_JSON="):
        raise SystemExit("Créer le compte avec python -m scripts.init")
    keys = json.loads(config.partition("=")[2].strip("'"))
    subprocess.run([sys.executable, "-m", "scripts.models", "--check"], check=True)
    pack = os.getenv("VOICE_KITTEN_FR", "0").lower().strip()
    if pack != "0":
        subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.kitten_fr",
                "--pack",
                "mini" if pack == "1" else pack,
                "--check",
            ],
            check=True,
        )
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("VOICE_", "MODELS_"))
    }
    env.update(
        MODEL_WARMUP="1",
        VOICE_CREATIONS=os.getenv("VOICE_CREATIONS", "0"),
        VOICE_QWEN_MMAP=os.getenv("VOICE_QWEN_MMAP", "1"),
        VOICE_QWEN_COMPACT=os.getenv("VOICE_QWEN_COMPACT", "0"),
        VOICE_V11_ENDPOINT=os.getenv("VOICE_V11_ENDPOINT", "0"),
        VOICE_V17_DRAFT=os.getenv("VOICE_V17_DRAFT", "0"),
        VOICE_V17_PICO=os.getenv("VOICE_V17_PICO", "0"),
        VOICE_WARM_PREFIXES=os.getenv("VOICE_WARM_PREFIXES", "stock"),
        VOICE_WORLD=os.getenv("VOICE_WORLD", ""),
        VOICE_WORLD_DIR=os.getenv("VOICE_WORLD_DIR", ""),
        VOICE_WORLD_KITTEN=os.getenv("VOICE_WORLD_KITTEN", "0"),
        VOICE_SUPERTONIC=os.getenv("VOICE_SUPERTONIC", "0"),
        VOICE_KITTEN_FR=pack,
        VOICE_KITTEN_LEVELS=os.getenv("VOICE_KITTEN_LEVELS", "1"),
        WHISPER_FR_SMALL=os.getenv("WHISPER_FR_SMALL", "1"),
        WHISPER_ADAPT=os.getenv("WHISPER_ADAPT", "1"),
        VOICE_WARM_CONTROLS="1",
        VOICE_WARM_STATUS=os.getenv("VOICE_WARM_STATUS", "0"),
        VOICE_QWEN="1",
        VOICE_LLM_THREADS=os.getenv(
            "VOICE_LLM_THREADS", os.getenv("MODEL_THREADS", "3")
        ),
        VOICE_LOCAL_TOOLS=os.getenv("VOICE_LOCAL_TOOLS", "1"),
        VOICE_LOW_LATENCY=os.getenv("VOICE_LOW_LATENCY", "0"),
        VOICE_DEVICE=os.getenv("VOICE_DEVICE", "cpu"),
        WHISPER_FILE="ggml-base.bin",
        MODEL_DIR="models",
        WHISPER_AUDIO_CTX=os.getenv("WHISPER_AUDIO_CTX", "512"),
    )
    base = "http://127.0.0.1:8766"
    if os.getenv("VOICE_DIRECT_DIR"):
        env["VOICE_DIRECT_DIR"] = os.environ["VOICE_DIRECT_DIR"]
        env["VOICE_DIRECT_URL"] = base
    with subprocess.Popen(
        [sys.executable, "-m", "engine.inference"], env=env
    ) as worker:
        try:
            for _ in range(240):
                if worker.poll() is not None:
                    raise SystemExit(
                        "Moteur non démarré. Vérifier les dépendances et le port 8766."
                    )
                try:
                    with build_opener(ProxyHandler({})).open(
                        base + "/health", timeout=1
                    ) as r:
                        assert all(json.load(r)["loaded"].values())
                    break
                except OSError:
                    time.sleep(0.5)
            else:
                raise SystemExit("Le chargement des modèles a dépassé le délai.")
            env.update(
                VOICE_STT_URL=base,
                VOICE_ORIGINS=os.getenv(
                    "VOICE_ORIGINS", "http://localhost:8765,http://127.0.0.1:8765"
                ),
                VOICE_ATELIER_DIR=os.getenv("VOICE_ATELIER_DIR", ""),
                VOICE_PC_AGENT=os.getenv("VOICE_PC_AGENT", "0"),
                VOICE_PC_AUDIO=os.getenv("VOICE_PC_AUDIO", "0"),
                VOICE_REQUIRE_SCOPE="1",
                VOICE_KOKORO_URL=base,
                VOICE_LLM_URL=os.getenv("VOICE_LLM_URL", base),
                VOICE_MODEL=os.getenv("VOICE_MODEL", "qwen3:0.6b"),
                VOICE_KOKORO_LANGS="fr,en,zh",
                VOICE_KOKORO_MIX="1",
                VOICE_FR_NACRE="1",
                VOICE_BREATH=os.getenv("VOICE_BREATH", "0"),
                VOICE_KEYS_JSON=json.dumps(keys),
                VOICE_QUICK_FACTS=os.getenv("VOICE_QUICK_FACTS", "0"),
                VOICE_SHORT_READS=os.getenv("VOICE_SHORT_READS", "0"),
                VOICE_WORKSPACE_JSON=os.getenv("VOICE_WORKSPACE_JSON", ""),
                VOICE_PARTIALS=os.getenv("VOICE_PARTIALS", "1"),
            )
            with subprocess.Popen(
                [sys.executable, "-m", "engine.server"], env=env
            ) as server:
                try:
                    while worker.poll() is None and server.poll() is None:
                        time.sleep(0.5)
                    raise SystemExit(
                        "Service interrompu. Vérifier les ports et les modèles."
                    )
                finally:
                    server.terminate()
        finally:
            worker.terminate()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
