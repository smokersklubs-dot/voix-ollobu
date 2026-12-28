"""Install explicitly requested KittenTTS 2 packs. Never run by the audio worker."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from urllib.request import urlopen

from engine.kitten import ASSETS, REV, checked_bytes


def install(base, pack, check=False):
    target = base / "kitten-fr" / pack
    if not check:
        target.mkdir(parents=True, exist_ok=True)
    for name, (size, _) in ASSETS[pack].items():
        dest = target / name
        if not check and not dest.exists():
            url = f"https://huggingface.co/KittenML/kitten-tts-2-{pack}/resolve/{REV[pack]}/{name}"
            with TemporaryDirectory(dir=target) as cache:
                part = Path(cache) / name
                with urlopen(url, timeout=180) as src, part.open("xb") as file:
                    if urlparse(src.url).scheme != "https":
                        raise RuntimeError("HTTPS requis")
                    while chunk := src.read(1048576):
                        if file.tell() + len(chunk) > size:
                            raise RuntimeError("Taille Kitten invalide")
                        file.write(chunk)
                checked_bytes(part.parent, pack, name)
                part.chmod(0o644)
                part.rename(dest)
        checked_bytes(target, pack, name)
        print("OK", pack, name)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--pack", choices=[*ASSETS, "all"], default="pico")
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--dir", type=Path, default=Path("models"))
    args = cli.parse_args()
    for pack in ASSETS if args.pack == "all" else (args.pack,):
        install(args.dir, pack, args.check)
