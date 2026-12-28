"""Exercise the existing application adapters without storing private source or audio."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
from contextlib import ExitStack

from scripts.acceptance import launch


def exercise(checkout):
    # The supplied path must be a trusted, local checkout, like any build input.
    assert (checkout / "server/src/voice/kokoro.ts").is_file()
    env = {
        k: os.environ[k]
        for k in ("PATH", "LANG", "SYSTEMROOT", "VIRTUAL_ENV")
        if k in os.environ
    }
    with socket.socket() as test:
        test.bind(("127.0.0.1", 0))
        port = str(test.getsockname()[1])
    with ExitStack() as stack:
        launch(
            stack,
            "engine.inference",
            dict(
                env,
                MODELS_BIND="127.0.0.1",
                MODELS_PORT=port,
                VOICE_KITTEN_FR="all",
                WHISPER_FR_SMALL="1",
                WHISPER_THREADS="4",
                MODEL_THREADS="2",
                WHISPER_AUDIO_CTX="512",
                OMP_NUM_THREADS="2",
                OPENBLAS_NUM_THREADS="1",
            ),
            f"http://127.0.0.1:{port}/health",
        )
        response = subprocess.check_output(
            [
                "node",
                "--experimental-transform-types",
                Path(__file__).with_suffix(".mjs"),
                checkout,
                port,
            ],
            env=env,
            timeout=160,
        )
        return json.loads(response)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = exercise(args.checkout.resolve())
    data = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        args.out.write_text(data, encoding="utf-8")
    print(data)
    if not result["exactWords"]:
        raise SystemExit(2)
