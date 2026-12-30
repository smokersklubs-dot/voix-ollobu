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

from engine import pc_wire
from engine.audio import pcm_info
from engine.dialogue import instruction
from engine.pc import DEADLINE, ID, LABEL, MODEL, TOKEN, valid_text
from engine.pc_ollama import SUPPORTED, OllamaGPU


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


def user_directory():
    if sys.platform != "win32":
        raise RuntimeError("Le stockage utilisateur exige Windows")
    return Path(os.environ["LOCALAPPDATA"]) / "Ollobu" / "VoiceAgent"


def path():
    return user_directory() / "link.json"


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


def settings_file():
    return user_directory() / "Runtime" / "compute.json"


def options():
    if sys.platform != "win32" or not settings_file().is_file():
        return MODEL, False
    with settings_file().open("rb") as file:
        data = json.loads(file.read(1025))
    if (
        not isinstance(data, dict)
        or set(data) != {"model", "audio"}
        or data["model"] not in SUPPORTED
        or type(data["audio"]) is not bool
    ):
        raise ValueError("Configuration invalide")
    return data["model"], data["audio"]


def configure(model, audio):
    if model not in SUPPORTED or type(audio) is not bool:
        raise ValueError("Configuration invalide")
    dest = settings_file()
    temp = dest.with_name("compute-" + os.urandom(8).hex() + ".tmp")
    with temp.open("x", encoding="utf-8") as file:
        json.dump({"model": model, "audio": audio}, file)
    os.replace(temp, dest)
    report("Options enregistrées. Redémarrez l’agent pour appliquer la configuration.")
    return 0


def valid_job(job, services):
    kind = job.get("type")
    if kind == "generate":
        return set(job) == {"id", "type", "draft", "messages"}
    if kind not in services or not pc_wire.allowed(kind, job):
        return False
    if kind == "stt":
        return set(job) == {"type", "id", "lang", "pcm"}
    return set(job) == {"type", "id", "voice", "text", "speed"} and valid_text(
        job["text"]
    )


async def compute(ws, gpu, job, *, audio=None, model=MODEL):
    result = {"type": "failed", "id": job["id"]}
    try:
        if job["type"] == "generate":
            answer, _, _ = await complete(gpu, job["messages"], job["draft"])
            result.update(type="result", text=answer, model=model)
        elif job["type"] == "stt" and audio is not None:
            async with asyncio.timeout(3):
                result_asr = await audio.transcribe(
                    pc_wire.decode(job["pcm"]), job["lang"]
                )
            if (
                isinstance(result_asr, dict)
                and valid_text(result_asr.get("text"))
                and result_asr.get("lang") == job["lang"]
                and result_asr.get("uncertain") is False
            ):
                result.update(
                    type="result",
                    task="stt",
                    text=result_asr["text"],
                    lang=job["lang"],
                    uncertain=False,
                )
        elif job["type"] == "tts" and audio is not None:
            async with asyncio.timeout(3):
                response = await audio.speak(job["text"], job["voice"], job["speed"])
            raw, _ = pcm_info(response, 24000)
            if 2400 <= len(raw) <= pc_wire.MAX_OUTPUT:
                result.update(type="result", task="tts", pcm=pc_wire.encode(raw))
    except Exception:
        # Never expose transcripts, wave fragments or native error strings on the wire.
        pass
    if not ws.closed:
        await ws.send_json(result)


