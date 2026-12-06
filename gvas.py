"""
gvas.py -- small, forgiving reader for Unreal Engine save files (.sav, "GVAS").

Reads UE4 and UE5 saves, including the UE 5.4+ property-tag format. Anything it
can't decode is kept as "<N bytes>" and skipped, so one odd field never stops
the whole file from loading. Read-only: it never writes saves.

    from gvas import read_gvas
    header, props = read_gvas("EXPEDITION_0.sav")   # props is a plain dict
"""

import struct

UE5_COMPLETE_TYPE_NAME = 1012   # UE 5.4: property tags carry full type trees


class GvasError(Exception):
    pass


class Reader:
    def __init__(self, data, pos=0, end=None):
        self.d, self.p = data, pos
        self.end = len(data) if end is None else end

    def take(self, n):
        if n < 0 or self.p + n > self.end:
            raise GvasError(f"read past end at {self.p} (+{n})")
        v = self.d[self.p:self.p + n]; self.p += n; return v

    def u8(self): return self.take(1)[0]
    def i32(self): return struct.unpack("<i", self.take(4))[0]
    def u32(self): return struct.unpack("<I", self.take(4))[0]
    def i64(self): return struct.unpack("<q", self.take(8))[0]
    def u64(self): return struct.unpack("<Q", self.take(8))[0]
    def u16(self): return struct.unpack("<H", self.take(2))[0]
    def f32(self): return struct.unpack("<f", self.take(4))[0]
    def f64(self): return struct.unpack("<d", self.take(8))[0]
    def guid(self): return self.take(16).hex()

    def fstr(self):
        n = self.i32()
        if n == 0:
            return ""
        if n > 0:
            if n > 1_000_000: raise GvasError("string too long")
            return self.take(n)[:-1].decode("utf-8", "replace")
        n = -n
        if n > 1_000_000: raise GvasError("string too long")
        return self.take(n * 2)[:-2].decode("utf-16-le", "replace")


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------

def read_header(r):
    if r.take(4) != b"GVAS":
        raise GvasError("not a GVAS save file")
    h = {"save_version": r.i32(), "ue4_version": r.i32()}
    h["ue5_version"] = r.i32() if h["save_version"] >= 3 else 0
    h["engine"] = f"{r.u16()}.{r.u16()}.{r.u16()}"
    r.u32()                              # changelist
    h["branch"] = r.fstr()
    r.i32()                              # custom version format
    for _ in range(r.i32()):             # custom versions
        r.take(16); r.i32()
    h["class"] = r.fstr()
    return h


# ---------------------------------------------------------------------------
# Property tags (two formats)
# ---------------------------------------------------------------------------

def read_type_tree(r):
    """UE 5.4+: a type is a name plus N inner types, e.g. ArrayProperty(StructProperty(Vector(...)))."""
    name = r.fstr()
    return {"name": name, "inner": [read_type_tree(r) for _ in range(r.i32())]}


def legacy_tag(r, ptype):
    """Pre-5.4: type details follow the size, then a has-guid byte."""
    t = {"name": ptype, "inner": []}
    bool_val = None
    if ptype == "StructProperty":
        t["inner"] = [{"name": r.fstr(), "inner": []}]; r.take(16)
    elif ptype in ("ByteProperty", "EnumProperty"):
        t["inner"] = [{"name": r.fstr(), "inner": []}]
    elif ptype in ("ArrayProperty", "SetProperty"):
        t["inner"] = [{"name": r.fstr(), "inner": []}]
    elif ptype == "MapProperty":
        t["inner"] = [{"name": r.fstr(), "inner": []}, {"name": r.fstr(), "inner": []}]
    elif ptype == "BoolProperty":
        bool_val = bool(r.u8())
    if r.u8():
        r.take(16)
    return t, bool_val


