"""Load the optional Oodle decoder when an asset actually requires it."""
import ctypes
from functools import lru_cache

from .runtime import dependency


class OodleUnavailable(ValueError):
    """An Oodle-compressed asset needs a DLL that this install cannot load."""


@lru_cache(maxsize=1)
def open_decoder(path):
    try:
        decode = ctypes.CDLL(str(path)).OodleLZ_Decompress
    except (AttributeError, OSError) as error:
        raise OodleUnavailable(
            "This asset uses Oodle compression. Run Install.ps1 -OodleDll "
            'with the full path to a compatible oo2core_9_win64.dll.'
        ) from error
    decode.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
    ]
    decode.restype = ctypes.c_ssize_t
    return decode


def decompress(data, size, path=None):
    if not 0 < size <= 256 * 1024 * 1024:
        raise ValueError(f"Invalid Oodle decompressed size: {size}")
    if path is None:
        path = dependency('oodle', required=False)
    decode = open_decoder(path)
    dest = ctypes.create_string_buffer(size)
    count = decode(data, len(data), dest, size, 1, 1, 0, None, 0,
                   None, None, None, 0, 3)
    if count != size:
        raise ValueError(f"Oodle decompression returned {count} bytes, expected {size}")
    return dest.raw
