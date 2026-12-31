"""Explicit, checksum-pinned installation. Never called by the service itself."""

import argparse
import hashlib
from pathlib import Path
import tempfile
from urllib.request import urlopen
from urllib.parse import urlparse

from engine.qwen_profiles import PROFILES, selected

WHISPER = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"
KOKORO = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
)
FILES = {
    "ggml-small-q5_1.bin": (
        "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/",
        190085487,
        "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb",
    ),
    "ggml-base.bin": (
        WHISPER,
        147951465,
        "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe",
    ),
    "ggml-base-q5_1.bin": (
        WHISPER, 59707625,
        "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898",
    ),
    "ggml-tiny.bin": (
        WHISPER,
        77691713,
        "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21",
    ),
    "kokoro-v1.0.int8.onnx": (
        KOKORO,
        92361271,
        "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    ),
    "voices-v1.0.bin": (
        KOKORO,
        28214398,
        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    ),
    **{
        spec.filename: (spec.url, spec.size, spec.digest)
        for spec in PROFILES.values()
    },
}


def fetch(directory, name, check):
    base, size, digest = FILES[name]
    url = base if name.endswith(".gguf") else base + name
    target = directory / name
    if target.is_symlink():
        raise RuntimeError(f"Lien de modèle interdit pour {name}")
    if not target.exists() and not check:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            part = Path(tmp) / name
            with urlopen(url, timeout=180) as src, part.open("xb") as f:
                if urlparse(src.url).scheme != "https":
                    raise RuntimeError("HTTPS required")
                while chunk := src.read(1024 * 1024):
                    f.write(chunk)
                    if f.tell() > size:
                        raise RuntimeError("Unexpected size")
            verify(part, size, digest)
            part.chmod(0o644)
            part.rename(target)
    verify(target, size, digest)
    print("OK", name)


def verify(file, size, digest):
    with file.open("rb") as f:
        if (
            file.stat().st_size != size
            or hashlib.file_digest(f, "sha256").hexdigest() != digest
        ):
            raise RuntimeError(f"Vérification impossible pour {file.name}")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--check", action="store_true")
    args.add_argument("--fast-cpu", action="store_true", help="Include quantized Whisper Base Q5_1")
    args.add_argument("--benchmark", action="store_true", help="Include Whisper tiny")
    args.add_argument(
        "--base-only", action="store_true", help="Omit the French small decoder"
    )
    choice = args.add_mutually_exclusive_group()
    choice.add_argument("--no-llm", action="store_true")
    choice.add_argument("--profile", choices=tuple(PROFILES), default=selected())
    args.add_argument("--dir", default="models", type=Path)
    opts = args.parse_args()
    opts.dir.mkdir(exist_ok=True, parents=True)
    for name in FILES:
        if name.endswith("small-q5_1.bin") and opts.base_only:
            continue
        if name == "ggml-base-q5_1.bin" and not opts.fast_cpu:
            continue
        if name.endswith("tiny.bin") and not opts.benchmark:
            continue
        if name.endswith(".gguf") and (opts.no_llm or name != PROFILES[opts.profile].filename):
            continue
        fetch(opts.dir, name, opts.check)
