"""Disable the creation of sockets in dedicated Linux model worker threads."""

from ctypes import CDLL, c_int, c_char_p, c_uint, c_void_p
import errno
import threading
import sys

_local = threading.local()


def offline():
    # Applies only to this worker and its future children. HTTP belongs to the event loop.
    if getattr(_local, "locked", False):
        return
    if not sys.platform.startswith("linux"):
        raise RuntimeError("Run local models inside the Linux container")
    lib = CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [c_uint]
    lib.seccomp_init.restype = c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [c_char_p]
    lib.seccomp_syscall_resolve_name.restype = c_int
    lib.seccomp_rule_add.argtypes = [c_void_p, c_uint, c_int, c_uint]
    lib.seccomp_load.argtypes = [c_void_p]
    lib.seccomp_release.argtypes = [c_void_p]
    ctx = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError("Cannot initialize model isolation")
    try:
        for name in (b"socket", b"connect"):
            nr = lib.seccomp_syscall_resolve_name(name)
            if nr < 0 or lib.seccomp_rule_add(ctx, 0x00050000 | errno.EPERM, nr, 0):
                raise RuntimeError("Failed to restrict model networking")
        if lib.seccomp_load(ctx):
            raise RuntimeError("Cannot restrict model networking")
    finally:
        lib.seccomp_release(ctx)
    _local.locked = True
