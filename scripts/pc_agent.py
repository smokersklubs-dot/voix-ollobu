"""Ollobu Voice Agent. Windows current-user storage, outbound TLS, local Ollama only."""

import argparse
import asyncio
import ctypes
import getpass
import json
import os
import random
import re
import sys
import time
from contextlib import aclosing
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp

from engine.dialogue import instruction
from engine.pc import DEADLINE, ID, LABEL, MODEL, TOKEN, valid_text
from engine.pc_ollama import OllamaGPU


def report(message):
    if sys.stdout is not None:
        print(message, flush=True)


def origin(raw):
    if not isinstance(raw, str) or not re.fullmatch(
        r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/?", raw
    ):
        raise ValueError("Origine HTTPS requise")
    u = urlsplit(raw)
    if not u.hostname or not u.port and ":" in u.netloc:
        raise ValueError("Adresse invalide")
    return raw.rstrip("/")


def path():
    if sys.platform != "win32":
        raise RuntimeError("Le stockage utilisateur exige Windows")
    return Path(os.environ["LOCALAPPDATA"]) / "Ollobu" / "VoiceAgent" / "link.json"


def protect(content, *, decode=False):
    """DPAPI binds the whole record, including the destination, to this user."""
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

    if not content or len(content) > 16384:
        raise ValueError("Association invalide")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    release = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
    release.argtypes = [ctypes.c_void_p]
    release.restype = ctypes.c_void_p
    fn = crypt.CryptUnprotectData if decode else crypt.CryptProtectData
    fn.restype = wintypes.BOOL
    fn.argtypes = [
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(Blob),
    ]
    raw = ctypes.create_string_buffer(content)
    source = Blob(len(content), ctypes.cast(raw, ctypes.c_void_p))
    target = Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN. No LOCAL_MACHINE flag.
        if not fn(
            ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)
        ):
            raise OSError("Stockage Windows indisponible")
        return ctypes.string_at(target.data, target.size)
    finally:
        if target.data:
            ctypes.memset(target.data, 0, target.size)
            release(target.data)


def save(where, link):
    data = protect(json.dumps(link).encode())
    where.parent.mkdir(exist_ok=True, parents=True)
    with where.open("xb") as file:
        file.write(data)


def load(where):
    with where.open("rb") as file:
        data = json.loads(protect(file.read(16385), decode=True))
    origin(data["server"])
    if (
        not TOKEN.fullmatch(data["token"])
        or not ID.fullmatch(data["pcId"])
        or not LABEL.fullmatch(data["name"])
    ):
        raise ValueError("Lien invalide")
    return data


def connection():
    async def no_redirect(*_):
        raise ValueError("Redirection interdite")

    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(no_redirect)
    return aiohttp.ClientSession(
        cookie_jar=aiohttp.DummyCookieJar(),
        trust_env=False,
        trace_configs=[trace],
        auto_decompress=False,
        timeout=aiohttp.ClientTimeout(total=10, sock_connect=4),
    )


async def link_pc(http, server, code, name):
    if not TOKEN.fullmatch(code) or not LABEL.fullmatch(name):
        raise ValueError("Association invalide")
    async with http.post(
        server + "/v1/pc/link",
        json={"name": name},
        headers={"Authorization": "Bearer " + code},
        allow_redirects=False,
    ) as response:
        if response.status != 200 or response.content_type != "application/json":
            raise ValueError("Association refusée")
        raw = bytearray()
        async for part in response.content.iter_chunked(1024):
            raw.extend(part)
            if len(raw) > 2048:
                raise ValueError("Association invalide")
        data = json.loads(raw)
        if (
            not isinstance(data, dict)
            or not TOKEN.fullmatch(data["token"])
            or not ID.fullmatch(data["pcId"])
            or type(data["expires"]) is not int
        ):
            raise ValueError("Lien invalide")
        return {
            "name": name,
            "token": data["token"],
            "pcId": data["pcId"],
            "expires": data["expires"],
            "server": server,
        }


async def unlink_pc(http, link):
    async with http.delete(
        link["server"] + "/v1/pc/link",
        headers={"Authorization": "Bearer " + link["token"]},
        allow_redirects=False,
    ) as response:
        return response.status == 200