async def serve(ws, gpu, active, *, audio=None, services=(), model=MODEL):
    """One bounded job at a time. No command execution or local file access."""
    work = None
    current = None

    async def pulses():
        retry = None
        retry_at = time.monotonic() + 30
        try:
            while active() and not ws.closed:
                ready = bool(await gpu.ready())
                state = {"type": "state", "ready": ready, "model": model}
                if services:
                    state["services"] = sorted(services)
                await ws.send_json(state)
                if not ready and not services:
                    return
                if retry is not None and retry.done():
                    await asyncio.gather(retry, return_exceptions=True)
                    retry = None
                    retry_at = time.monotonic() + 30
                if not ready and retry is None and time.monotonic() >= retry_at:
                    retry = asyncio.create_task(gpu.warm())
                await asyncio.sleep(1.7)
        finally:
            if retry:
                retry.cancel()
                await asyncio.gather(retry, return_exceptions=True)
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
            if not active() or not valid_job(job, services):
                break
            if work and not work.done():
                await ws.send_json({"type": "failed", "id": job["id"]})
                continue
            if work:
                await work
            current = job["id"]
            work = asyncio.create_task(compute(ws, gpu, job, audio=audio, model=model))
    finally:
        tasks = [beat] + ([work] if work else [])
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def join(http, link, gpu, active, *, audio=None, services=(), model=MODEL):
    async with http.ws_connect(
        link["server"] + "/v1/pc/ws",
        headers={"Authorization": "Bearer " + link["token"]},
        max_msg_size=pc_wire.MAX_AGENT_FRAME if "stt" in services else 98304,
        heartbeat=8,
        timeout=aiohttp.ClientWSTimeout(ws_close=1, ws_receive=None),
        compress=0,
    ) as ws:
        report("Agent connecté. Le serveur vérifie la disponibilité à chaque tour.")
        await serve(ws, gpu, active, audio=audio, services=services, model=model)


async def run_agent():
    where = path()
    link = load(where)
    initial = where.read_bytes()
    model, enable_audio = options()

    def active():
        return (
            time.time() < link["expires"]
            and where.is_file()
            and where.read_bytes() == initial
            and options() == (model, enable_audio)
        )

    async with (
        connection() as service,
        aiohttp.ClientSession(
            cookie_jar=aiohttp.DummyCookieJar(), trust_env=False
        ) as local,
    ):
        audio = None
        services = ()
        try:
            if enable_audio and active():
                try:
                    from engine.pc_audio import PCAudio

                    audio = PCAudio()
                    services = tuple(
                        sorted(set(await audio.warm()).intersection(pc_wire.KINDS))
                    )
                except Exception:
                    report(
                        "Module audio local indisponible. Repli audio sur le serveur."
                    )
                if services:
                    report("Calcul audio prêt sur le PC · " + ", ".join(services))
            gpu = OllamaGPU(local, model=model)
            delay = 1
            while active():
                try:
                    if not await gpu.ready() and not await gpu.warm() and not services:
                        report(
                            "Modèle absent ou mémoire GPU insuffisante. Calcul conservé sur le VPS."
                        )
                    elif active():
                        started = time.monotonic()
                        await join(
                            service,
                            link,
                            gpu,
                            active,
                            audio=audio,
                            services=services,
                            model=model,
                        )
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
        finally:
            if audio is not None:
                await audio.close()
    return 0


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    pair = sub.add_parser("pair")
    pair.add_argument("--server", required=True)
    pair.add_argument("--device", required=True)
    config = sub.add_parser("configure")
    config.add_argument("--model", choices=SUPPORTED, required=True)
    config.add_argument("--audio", choices=("on", "off"), required=True)
    for name in ("status", "run", "unpair", "benchmark", "compare"):
        sub.add_parser(name)
    args = parser.parse_args()
    if args.action == "configure":
        return configure(args.model, args.audio == "on")
    if args.action in ("benchmark", "compare"):
        async with aiohttp.ClientSession(
            cookie_jar=aiohttp.DummyCookieJar(), trust_env=False
        ) as local:
            if args.action == "compare":
                from engine.pc_compare import compare

                return await compare(local, complete)
            selected = options()[0]
            return await benchmark(OllamaGPU(local, model=selected))
    where = path()
    if args.action == "pair":
        if where.exists() or sys.stdin is None or not sys.stdin.isatty():
            raise ValueError("Console interactive requise ou PC déjà associé")
        server = origin(args.server)
        report(
            "Ce PC pourra traiter le dialogue et, sur autorisation supplémentaire, le son de vos appels."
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
            model, local_audio = options()
            report(
                "Modèle choisi · "
                + model
                + " · audio PC "
                + ("autorisé" if local_audio else "désactivé")
            )
            ok = await OllamaGPU(local, model=model).warm()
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
