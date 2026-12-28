"""Install one explicit, pinned bundle. The inference service never invokes this CLI.

No runtime dependency install, model activation, consent or commercial clearance.
Kitten language banks reuse the Mini graph installed by scripts.kitten_fr.
"""

import argparse
import os
import re
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from engine import world

PACKS = {"kitten": world.MINI, "super": world.SUPER}


def _source(url):
    endpoint = urlsplit(url)
    host = endpoint.hostname or ""
    if (
        endpoint.scheme != "https"
        or endpoint.username is not None
        or endpoint.password is not None
        or endpoint.port not in (None, 443)
        or not any(
            host == domain or host.endswith("." + domain)
            for domain in ("huggingface.co", "hf.co")
        )
    ):
        raise ValueError("Origine du modèle refusée")
    return url


class _Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, _source(newurl))


def _fetch(url, partial, expected):
    with (
        build_opener(_Redirects()).open(_source(url), timeout=180) as src,
        partial.open("xb") as out,
    ):
        _source(src.geturl())
        while block := src.read(min(expected - out.tell() + 1, 1024 * 1024)):
            if out.tell() + len(block) > expected:
                raise ValueError("Taille du modèle dépassée")
            out.write(block)


def install(root, pack, *, check=False):
    bundle = PACKS[pack]
    owner, commit = world.REVISION[bundle]
    missing = []
    # Verify everything found on disk before making any network request.
    for name in world.FILES[bundle]:
        if not re.fullmatch(
            r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)?(?:\.[a-z0-9]+)?", name
        ):
            raise ValueError("Chemin de ressource invalide")
        path = root / bundle / name
        if not check and any(
            x.is_symlink() for x in (root, root / bundle, path.parent, path)
        ):
            raise ValueError("Lien symbolique refusé lors de l’installation")
        if os.path.lexists(path):
            if not path.is_file():
                raise ValueError("Fichier modèle non régulier ou lien cassé")
            world.check_file(root, bundle, name)
        elif check:
            raise FileNotFoundError(name)
        else:
            missing.append(name)

    for name in missing:
        target = root / bundle / name
        target.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{owner}/{bundle}/resolve/{commit}/{name}"
        with TemporaryDirectory(dir=target.parent) as temp:
            folder = Path(temp)
            stage = folder / bundle / name
            stage.parent.mkdir(parents=True)
            _fetch(url, stage, world.FILES[bundle][name][0])
            world.check_file(folder, bundle, name)
            stage.chmod(0o644)
            # Publish atomically on this filesystem. Never replace a racing writer.
            os.link(stage, target)
        world.check_file(root, bundle, name)
    return len(world.FILES[bundle])


def main(argv=None):
    cli = argparse.ArgumentParser(
        description="Installer uniquement les fichiers manquants du pack choisi. "
        "Vérifier au préalable les conditions de l’éditeur. Aucun droit commercial attesté."
    )
    cli.add_argument("--pack", choices=tuple(PACKS), required=True)
    cli.add_argument("--dir", type=Path, default=Path("models/world"))
    cli.add_argument(
        "--check", action="store_true", help="Vérifier sans écriture ni réseau"
    )
    args = cli.parse_args(argv)
    bundle = PACKS[args.pack]
    owner, commit = world.REVISION[bundle]
    print(f"Source · https://huggingface.co/{owner}/{bundle}/tree/{commit}")
    try:
        count = install(args.dir, args.pack, check=args.check)
    except (OSError, ValueError, HTTPException, RuntimeError):
        # Do not log request URLs with signed parameters from the file host.
        cli.exit(
            1,
            "Pack incomplet ou non conforme. Vérifiez le dossier, la source et les empreintes.\n",
        )
    print(f"{bundle} · Fichiers vérifiés (taille et SHA-256) · {count}")
    if args.pack == "kitten":
        print(
            "Vérifiez aussi le modèle Mini avec python -m scripts.kitten_fr --pack mini --check"
        )


if __name__ == "__main__":
    main()
