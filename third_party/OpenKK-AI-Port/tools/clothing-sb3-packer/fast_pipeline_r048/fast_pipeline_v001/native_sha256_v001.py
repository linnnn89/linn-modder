"""Windows CNG SHA-256 for Blender builds whose OpenSSL lacks fast SHA code.

This changes only the SHA implementation, never the bytes or required checks.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import sys
from contextlib import contextmanager
from pathlib import Path


def native_sha256_file(path) -> str:
    if os.name != "nt":
        digest = hashlib.sha256()
        with open(path, "rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest().upper()
    dll = ctypes.WinDLL("bcrypt.dll")
    handle = ctypes.c_void_p()
    algorithm = ctypes.c_void_p()
    u32 = ctypes.c_ulong
    dll.BCryptOpenAlgorithmProvider.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_wchar_p, ctypes.c_wchar_p, u32]
    dll.BCryptCreateHash.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, u32, ctypes.c_void_p, u32, u32]
    dll.BCryptHashData.argtypes = [ctypes.c_void_p, ctypes.c_void_p, u32, u32]
    dll.BCryptFinishHash.argtypes = [ctypes.c_void_p, ctypes.c_void_p, u32, u32]
    dll.BCryptDestroyHash.argtypes = [ctypes.c_void_p]
    dll.BCryptCloseAlgorithmProvider.argtypes = [ctypes.c_void_p, u32]

    def check(status):
        if status != 0:
            raise OSError(f"Windows CNG SHA-256 failed: NTSTATUS=0x{status & 0xffffffff:08X}")

    check(dll.BCryptOpenAlgorithmProvider(ctypes.byref(algorithm), "SHA256", None, 0))
    try:
        # Windows 7+ allocates the hash-object backing store when pbHashObject=NULL.
        check(dll.BCryptCreateHash(algorithm, ctypes.byref(handle), None, 0, None, 0, 0))
        try:
            with open(path, "rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    check(dll.BCryptHashData(handle, ctypes.c_char_p(block), len(block), 0))
            result = ctypes.create_string_buffer(32)
            check(dll.BCryptFinishHash(handle, result, 32, 0))
            return result.raw.hex().upper()
        finally:
            dll.BCryptDestroyHash(handle)
    finally:
        dll.BCryptCloseAlgorithmProvider(algorithm, 0)


@contextmanager
def native_file_hashing_scope(roots):
    """Use CNG for explicit exporter modules in this single Blender process."""
    roots = tuple(Path(root).resolve() for root in roots)
    previous = []
    for module in list(sys.modules.values()):
        file = getattr(module, "__file__", None)
        function = getattr(module, "sha256_file", None)
        if not file or not callable(function):
            continue
        path = Path(file).resolve()
        if any(path.is_relative_to(root) for root in roots):
            previous.append((module, function))
            module.sha256_file = native_sha256_file
    try:
        yield {"backend": "WINDOWS_CNG_SHA256" if os.name == "nt" else "HASHLIB_SHA256",
               "moduleCount": len(previous), "requiredFileChecksSkipped": 0}
    finally:
        for module, function in previous:
            module.sha256_file = function
