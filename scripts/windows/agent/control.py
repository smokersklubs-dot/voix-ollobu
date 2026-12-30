"""One Ollobu agent per Windows user session. No listening port or PID file."""

import asyncio
import ctypes
import hashlib
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

# Launched with -I from the installed tree, even if Explorer changes the CWD.
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

EVENT_MODIFY_STATE = 2
ERROR_ALREADY_EXISTS = 183
ERROR_FILE_NOT_FOUND = 2
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
KERNEL.CreateEventW.argtypes = (
    wintypes.LPVOID,
    wintypes.BOOL,
    wintypes.BOOL,
    wintypes.LPCWSTR,
)
KERNEL.CreateEventW.restype = wintypes.HANDLE
KERNEL.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
KERNEL.OpenEventW.restype = wintypes.HANDLE
KERNEL.SetEvent.argtypes = (wintypes.HANDLE,)
KERNEL.SetEvent.restype = wintypes.BOOL
KERNEL.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
KERNEL.WaitForSingleObject.restype = wintypes.DWORD
KERNEL.CloseHandle.argtypes = (wintypes.HANDLE,)
KERNEL.CloseHandle.restype = wintypes.BOOL
SUFFIX = hashlib.sha256(os.path.normcase(str(BASE)).encode()).hexdigest()[:20]
EVENT = rf"Local\Ollobu.VoiceAgent.v1.Stop.{SUFFIX}"


def report(line):
    # pythonw at sign-in has no console. Never redirect output to a persistent file.
    if sys.stdout is not None:
        print(line, flush=True)


def signal_agent(*, stop=False):
    handle = KERNEL.OpenEventW(EVENT_MODIFY_STATE, False, EVENT)
    if not handle:
        code = ctypes.get_last_error()
        if code == ERROR_FILE_NOT_FOUND:
            return False
        raise ctypes.WinError(code)
    try:
        if stop and not KERNEL.SetEvent(handle):
            raise ctypes.WinError(ctypes.get_last_error())
        return True
    finally:
        KERNEL.CloseHandle(handle)


async def supervise(handle):
    from scripts.pc_agent import run_agent

    task = asyncio.create_task(run_agent())
    while not task.done():
        # A non-blocking poll keeps native cancellation on the original event loop.
        state = KERNEL.WaitForSingleObject(handle, 0)
        if state == WAIT_OBJECT_0:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return 0
        if state != WAIT_TIMEOUT:
            raise OSError("Signal Windows indisponible")
        await asyncio.wait({task}, timeout=0.25)
    return task.result() or 0


def main(action):
    if action == "idle":
        if signal_agent():
            report("Arrêtez l’agent avec le choix 6 avant de modifier sa configuration.")
            return 3
        return 0
    if action == "state":
        report("Agent actif" if signal_agent() else "Agent arrêté")
        return 0
    if action == "stop":
        if signal_agent(stop=True):
            for _ in range(80):
                time.sleep(0.1)
                if not signal_agent():
                    break
            else:
                report(
                    "Arrêt non confirmé. Fermez la session de l'agent avant de poursuivre."
                )
                return 1
        report("Agent arrêté")
        return 0
    if action != "run":
        return 2
    if not (BASE.parent / "link.json").is_file():
        report("Associez ce PC avant de lancer Ollobu.")
        return 2
    ctypes.set_last_error(0)
    handle = KERNEL.CreateEventW(None, True, False, EVENT)
    code = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(code)
    try:
        if code == ERROR_ALREADY_EXISTS:
            report("Agent déjà actif dans cette session.")
            return 3
        os.chdir(BASE)
        return asyncio.run(supervise(handle))
    finally:
        KERNEL.CloseHandle(handle)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1]))
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception:  # noqa: BLE001 - never emit private request or credential details
        report("Démarrage impossible. Vérifiez le lien, Ollama et le modèle local.")
        sys.exit(1)
