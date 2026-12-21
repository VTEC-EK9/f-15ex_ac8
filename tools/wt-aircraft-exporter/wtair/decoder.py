"""Read War Thunder resources with the pinned Dagor Asset Explorer parser.

The upstream parser's bundled DLLs are never loaded. Compression uses the
already-owned retoc Oodle DLL and the bundled Node zstd implementation. A missing
compression mode fails explicitly. Geometry decoding stays in the pinned parser.
"""
from pathlib import Path
import argparse
import ctypes
import hashlib
import json
import lzma
import re
import struct
import subprocess
import sys
import types
import zlib


def main(argv=None, *, parser_source=None, resource_export=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("recovery", type=Path)
    parser.add_argument("oodle", type=Path)
    parser.add_argument("node", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--textures-only", action="store_true")
    parser.add_argument("--metadata-only", action="store_true")
    args = parser.parse_args(argv)
    for value in [args.recovery, args.oodle, args.node, args.output]:
        if not value.is_absolute():
            raise ValueError("All paths must be absolute")
    root = args.recovery.resolve()
    source = root / "parser-source/src/dae"
    if parser_source is not None:
        source = parser_source
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(source))
    # These imports only supply class definitions. No QApplication is created.
    from PySide6 import QtCore, QtWidgets
    sys.modules["PyQt5"] = types.ModuleType("PyQt5")
    sys.modules["PyQt5.QtCore"] = QtCore
    sys.modules["PyQt5.QtWidgets"] = QtWidgets
    from util.fileread import BinFile, readEx, readByte

    library = ctypes.CDLL(str(args.oodle))
    decode = library.OodleLZ_Decompress
    decode.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                       ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                       ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                       ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                       ctypes.c_int]
    decode.restype = ctypes.c_ssize_t
    decompress_calls = []

    def oodle(data, size=None, maxOriginalSize=None):
        size = size if size is not None else maxOriginalSize
        if size is None:
            size = struct.unpack_from("<I", data)[0]
            data = data[4:]
        if not 0 < size < 256 * 1024 * 1024:
            raise ValueError(("Invalid decompressed size", size))
        dest = ctypes.create_string_buffer(size)
        count = decode(data, len(data), dest, size, 1, 1, 0, None, 0,
                       None, None, None, 0, 3)
        if count != size:
            raise ValueError(("Oodle size mismatch", count, size))
        decompress_calls.append({"method": "oodle", "input": len(data), "output": size})
        return dest.raw

    def zstd(data, size=None, maxOriginalSize=None):
        size = size if size is not None else maxOriginalSize
        js = "const z=require('node:zlib');let a=[];process.stdin.on('data',x=>a.push(x));process.stdin.on('end',()=>process.stdout.write(z.zstdDecompressSync(Buffer.concat(a))));"
        result = subprocess.run([str(args.node), "-e", js], input=data,
                                capture_output=True, check=True)
        if size is not None and len(result.stdout) != size:
            raise ValueError("Zstd size mismatch")
        decompress_calls.append({"method": "zstd", "input": len(data), "output": len(result.stdout)})
        return result.stdout

    class CompressedData:
        def __init__(self, file, cMethod=None):
            if cMethod is not None:
                self.cSz, self.cMethod, self.cData = len(file), cMethod, file
            else:
                self.cSz, self.cMethod = readEx(3, file), readByte(file)
                self.cData = file.read(self.cSz)

        def decompress(self, outName=None):
            functions = {0x40: zstd, 0x60: zlib.decompress,
                         0x20: lzma.decompress, 0x80: oodle}
            if self.cMethod not in functions:
                raise ValueError(("Unsupported compression method", self.cMethod))
            data = functions[self.cMethod](self.cData)
            if outName is not None:
                target = Path(outName).resolve()
                if not target.is_relative_to(args.output.resolve()):
                    raise ValueError("Refusing decompression write outside output")
                target.write_bytes(data)
            return data

        def decompressToBin(self):
            return BinFile(self.decompress())

    compression = types.ModuleType("util.decompression")
    compression.CompressedData = CompressedData
    compression.oodleDecompress = oodle
    compression.zstdDecompress = zstd
    compression.zlibDecompress = zlib.decompress
    compression.lzmaDecompress = lzma.decompress
    sys.modules[compression.__name__] = compression
    from util.assetcacher import AssetCacher
    from parse.gameres import GameResourcePack, GameResDesc
    from parse.realres import DynModel, GeomNodeTree
    from parse.material import DDSxTexturePack2

    content = root / "content.hq/pkg_cockpits/res"
    if resource_export is not None:
        return resource_export(GameResDesc, AssetCacher, GameResourcePack, DynModel,
                               GeomNodeTree, DDSxTexturePack2)
