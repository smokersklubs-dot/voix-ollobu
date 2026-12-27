"""Private, explicitly configured inference services only. Never accept a client URL."""

import ipaddress
from urllib.parse import urlsplit


def local_url(url: str) -> str:
    u = urlsplit(url)
    host = u.hostname or ""
    if (
        u.scheme != "http"
        or u.path not in ("", "/")
        or u.username is not None
        or u.password is not None
        or u.query
        or u.fragment
        or not u.port
    ):
        raise ValueError("Adresse privée attendue avec port explicite")
    if host not in {"localhost", "whisper", "kokoro", "ollama", "models", "llama"}:
        addr = ipaddress.ip_address(host)
        if not (
            addr.is_loopback
            or any(
                addr in ipaddress.ip_network(block)
                for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
            )
        ):
            raise ValueError("Adresse hors réseau local")
    return f"http://{'[' + host + ']' if ':' in host else host}:{u.port}"
