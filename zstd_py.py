"""
zstd_py.py -- decompress Zstandard data (and LZ4 blocks) with nothing but Python.

decompress() uses Python 3.14's built-in compression.zstd or the "zstandard"
package when either is available, and otherwise falls back to the pure-Python
decoder below (RFC 8878; dictionaries not supported). The fallback is slower
but fine for the small files this app needs.
"""

import struct

try:                                    # Python 3.14+
    from compression import zstd as _std_zstd
except ImportError:
    _std_zstd = None
try:
    import zstandard as _zstandard
except ImportError:
    _zstandard = None


class ZstdError(Exception):
    pass


def decompress(data, size_hint=None):
    if _std_zstd is not None:
        return _std_zstd.decompress(data)
    if _zstandard is not None:
        return _zstandard.ZstdDecompressor().decompress(data, max_output_size=size_hint or 0)
    return decompress_py(data)


# ===========================================================================
# LZ4 block format
# ===========================================================================

LZ4_FRAME_MAGIC = b"\x04\x22\x4d\x18"


def lz4_decompress(src, uncompressed_size=None):
    """LZ4 frame or raw block, whichever the data is."""
    if bytes(src[:4]) == LZ4_FRAME_MAGIC:
        return lz4_frame_decompress(src)
    return lz4_block_decompress(src, uncompressed_size)


def lz4_frame_decompress(src):
    if bytes(src[:4]) != LZ4_FRAME_MAGIC:
        raise ZstdError("not an LZ4 frame")
    flg = src[4]
    i = 6                                         # magic, FLG, BD
    if flg & 0x08:
        i += 8                                    # content size
    if flg & 0x01:
        i += 4                                    # dictionary id
    i += 1                                        # header checksum
    block_checksum = flg & 0x10
    out = bytearray()
    while i + 4 <= len(src):
        size = struct.unpack_from("<I", src, i)[0]; i += 4
        if size == 0:
            break
        raw = size & 0x80000000
        size &= 0x7FFFFFFF
        chunk = src[i:i + size]; i += size
        if raw:
            out += chunk
        else:
            _lz4_block_into(chunk, out)           # blocks may refer back into earlier blocks
        if block_checksum:
            i += 4
    return bytes(out)


def lz4_block_decompress(src, uncompressed_size):
    out = bytearray()
    _lz4_block_into(src, out)
    if uncompressed_size is not None and len(out) != uncompressed_size:
        raise ZstdError(f"LZ4 size mismatch ({len(out)} != {uncompressed_size})")
    return bytes(out)


def _lz4_block_into(src, out):
    i, n = 0, len(src)
    while i < n:
        token = src[i]; i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[i]; i += 1
                lit += b
                if b != 255:
                    break
        out += src[i:i + lit]; i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8); i += 2
        if off == 0 or off > len(out):
            raise ZstdError("bad LZ4 offset")
        ml = token & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(out) - off
        if off >= ml:
            out += out[start:start + ml]
        else:
            for k in range(ml):
                out.append(out[start + k])


# ===========================================================================
# Bit readers
# ===========================================================================

class ForwardBits:
    """Little-endian bit reader (FSE table descriptions)."""

    def __init__(self, data, start=0):
        self.d, self.bit = data, start * 8

    def read(self, n):
        if n == 0:
            return 0
        byte, off = self.bit >> 3, self.bit & 7
        chunk = int.from_bytes(self.d[byte:byte + 8], "little")
        self.bit += n
        return (chunk >> off) & ((1 << n) - 1)

    def byte_pos(self):
        return (self.bit + 7) >> 3


class BackwardBits:
    """Zstd's reversed bitstream: starts at the last byte's highest set bit and reads toward the start."""

    def __init__(self, data, start, end):
        self.d, self.start = data, start
        last = data[end - 1]
        if last == 0:
            raise ZstdError("bitstream missing end marker")
        self.pos = (end - start) * 8 - (8 - last.bit_length()) - 1   # bits available

    def read(self, n):
        if n == 0:
            return 0
        self.pos -= n
        p = self.pos
        if p < 0:                               # reading past the start: pad with zeros
            v = self._bits(0, n + p) << (-p) if n + p > 0 else 0
            return v
        return self._bits(p, n)

    def _bits(self, p, n):
        lo = p >> 3
        hi = (p + n + 7) >> 3
        chunk = int.from_bytes(self.d[self.start + lo:self.start + hi], "little")
        return (chunk >> (p & 7)) & ((1 << n) - 1)

    def peek(self, n):
        p = self.pos - n
        if p >= 0:
            return self._bits(p, n)
        return self._bits(0, self.pos) << (-p) if self.pos > 0 else 0

    def skip(self, n):
        self.pos -= n

    def overflowed(self):
        return self.pos < 0


