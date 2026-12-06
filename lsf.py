"""
lsf.py -- read Larian LSF binary resources (e.g. meta.lsf inside a BG3 save).

Layout as in Norbyte's LSLib (versions 5-7):
    "LSOF" | u32 version | u64 engine version
    v6+: 10 x u32 (strings, keys, nodes, attributes, values: uncompressed size, size on disk)
         | u8 compression flags | u8 | u16 | u32 metadata format
    sections follow in that order, each compressed (flags & 0x0F: 0 none, 1 zlib, 2 LZ4 block, 3 zstd)
Returns a simple tree: {"name", "attrs": {name: value}, "children": [...]}.
Read-only; types this app doesn't need come back as raw bytes.
"""

import struct
import uuid
import zlib

from zstd_py import decompress as zstd_decompress, lz4_decompress as lz4_block_decompress


class LsfError(Exception):
    pass


def _section(data, off, raw_size, disk_size, flags):
    if raw_size == 0:
        return b"", off
    if disk_size == 0:                                   # stored
        return data[off:off + raw_size], off + raw_size
    blob = data[off:off + disk_size]
    m = flags & 0x0F
    if m == 0:
        out = blob
    elif m == 1:
        out = zlib.decompress(blob)
    elif m == 2:
        out = lz4_block_decompress(blob, raw_size)
    elif m == 3:
        out = zstd_decompress(blob, raw_size)
    else:
        raise LsfError(f"unknown compression {m}")
    return out, off + disk_size


def _strings(buf):
    tables = []
    n = struct.unpack_from("<I", buf, 0)[0]
    p = 4
    for _ in range(n):
        cnt = struct.unpack_from("<H", buf, p)[0]; p += 2
        chain = []
        for _ in range(cnt):
            ln = struct.unpack_from("<H", buf, p)[0]; p += 2
            chain.append(buf[p:p + ln].decode("utf-8", "replace")); p += ln
        tables.append(chain)
    return tables


def _value(t, b):
    if t in (20, 21, 22, 23, 29, 30):                    # strings
        return b.split(b"\0")[0].decode("utf-8", "replace")
    fmt = {1: "<B", 2: "<h", 3: "<H", 4: "<i", 5: "<I", 6: "<f", 7: "<d", 24: "<Q",
           26: "<q", 27: "<b", 32: "<q"}.get(t)
    if fmt and len(b) == struct.calcsize(fmt):
        return struct.unpack(fmt, b)[0]
    if t == 19:
        return bool(b[0]) if b else False
    if t == 31 and len(b) == 16:
        return str(uuid.UUID(bytes_le=b))
    if t in (8, 9, 10):
        return list(struct.unpack(f"<{len(b) // 4}i", b))
    if t in (11, 12, 13):
        return list(struct.unpack(f"<{len(b) // 4}f", b))
    if t == 28 and len(b) >= 6:                          # translated string: u16 version, i32 len, text
        try:
            ln = struct.unpack_from("<i", b, 2)[0]
            return b[6:6 + ln].split(b"\0")[0].decode("utf-8", "replace")
        except struct.error:
            pass
    return b


def read_lsf(data):
    if data[:4] != b"LSOF":
        raise LsfError("not an LSF file")
    version = struct.unpack_from("<I", data, 4)[0]
    if version < 5:
        raise LsfError(f"LSF version {version} isn't supported")
    off = 16
    if version >= 6:
        sizes = struct.unpack_from("<10I", data, off); off += 40
        flags, _, _, meta_fmt = struct.unpack_from("<BBHI", data, off); off += 8
        (s_raw, s_disk, k_raw, k_disk, n_raw, n_disk, a_raw, a_disk, v_raw, v_disk) = sizes
    else:
        sizes = struct.unpack_from("<8I", data, off); off += 32
        flags, _, _, meta_fmt = struct.unpack_from("<BBHI", data, off); off += 8
        (s_raw, s_disk, n_raw, n_disk, a_raw, a_disk, v_raw, v_disk) = sizes
        k_raw = k_disk = 0
    strs, off = _section(data, off, s_raw, s_disk, flags)
    _keys, off = _section(data, off, k_raw, k_disk, flags)
    nodes_b, off = _section(data, off, n_raw, n_disk, flags)
    attrs_b, off = _section(data, off, a_raw, a_disk, flags)
    vals_b, off = _section(data, off, v_raw, v_disk, flags)

    names = _strings(strs)
    name = lambda idx: names[idx >> 16][idx & 0xFFFF]
    sibling = meta_fmt == 1

    nodes, firsts = [], []
    if sibling:                                          # V3: name, parent, next sibling, first attribute
        for p in range(0, len(nodes_b), 16):
            ni, parent, _nxt, first = struct.unpack_from("<Iiii", nodes_b, p)
            nodes.append({"name": name(ni), "parent": parent, "attrs": {}, "children": []})
            firsts.append(first)
        attrs = []                                       # V3: name, type+len, next attribute, value offset
        for p in range(0, len(attrs_b), 16):
            attrs.append(struct.unpack_from("<IIiI", attrs_b, p))
        for idx, first in enumerate(firsts):
            a, guard = first, 0
            while 0 <= a < len(attrs) and guard < 100_000:
                ni, tl, nxt, voff = attrs[a]
                t, ln = tl & 0x3F, tl >> 6
                nodes[idx]["attrs"][name(ni)] = _value(t, vals_b[voff:voff + ln])
                a, guard = nxt, guard + 1
    else:                                                # V2: name, first attribute, parent
        for p in range(0, len(nodes_b), 12):
            ni, first, parent = struct.unpack_from("<Iii", nodes_b, p)
            nodes.append({"name": name(ni), "parent": parent, "attrs": {}, "children": []})
        voff = 0
        for p in range(0, len(attrs_b), 12):
            ni, tl, node = struct.unpack_from("<IIi", attrs_b, p)
            t, ln = tl & 0x3F, tl >> 6
            val = _value(t, vals_b[voff:voff + ln])
            voff += ln
            if 0 <= node < len(nodes):
                nodes[node]["attrs"][name(ni)] = val

    roots = []
    for n in nodes:
        if 0 <= n["parent"] < len(nodes):
            nodes[n["parent"]]["children"].append(n)
        else:
            roots.append(n)
    for n in nodes:
        n.pop("parent", None)
    return roots


def find(roots, name):
    """First node with this name anywhere in the tree."""
    stack = list(roots)
    while stack:
        n = stack.pop(0)
        if n["name"] == name:
            return n
        stack = n["children"] + stack
    return None


def dump(roots, indent=0):
    for n in roots:
        print("  " * indent + n["name"], {k: v for k, v in n["attrs"].items()})
        dump(n["children"], indent + 1)
