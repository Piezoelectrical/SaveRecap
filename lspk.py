"""
lspk.py -- read Larian LSPK packages (Baldur's Gate 3 .lsv saves and .pak files).

Layout (version 18, as in Norbyte's LSLib):
    "LSPK" | u32 version | u64 file list offset | u32 file list size | u8 flags | u8 priority
           | 16-byte MD5 | u16 number of parts                                  (40 bytes)
    at the file list offset: i32 number of files | i32 compressed size | LZ4 block
        -> number of files x 272-byte entries:
           256-byte name | u32 offset low | u16 offset high | u8 part | u8 flags
           | u32 size on disk | u32 uncompressed size
    entry flags & 0x0F: 0 stored, 1 zlib, 2 LZ4, 3 zstd
Read-only.
"""

import struct
import zlib

from zstd_py import decompress as zstd_decompress, lz4_decompress as lz4_block_decompress

ENTRY = struct.Struct("<256sIHBBII")


class LspkError(Exception):
    pass


class Package:
    def __init__(self, path):
        """Reads only the header and file table; files are read on demand (saves can be 20+ MB)."""
        self.path = path
        with open(path, "rb") as f:
            head = f.read(40)
            if head[:4] != b"LSPK":
                raise LspkError("not a Larian package (no LSPK signature)")
            (self.version, flo, fls, self.flags, self.priority, _md5, self.parts) = \
                struct.unpack_from("<IQIBB16sH", head, 4)
            if self.version < 15:
                raise LspkError(f"package version {self.version} isn't supported")
            self.solid = bool(self.flags & 0x04)
            f.seek(flo)
            count, csize = struct.unpack("<ii", f.read(8))
            if not 0 < count < 1_000_000 or not 0 < csize < 100_000_000:
                raise LspkError("damaged file table")
            listing = f.read(csize)
        raw = lz4_block_decompress(listing, count * ENTRY.size)
        self.files = {}
        for k in range(count):
            name, lo, hi, part, fl, disk, full = ENTRY.unpack_from(raw, k * ENTRY.size)
            name = name.split(b"\0")[0].decode("utf-8", "replace")
            self.files[name] = {"offset": lo | (hi << 32), "part": part, "flags": fl,
                                "disk": disk, "size": full}

    def names(self):
        return list(self.files)

    def read(self, name):
        e = self.files.get(name)
        if e is None:
            raise KeyError(name)
        path = self.path
        if e["part"] != 0:                                # Name.pak -> Name_1.pak, Name_2.pak ...
            from pathlib import Path as _P
            p = _P(self.path)
            path = p.with_name(f"{p.stem}_{e['part']}{p.suffix}")
            if not path.is_file():
                raise LspkError(f"missing package part {path.name}")
        with open(path, "rb") as f:
            f.seek(e["offset"])
            blob = f.read(e["disk"])
        if self.solid:
            raise LspkError("solid packages aren't supported")
        method = e["flags"] & 0x0F
        if method == 0:
            return blob
        if method == 1:
            return zlib.decompress(blob)
        if method == 2:
            return lz4_block_decompress(blob, e["size"])
        if method == 3:
            return zstd_decompress(blob, e["size"])
        raise LspkError(f"unknown compression method {method}")