# ===========================================================================
# FSE
# ===========================================================================

def read_fse_description(data, start, max_symbol, max_log):
    """Returns (normalized counts, accuracy log, bytes used)."""
    br = ForwardBits(data, start)
    log = br.read(4) + 5
    if log > max_log:
        raise ZstdError("FSE accuracy log too large")
    remaining = (1 << log) + 1
    threshold = 1 << log
    nbits = log + 1
    counts, sym = [], 0
    while remaining > 1 and sym <= max_symbol:
        # Variable-length value: low values use one bit fewer.
        maxv = 2 * threshold - 1 - remaining
        v = br.read(nbits - 1)
        if v < maxv:
            val = v
        else:
            v |= br.read(1) << (nbits - 1)
            val = v - maxv if v >= threshold else v
        prob = val - 1
        counts.append(prob)
        sym += 1
        remaining -= abs(prob) if prob != 0 else 0
        if prob == 0:
            while True:
                rep = br.read(2)
                counts.extend([0] * rep)
                sym += rep
                if rep != 3:
                    break
        while remaining < threshold and threshold > 1:
            nbits -= 1
            threshold >>= 1
    if remaining != 1:
        raise ZstdError("corrupt FSE description")
    return counts, log, br.byte_pos() - start


def build_fse_table(counts, log):
    size = 1 << log
    symbols = [0] * size
    high = size - 1
    next_state = [0] * len(counts)
    for s, c in enumerate(counts):
        if c == -1:
            symbols[high] = s
            high -= 1
            next_state[s] = 1
        else:
            next_state[s] = c
    step = (size >> 1) + (size >> 3) + 3
    mask = size - 1
    pos = 0
    for s, c in enumerate(counts):
        for _ in range(max(c, 0)):
            symbols[pos] = s
            pos = (pos + step) & mask
            while pos > high:
                pos = (pos + step) & mask
    table = []
    for st in range(size):
        s = symbols[st]
        ns = next_state[s]
        next_state[s] += 1
        nb = log - (ns.bit_length() - 1)
        table.append((s, nb, (ns << nb) - size))
    return table, log


def rle_table(sym):
    return [(sym, 0, 0)], 0


# ===========================================================================
# Huffman (literals)
# ===========================================================================

def build_huffman(weights):
    total = sum((1 << (w - 1)) for w in weights if w)
    if total == 0:
        raise ZstdError("empty Huffman weights")
    max_bits = total.bit_length()
    left = (1 << max_bits) - total
    if left & (left - 1):
        raise ZstdError("bad Huffman weights")
    weights = list(weights) + [left.bit_length()]
    table = [None] * (1 << max_bits)
    pos = 0
    for w in range(1, max_bits + 1):
        for sym, sw in enumerate(weights):
            if sw == w:
                n = 1 << (w - 1)
                entry = (sym, max_bits + 1 - w)
                for k in range(pos, pos + n):
                    table[k] = entry
                pos += n
    return table, max_bits


