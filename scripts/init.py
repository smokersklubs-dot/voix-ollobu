"""Create a dedicated, local test account. Refuse to overwrite any file."""

import json
import os
from pathlib import Path
import secrets

if __name__ == "__main__":
    os.umask(0o077)
    with Path(".env").open("x") as out:
        k = secrets.token_urlsafe(32)
        out.write(
            "VOICE_KEYS_JSON='"
            + json.dumps({"studio": k}, separators=(",", ":"))
            + "'\n"
        )
    print("Compte studio créé. La clé se trouve dans .env, à garder privée.")