async def complete(gpu, messages, draft):
    started = time.perf_counter()
    first = None
    chunks = []
    size = 0
    async with (
        asyncio.timeout(3),
        aclosing(gpu.tokens(messages, draft)) as tokens,
    ):
        async for text in tokens:
            if first is None and text.strip():
                first = time.perf_counter()
            size += len(text)
            if size > 1500:
                raise ValueError("Taille de la réponse")
            chunks.append(text)
    answer = "".join(chunks).strip()
    if not valid_text(answer) or first is None:
        raise ValueError("Réponse vide ou invalide")
    return answer, first - started, time.perf_counter() - started


async def benchmark(gpu):
    """Fixed public input. No link, account data, microphone or remote API."""
    if not await gpu.warm():
        report("Test impossible. Vérifiez le modèle et la mémoire GPU dans Ollama.")
        return 2
    probes = (
        ("fr", "Quelle est la capitale du Japon ?"),
        ("fr", "Propose un nom pour une marque de café."),
        ("fr", "Donne une idée de petit déjeuner."),
        ("en", "What is the capital of Italy?"),
        ("zh", "法国的首都是哪里？"),
        ("fr", "Quel fruit me conseilles-tu pour une tarte ?"),
    )
    fast = 0
    failures = 0
    for i, (lang, question) in enumerate(probes, 1):
        try:
            _, first, total = await complete(
                gpu,
                [
                    {
                        "role": "system",
                        "content": instruction(lang, "neutral", live=True),
                    },
                    {"role": "user", "content": question},
                ],
                False,
            )
        except (
            TimeoutError,
            ValueError,
            TypeError,
            RuntimeError,
            KeyError,
            aiohttp.ClientError,
            OSError,
        ):
            report(f"{i} · {lang} · génération non confirmée")
            failures += 1
            continue
        report(
            f"{i} · {lang} · premier texte {first * 1000:.1f} ms · réponse complète {total * 1000:.1f} ms"
        )
        fast += total < DEADLINE
    report(
        f"{fast}/{len(probes)} sous {DEADLINE * 1000:.0f} ms pour le modèle seul, {failures} échec(s)."
    )
    report(
        "Le réseau, la transcription et le son ne sont pas inclus. Mesurez aussi dans le studio."
    )
    return 2 if failures else 0


async def compute(ws, gpu, job):
    result = {"type": "failed", "id": job["id"]}
    try:
        answer, _, _ = await complete(gpu, job["messages"], job["draft"])
        result.update(type="result", text=answer, model=MODEL)
    except (
        TimeoutError,
        ValueError,
        TypeError,
        RuntimeError,
        KeyError,
        aiohttp.ClientError,
        OSError,
    ):
        pass
    if not ws.closed:
        await ws.send_json(result)


async def serve(ws, gpu, active):
    """One bounded job at a time. No command execution or local file access."""
    work = None
    current = None

    async def pulses():
        try:
            while active() and not ws.closed:
                ready = bool(await gpu.ready())
                await ws.send_json({"type": "state", "ready": ready, "model": MODEL})
                if not ready:
                    return
                await asyncio.sleep(1.7)
        finally:
            await ws.close()

    beat = asyncio.create_task(pulses())
    try:
        async for message in ws:
            if message.type != aiohttp.WSMsgType.TEXT:
                break
            job = json.loads(message.data)
            if (
                not isinstance(job, dict)
                or not isinstance(job.get("id"), str)
                or not ID.fullmatch(job["id"])
            ):
                break
            if job.get("type") == "cancel":
                if work and job["id"] == current:
                    work.cancel()
                    await asyncio.gather(work, return_exceptions=True)
                    work = current = None
                continue
            if (
                not active()
                or job.get("type") != "generate"
                or set(job) != {"id", "type", "draft", "messages"}
            ):
                break
            if work and not work.done():
                await ws.send_json({"type": "failed", "id": job["id"]})
                continue
            if work:
                await work
            current = job["id"]
            work = asyncio.create_task(compute(ws, gpu, job))
    finally:
        tasks = [beat] + ([work] if work else [])
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def join(http, link, gpu, active):
    async with http.ws_connect(
        link["server"] + "/v1/pc/ws",
        headers={"Authorization": "Bearer " + link["token"]},
        max_msg_size=98304,
        heartbeat=8,
        timeout=aiohttp.ClientWSTimeout(ws_close=1, ws_receive=None),
        compress=0,
    ) as ws:
        report("Agent connecté. Le serveur vérifie la disponibilité à chaque tour.")
        await serve(ws, gpu, active)