def read_properties(r, h, end=None):
    """Read a property list up to "None". Returns a dict (repeated names get [index])."""
    out = {}
    new_fmt = h["ue5_version"] >= UE5_COMPLETE_TYPE_NAME
    while end is None or r.p < end:
        name = r.fstr()
        if name == "None" or name == "":
            break
        if new_fmt:
            ptype = read_type_tree(r)
            size = r.i32()
            flags = r.u8()
            idx = r.i32() if flags & 0x01 else 0
            if flags & 0x02: r.take(16)
            if flags & 0x04:
                ext = r.u8()
                if ext & 0x02: r.u8(); r.u8()
            bool_val = bool(flags & 0x10)
        else:
            tname = r.fstr()
            size = r.i32(); idx = r.i32()
            ptype, bool_val = legacy_tag(r, tname)
        start = r.p
        if ptype["name"] == "BoolProperty":
            val = bool_val
            r.p = start + size
        else:
            try:
                val = read_value(Reader(r.d, start, start + size), ptype, h, size)
            except (GvasError, struct.error, UnicodeDecodeError, RecursionError):
                val = f"<{size} bytes>"
            r.p = start + size
        key = name if idx == 0 else f"{name}[{idx}]"
        out[key] = val
    return out


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

SIMPLE = {
    "IntProperty": "i32", "Int32Property": "i32", "UInt32Property": "u32",
    "Int64Property": "i64", "UInt64Property": "u64", "Int16Property": "i16",
    "UInt16Property": "u16", "Int8Property": "i8",
    "FloatProperty": "f32", "DoubleProperty": "f64",
}


def read_simple(r, kind):
    if kind == "i16": return struct.unpack("<h", r.take(2))[0]
    if kind == "i8": return struct.unpack("<b", r.take(1))[0]
    return getattr(r, kind)()


def struct_name(t):
    return t["inner"][0]["name"] if t["inner"] else ""


def read_struct(r, sname, h, size=None):
    """Known engine structs are fixed binary; anything else is a nested property list."""
    big = h["ue5_version"] > 0     # UE5 uses doubles for vectors
    fl = r.f64 if big else r.f32
    if sname in ("Vector", "Vector3d", "Vector3f"):
        if sname == "Vector3f": fl = r.f32
        return {"x": fl(), "y": fl(), "z": fl()}
    if sname in ("Rotator",):
        return {"pitch": fl(), "yaw": fl(), "roll": fl()}
    if sname in ("Quat",):
        return {"x": fl(), "y": fl(), "z": fl(), "w": fl()}
    if sname in ("Vector2D",):
        return {"x": fl(), "y": fl()}
    if sname == "LinearColor":
        return [r.f32() for _ in range(4)]
    if sname == "Color":
        return list(r.take(4))
    if sname == "IntPoint":
        return [r.i32(), r.i32()]
    if sname == "Guid":
        return r.guid()
    if sname in ("DateTime", "Timespan"):
        return {"_ticks": r.i64(), "_type": sname}
    if sname in ("GameplayTagContainer",):
        return [r.fstr() for _ in range(r.i32())]
    if sname in ("GameplayTag",):
        return r.fstr()
    if sname in ("SoftObjectPath", "SoftClassPath"):
        return read_soft_path(r, h)
    return read_properties(r, h, r.end)


def read_soft_path(r, h):
    if h["ue5_version"] >= 1007:               # FTopLevelAssetPath + subpath
        pkg, asset = r.fstr(), r.fstr()
        sub = r.fstr()
        return f"{pkg}.{asset}" + (f":{sub}" if sub else "")
    path = r.fstr(); sub = r.fstr()
    return path + (f":{sub}" if sub else "")


def read_text(r):
    """FText: return the most readable string we can find, else raw size."""
    flags = r.u32()
    history = struct.unpack("<b", r.take(1))[0]
    if history == -1:                          # none / culture-invariant
        if r.u32():
            return r.fstr()
        return ""
    if history == 0:                           # base: namespace, key, source string
        r.fstr(); r.fstr()
        return r.fstr()
    if history == 11:                          # string table entry
        table, key = r.fstr(), r.fstr()
        return f"{table}:{key}"
    raise GvasError(f"text history {history}")


