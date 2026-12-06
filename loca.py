"""
loca.py -- read Larian .loca localization tables (the game's translated text).

    "LOCA" | u32 entry count | u32 offset of the texts
    entries: 64-byte key (handle such as h1234...g5678...) | u16 version | u32 text length
    texts: UTF-8, one after another, in entry order
"""

import struct


def read_loca(data, wanted=None):
    """{handle: text}. With wanted (a set of handles), keep only those."""
    if data[:4] != b"LOCA":
        raise ValueError("not a .loca file")
    count, texts = struct.unpack_from("<II", data, 4)
    out, p, t = {}, 12, texts
    for _ in range(count):
        key = data[p:p + 64].split(b"\0")[0].decode("ascii", "replace")
        _ver, ln = struct.unpack_from("<HI", data, p + 64)
        p += 70
        if wanted is None or key in wanted:
            out[key] = data[t:t + ln].split(b"\0")[0].decode("utf-8", "replace")
        t += ln
    return out