async def run_agent():
    where = path()
    link = load(where)
    initial = where.read_bytes()

    def active():
        return (
            time.time() < link["expires"]
            and where.is_file()
            and where.read_bytes() == initial
        )

    async with (
        connection() as service,
        aiohttp.ClientSession(
            cookie_jar=aiohttp.DummyCookieJar(), trust_env=False
        ) as local,
    ):
        gpu = OllamaGPU(local)
        delay = 1
        while active():
            try:
                if not await gpu.ready() and not await gpu.warm():
                    report(
                        "Modèle absent ou mémoire GPU insuffisante. Calcul conservé sur le VPS."
                    )
                elif active():
                    started = time.monotonic()
                    await join(service, link, gpu, active)
                    if time.monotonic() - started > 8:
                        delay = 1
            except aiohttp.WSServerHandshakeError as exc:
                if exc.status in {401, 403}:
                    report(
                        "Association refusée ou révoquée. Dissociez le PC avant de le réassocier."
                    )
                    return 2
            except (
                aiohttp.ClientError,
                OSError,
                TimeoutError,
                ValueError,
                RuntimeError,
                RecursionError,
            ):
                report("Connexion perdue. Nouvelle tentative automatique.")
            if not active():
                break
            await asyncio.sleep(delay + random.random())
            delay = min(30, delay * 2)
    return 0


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    pair = sub.add_parser("pair")
    pair.add_argument("--server", required=True)
    pair.add_argument("--device", required=True)
    for name in ("status", "run", "unpair", "benchmark"):
        sub.add_parser(name)
    args = parser.parse_args()
    if args.action == "benchmark":
        async with aiohttp.ClientSession(
            cookie_jar=aiohttp.DummyCookieJar(), trust_env=False
        ) as local:
            return await benchmark(OllamaGPU(local))
    where = path()
    if args.action == "pair":
        if where.exists() or sys.stdin is None or not sys.stdin.isatty():
            raise ValueError("Console interactive requise ou PC déjà associé")
        server = origin(args.server)
        report(
            "Ce PC pourra traiter les textes des appels autorisés de ce compte via Ollama local."
        )
        code = getpass.getpass("Code à usage unique du studio (masqué) > ").strip()
        async with connection() as http:
            link = await link_pc(http, server, code, args.device)
            try:
                save(where, link)
            except Exception:
                await unlink_pc(http, link)
                raise
        report("PC associé. Choisissez Démarrer pour activer le calcul.")
        return 0
    if not where.is_file():
        report("Non associé")
        return 2 if args.action == "run" else 0
    if args.action == "run":
        return await run_agent()
    if args.action == "status":
        record = load(where)
        report(
            (
                "Association expirée"
                if time.time() >= record["expires"]
                else "Association locale"
            )
            + " · "
            + record["name"]
        )
        async with aiohttp.ClientSession(
            cookie_jar=aiohttp.DummyCookieJar(), trust_env=False
        ) as local:
            ok = await OllamaGPU(local).warm()
        report(
            "Test Ollama réussi, modèle déclaré entièrement en VRAM."
            if ok
            else "GPU indisponible ou modèle incompatible. Le VPS reste prioritaire."
        )
        return 0
    removed = False
    try:
        record = load(where)
        async with connection() as http:
            removed = await unlink_pc(http, record)
    except (
        aiohttp.ClientError,
        ValueError,
        KeyError,
        OSError,
        TimeoutError,
        TypeError,
    ):
        pass
    where.unlink(missing_ok=True)
    report(
        "PC dissocié."
        if removed
        else "Lien local supprimé. Révoquez aussi le PC dans le studio du VPS."
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception:
        report(
            "Opération impossible. Vérifiez le lien, le certificat, le code et Ollama."
        )
        sys.exit(1)