def read_value(r, t, h, size=None):
    n = t["name"]
    if n in SIMPLE:
        return read_simple(r, SIMPLE[n])
    if n in ("StrProperty", "NameProperty"):
        return r.fstr()
    if n in ("ObjectProperty", "ClassProperty", "WeakObjectProperty", "LazyObjectProperty"):
        return r.fstr()
    if n in ("SoftObjectProperty", "SoftClassProperty"):
        return read_soft_path(r, h)
    if n == "TextProperty":
        return read_text(r)
    if n == "EnumProperty":
        return r.fstr()
    if n == "ByteProperty":
        enum = struct_name(t)
        if size == 1 or not enum or enum == "None":
            return r.u8()
        return r.fstr()
    if n == "BoolProperty":
        return bool(r.u8())
    if n == "StructProperty":
        return read_struct(r, struct_name(t), h, size)
    if n in ("ArrayProperty", "SetProperty"):
        return read_array(r, t, h, is_set=(n == "SetProperty"))
    if n == "MapProperty":
        return read_map(r, t, h)
    raise GvasError(f"unknown type {n}")


def read_element(r, et, h):
    """One element inside an array/set/map (no tag of its own)."""
    n = et["name"]
    if n == "BoolProperty":
        return bool(r.u8())
    if n == "StructProperty":
        sname = struct_name(et)
        if not sname:                          # legacy map/set: struct type unknown
            return read_properties(r, h, r.end)
        return read_struct(r, sname, h)
    if n == "ByteProperty":
        return r.u8() if not struct_name(et) or struct_name(et) == "None" else r.fstr()
    if n == "EnumProperty":
        return r.fstr()
    return read_value(r, et, h)


def read_array(r, t, h, is_set=False):
    et = t["inner"][0] if t["inner"] else {"name": "ByteProperty", "inner": []}
    if is_set:
        r.i32()                                # removed count
    count = r.i32()
    if et["name"] == "ByteProperty" and not is_set and \
            (not struct_name(et) or struct_name(et) == "None"):
        return f"<{count} bytes>" if count > 64 else list(r.take(count))
    if et["name"] == "StructProperty" and not is_set and h["ue5_version"] < UE5_COMPLETE_TYPE_NAME:
        # Legacy arrays of structs repeat a full tag once before the elements.
        r.fstr(); r.fstr(); r.i64()
        sname = r.fstr(); r.take(16)
        if r.u8():
            r.take(16)
        et = {"name": "StructProperty", "inner": [{"name": sname, "inner": []}]}
    return [read_element(r, et, h) for _ in range(count)]


def read_map(r, t, h):
    kt, vt = (t["inner"] + [{"name": "?", "inner": []}] * 2)[:2]
    r.i32()                                    # removed count
    count = r.i32()
    out = {}
    for _ in range(count):
        if kt["name"] == "StructProperty" and not struct_name(kt):
            k = r.guid()                       # legacy struct keys are almost always GUIDs
        else:
            k = read_element(r, kt, h)
        v = read_element(r, vt, h)
        out[str(k) if not isinstance(k, str) else k] = v
    return out


# ---------------------------------------------------------------------------

def read_gvas(path_or_bytes):
    data = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) \
        else open(path_or_bytes, "rb").read()
    r = Reader(data)
    h = read_header(r)
    start = r.p
    try:
        props = read_properties(r, h)
    except GvasError:
        # Some UE5 games write one extra byte after the class name.
        r = Reader(data, start + 1)
        props = read_properties(r, h)
    return h, props


def flatten(obj, prefix=""):
    """Yield (path, value) for every leaf -- handy for --dump and for searching."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from flatten(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list) and obj and isinstance(obj[0], (dict, list)):
        for i, v in enumerate(obj):
            yield from flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, obj
