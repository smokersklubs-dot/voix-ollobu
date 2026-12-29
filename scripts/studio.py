"""Launch an isolated Linux workstation session from an initialized repository."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from engine.local import local_url
from engine.qwen_profiles import check_dialogue, selected


def dialogue_model(url):
    if local_url(url) in {"http://127.0.0.1:8766", "http://localhost:8766"}:
        if os.getenv("VOICE_MODEL", selected()) != selected():
            raise SystemExit("Retirer VOICE_MODEL et sélectionner le profil avec VOICE_QWEN_PROFILE")
        return selected()
    return os.getenv("VOICE_MODEL", selected())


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
        VOICE_QWEN_PROFILE=selected(),
        VOICE_V18_PC_CLAUSE=os.getenv("VOICE_V18_PC_CLAUSE", "0"),
        VOICE_QWEN_MMAP=os.getenv("VOICE_QWEN_MMAP", "1"),
        VOICE_QWEN_COMPACT=os.getenv("VOICE_QWEN_COMPACT", "0"),
        VOICE_V11_ENDPOINT=os.getenv("VOICE_V11_ENDPOINT", "0"),
        VOICE_V19_ASR=os.getenv("VOICE_V19_ASR", "0"),
        VOICE_V19_DIALOGUE=os.getenv("VOICE_V19_DIALOGUE", "0"),
        VOICE_V20_DIRECT=os.getenv("VOICE_V20_DIRECT", "0"),
        VOICE_V21_CALL=os.getenv("VOICE_V21_CALL", "0"),
        VOICE_V21_EMOTION=os.getenv("VOICE_V21_EMOTION", "0"),
        VOICE_V19_TURN=os.getenv("VOICE_V19_TURN", "0"),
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
    url = os.getenv("VOICE_LLM_URL", base)
    model = dialogue_model(url)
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
                        health = json.load(r)
                        if not all(health["loaded"].values()):
                            raise SystemExit("Chargement incomplet du moteur vocal")
                        try:
                            check_dialogue(health)
                        except ValueError as exc:
                            raise SystemExit(str(exc)) from exc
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
                VOICE_LLM_URL=url,
                VOICE_MODEL=model,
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
