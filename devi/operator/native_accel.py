"""Optional C-ABI Native Accelerator (libnative_fast.so) with 100% pure-Python fallback."""

from __future__ import annotations

import ctypes
from pathlib import Path

_LIB_PATH = Path(__file__).resolve().parent / "libnative_fast.so"
_LIB = None

if _LIB_PATH.exists():
    try:
        _lib = ctypes.CDLL(str(_LIB_PATH))
        _lib.fast_fnv1a_64.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
        _lib.fast_fnv1a_64.restype = ctypes.c_uint64
        _lib.fast_icontains_ascii.argtypes = [
            ctypes.c_char_p,
            ctypes.c_size_t,
            ctypes.c_char_p,
            ctypes.c_size_t,
        ]
        _lib.fast_icontains_ascii.restype = ctypes.c_int
        _LIB = _lib
    except OSError:
        _LIB = None

HAS_NATIVE_C = _LIB is not None


def fast_fnv1a_64(data: bytes) -> int:
    """Compute 64-bit FNV-1a hash via native C library or pure-Python fallback."""
    if _LIB is not None:
        return int(_LIB.fast_fnv1a_64(data, len(data)))
    h = 14695981039346656037
    for b in data:
        h ^= b
        h = (h * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def fast_icontains_ascii(haystack: bytes, needle: bytes) -> bool:
    """Case-insensitive ASCII substring check via native C or Python fallback."""
    if not needle:
        return True
    if _LIB is not None:
        return bool(_LIB.fast_icontains_ascii(haystack, len(haystack), needle, len(needle)))
    return needle.lower() in haystack.lower()