def read_huffman_description(data, i):
    """Returns (table, max_bits, bytes used)."""
    hb = data[i]
    if hb < 128:
        csize = hb
        counts, log, used = read_fse_description(data, i + 1, 255, 6)
        table, _ = build_fse_table(counts, log)
        br = BackwardBits(data, i + 1 + used, i + 1 + csize)
        s1 = br.read(log); s2 = br.read(log)
        weights = []
        while True:
            sym, nb, base = table[s1]
            weights.append(sym)
            s1 = base + br.read(nb)
            if br.overflowed():
                weights.append(table[s2][0]); break
            sym, nb, base = table[s2]
            weights.append(sym)
            s2 = base + br.read(nb)
            if br.overflowed():
                weights.append(table[s1][0]); break
            if len(weights) > 255:
                raise ZstdError("too many Huffman weights")
        t, mb = build_huffman(weights)
        return t, mb, 1 + csize
    n = hb - 127
    weights = []
    for k in range(n):
        b = data[i + 1 + k // 2]
        weights.append(b >> 4 if k % 2 == 0 else b & 15)
    t, mb = build_huffman(weights)
    return t, mb, 1 + (n + 1) // 2


def huffman_stream(data, start, end, table, max_bits, count, out):
    br = BackwardBits(data, start, end)
    for _ in range(count):
        sym, nb = table[br.peek(max_bits)]
        out.append(sym)
        br.skip(nb)


# ===========================================================================
# Sequences
# ===========================================================================

LL_DEFAULT = ([4, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 2, 1, 1, 1, 1, 1,
               -1, -1, -1, -1], 6)
ML_DEFAULT = ([1, 4, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
               1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1, -1, -1], 6)
OF_DEFAULT = ([1, 1, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1], 5)

LL_BASE = list(range(16)) + [16, 18, 20, 22, 24, 28, 32, 40, 48, 64, 128, 256, 512, 1024, 2048, 4096,
                             8192, 16384, 32768, 65536]
LL_BITS = [0] * 16 + [1, 1, 1, 1, 2, 2, 3, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
ML_BASE = [i + 3 for i in range(32)] + [35, 37, 39, 41, 43, 47, 51, 59, 67, 83, 99, 131, 259, 515, 1027,
                                        2051, 4099, 8195, 16387, 32771, 65539]
ML_BITS = [0] * 32 + [1, 1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]

_PREDEF = {}


def _predefined(kind):
    if kind not in _PREDEF:
        counts, log = {"ll": LL_DEFAULT, "ml": ML_DEFAULT, "of": OF_DEFAULT}[kind]
        _PREDEF[kind] = build_fse_table(counts, log)
    return _PREDEF[kind]


class _FrameState:
    def __init__(self):
        self.huff = None
        self.tables = {"ll": None, "of": None, "ml": None}
        self.rep = [1, 4, 8]


def _decode_block(data, i, end, out, st):
    # ---- literals
    b0 = data[i]
    ltype, sf = b0 & 3, (b0 >> 2) & 3
    literals = bytearray()
    if ltype in (0, 1):
        if sf in (0, 2):
            size, hl = b0 >> 3, 1
        elif sf == 1:
            size, hl = (b0 >> 4) + (data[i + 1] << 4), 2
        else:
            size, hl = (b0 >> 4) + (data[i + 1] << 4) + (data[i + 2] << 12), 3
        i += hl
        if ltype == 0:
            literals += data[i:i + size]; i += size
        else:
            literals += bytes([data[i]]) * size; i += 1
    else:
        if sf in (0, 1):
            v = int.from_bytes(data[i:i + 3], "little"); hl = 3
            regen, csize = (v >> 4) & 0x3FF, (v >> 14) & 0x3FF
        elif sf == 2:
            v = int.from_bytes(data[i:i + 4], "little"); hl = 4
            regen, csize = (v >> 4) & 0x3FFF, (v >> 18) & 0x3FFF
        else:
            v = int.from_bytes(data[i:i + 5], "little"); hl = 5
            regen, csize = (v >> 4) & 0x3FFFF, (v >> 22) & 0x3FFFF
        streams = 1 if sf == 0 else 4
        i += hl
        lend = i + csize
        if ltype == 2:
            table, mb, used = read_huffman_description(data, i)
            st.huff = (table, mb)
            i += used
        elif st.huff is None:
            raise ZstdError("treeless literals without a previous table")
        table, mb = st.huff
        if streams == 1:
            huffman_stream(data, i, lend, table, mb, regen, literals)
        else:
            s1, s2, s3 = struct.unpack_from("<HHH", data, i)
            i += 6
            per = (regen + 3) // 4
            bounds = [i, i + s1, i + s1 + s2, i + s1 + s2 + s3, lend]
            for k in range(4):
                n = per if k < 3 else regen - 3 * per
                huffman_stream(data, bounds[k], bounds[k + 1], table, mb, n, literals)
        i = lend

    # ---- sequences
    b0 = data[i]
    if b0 == 0:
        nseq, i = 0, i + 1
    elif b0 < 128:
        nseq, i = b0, i + 1
    elif b0 < 255:
        nseq, i = ((b0 - 128) << 8) + data[i + 1], i + 2
    else:
        nseq, i = data[i + 1] + (data[i + 2] << 8) + 0x7F00, i + 3
    if nseq == 0:
        out += literals
        return
    modes = data[i]; i += 1
    for kind, shift, maxs, maxlog in (("ll", 6, 35, 9), ("of", 4, 31, 8), ("ml", 2, 52, 9)):
        m = (modes >> shift) & 3
        if m == 0:
            st.tables[kind] = _predefined(kind)
        elif m == 1:
            st.tables[kind] = rle_table(data[i]); i += 1
        elif m == 2:
            counts, log, used = read_fse_description(data, i, maxs, maxlog)
            st.tables[kind] = build_fse_table(counts, log); i += used
        elif st.tables[kind] is None:
            raise ZstdError("repeat mode without a previous table")
    (llt, lll), (oft, ofl), (mlt, mll) = st.tables["ll"], st.tables["of"], st.tables["ml"]
    br = BackwardBits(data, i, end)
    ls, os_, ms = br.read(lll), br.read(ofl), br.read(mll)
    rep = st.rep
    lit_pos = 0
    for n in range(nseq):
        llc, ofc, mlc = llt[ls][0], oft[os_][0], mlt[ms][0]
        ofv = (1 << ofc) + br.read(ofc)
        ml = ML_BASE[mlc] + br.read(ML_BITS[mlc])
        ll = LL_BASE[llc] + br.read(LL_BITS[llc])
        if ofv > 3:
            off = ofv - 3
            rep[2], rep[1], rep[0] = rep[1], rep[0], off
        else:
            idx = ofv - 1 + (1 if ll == 0 else 0)
            if idx == 0:
                off = rep[0]
            else:
                off = rep[0] - 1 if idx == 3 else rep[idx]
                if idx >= 2:
                    rep[2] = rep[1]
                rep[1], rep[0] = rep[0], off
        out += literals[lit_pos:lit_pos + ll]
        lit_pos += ll
        start = len(out) - off
        if start < 0:
            raise ZstdError("offset beyond output")
        if off >= ml:
            out += out[start:start + ml]
        else:
            for k in range(ml):
                out.append(out[start + k])
        if n != nseq - 1:
            _, nb, base = llt[ls]; ls = base + br.read(nb)
            _, nb, base = mlt[ms]; ms = base + br.read(nb)
            _, nb, base = oft[os_]; os_ = base + br.read(nb)
    out += literals[lit_pos:]


def decompress_py(data):
    data = bytes(data)
    out = bytearray()
    i = 0
    while i < len(data):
        magic = struct.unpack_from("<I", data, i)[0]
        if magic & 0xFFFFFFF0 == 0x184D2A50:            # skippable frame
            i += 8 + struct.unpack_from("<I", data, i + 4)[0]
            continue
        if magic != 0xFD2FB528:
            raise ZstdError("not zstd data")
        i += 4
        fhd = data[i]; i += 1
        fcs_flag, single, checksum, did_flag = fhd >> 6, (fhd >> 5) & 1, (fhd >> 2) & 1, fhd & 3
        if not single:
            i += 1                                      # window descriptor
        did_len = {0: 0, 1: 1, 2: 2, 3: 4}[did_flag]
        if did_len and int.from_bytes(data[i:i + did_len], "little"):
            raise ZstdError("zstd dictionaries aren't supported")
        i += did_len
        i += {0: 1 if single else 0, 1: 2, 2: 4, 3: 8}[fcs_flag]
        frame_out = bytearray()
        st = _FrameState()
        while True:
            h = int.from_bytes(data[i:i + 3], "little"); i += 3
            last, btype, bsize = h & 1, (h >> 1) & 3, h >> 3
            if btype == 0:
                frame_out += data[i:i + bsize]; i += bsize
            elif btype == 1:
                frame_out += bytes([data[i]]) * bsize; i += 1
            elif btype == 2:
                _decode_block(data, i, i + bsize, frame_out, st); i += bsize
            else:
                raise ZstdError("reserved block type")
            if last:
                break
        if checksum:
            i += 4
        out += frame_out
    return bytes(out)
