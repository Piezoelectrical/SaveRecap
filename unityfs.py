"""
unityfs.py -- read Unity asset bundles (UnityFS) and the objects inside them, in pure Python.

Enough of the format to read the text tables and data sheets a game keeps in its
Addressables bundles: the bundle container (LZ4/LZ4HC or uncompressed blocks),
serialized files (format 9 to 22+), and objects decoded through their type trees.

    for f in Bundle(path).files():            # serialized files in the bundle
        for obj in f.objects():                # every object, with its class id
            if obj.class_id == 49:             # TextAsset
                name, text = obj.read()["m_Name"], obj.read()["m_Script"]
"""

import struct

from zstd_py import lz4_block_decompress

# Unity's shared string table for type-tree names (offsets with the top bit set point here).
COMMON = ("AABB\0AnimationClip\0AnimationCurve\0AnimationState\0Array\0Base\0BitField\0bitset\0bool\0char\0"
          "ColorRGBA\0Component\0data\0deque\0double\0dynamic_array\0FastPropertyName\0first\0float\0Font\0"
          "GameObject\0Generic Mono\0GradientNEW\0GUID\0GUIStyle\0int\0list\0long long\0map\0Matrix4x4f\0"
          "MdFour\0MonoBehaviour\0MonoScript\0m_ByteSize\0m_Curve\0m_EditorClassIdentifier\0m_EditorHideFlags\0"
          "m_Enabled\0m_ExtensionPtr\0m_GameObject\0m_Index\0m_IsArray\0m_IsStatic\0m_MetaFlag\0m_Name\0"
          "m_ObjectHideFlags\0m_PrefabInternal\0m_PrefabParentObject\0m_Script\0m_StaticEditorFlags\0m_Type\0"
          "m_Version\0Object\0pair\0PPtr<Component>\0PPtr<GameObject>\0PPtr<Material>\0PPtr<MonoBehaviour>\0"
          "PPtr<MonoScript>\0PPtr<Object>\0PPtr<Prefab>\0PPtr<Sprite>\0PPtr<TextAsset>\0PPtr<Texture>\0"
          "PPtr<Texture2D>\0PPtr<Transform>\0Prefab\0Quaternionf\0Rectf\0RectInt\0RectOffset\0second\0set\0"
          "short\0size\0SInt16\0SInt32\0SInt64\0SInt8\0staticvector\0string\0TextAsset\0TextMesh\0Texture\0"
          "Texture2D\0Transform\0TypelessData\0UInt16\0UInt32\0UInt64\0UInt8\0unsigned int\0"
          "unsigned long long\0unsigned short\0vector\0Vector2f\0Vector3f\0Vector4f\0"
          "m_ScriptingClassIdentifier\0Gradient\0Type*\0int2_storage\0int3_storage\0BoundsInt\0"
          "m_CorrespondingSourceObject\0m_PrefabInstance\0m_PrefabAsset\0FileSize\0Hash128\0"
          "RenderingLayerMask\0").encode()


class UnityError(Exception):
    pass


class Reader:
    def __init__(self, data, pos=0, big=True):
        self.d, self.p, self.big = data, pos, big

    def _u(self, fmt, n):
        v = struct.unpack_from((">" if self.big else "<") + fmt, self.d, self.p)[0]
        self.p += n
        return v

    def u8(self): return self._u("B", 1)
    def bool(self): return self._u("B", 1) != 0
    def i16(self): return self._u("h", 2)
    def u16(self): return self._u("H", 2)
    def i32(self): return self._u("i", 4)
    def u32(self): return self._u("I", 4)
    def i64(self): return self._u("q", 8)
    def u64(self): return self._u("Q", 8)
    def f32(self): return self._u("f", 4)
    def f64(self): return self._u("d", 8)

    def bytes(self, n):
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def cstr(self):
        e = self.d.index(b"\0", self.p)
        s = self.d[self.p:e].decode("utf-8", "replace")
        self.p = e + 1
        return s

    def align(self, n=4):
        self.p = (self.p + n - 1) // n * n


# ---------------------------------------------------------------------------
# The bundle container
# ---------------------------------------------------------------------------

def _decompress(data, flags, usize):
    kind = flags & 0x3F
    if kind == 0:
        return bytes(data)
    if kind in (2, 3):
        return lz4_block_decompress(bytes(data), usize)
    raise UnityError(f"unsupported bundle compression {kind}")


class Bundle:
    def __init__(self, path_or_bytes):
        data = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else open(path_or_bytes, "rb").read()
        r = Reader(data)
        if r.cstr() != "UnityFS":
            raise UnityError("not a UnityFS bundle")
        self.format = r.u32()
        r.cstr()
        self.unity = r.cstr()
        r.i64()                                     # total size
        csize, usize, flags = r.u32(), r.u32(), r.u32()
        if self.format >= 7:
            r.align(16)
        if flags & 0x80:                            # block info at the end of the file
            info = data[len(data) - csize:]
        else:
            info = r.bytes(csize)
        info = _decompress(info, flags, usize)
        ir = Reader(info)
        ir.bytes(16)
        blocks = [(ir.u32(), ir.u32(), ir.u16()) for _ in range(ir.i32())]
        self.nodes = [(ir.i64(), ir.i64(), ir.u32(), ir.cstr()) for _ in range(ir.i32())]
        if flags & 0x200:                           # padding before the first block
            r.align(16)
        out = bytearray()
        for us, cs, bf in blocks:
            out += _decompress(r.bytes(cs), bf, us)
        self.data = bytes(out)

    def files(self):
        """Serialized files in the bundle (resource .resS files are skipped)."""
        out = []
        for off, size, flags, path in self.nodes:
            if flags & 4 and not path.endswith((".resS", ".resource")):
                out.append(SerializedFile(self.data[off:off + size], path))
        return out


# ---------------------------------------------------------------------------
# Serialized files
# ---------------------------------------------------------------------------

class TypeNode:
    __slots__ = ("type", "name", "size", "flags", "level", "children")

    def __init__(self, type_, name, size, flags, level):
        self.type, self.name, self.size, self.flags, self.level = type_, name, size, flags, level
        self.children = []


def _type_tree(r, version):
    n, sbuf = r.i32(), r.i32()
    raw = []
    for _ in range(n):
        r.u16()
        level, _tflags = r.u8(), r.u8()
        to, no = r.u32(), r.u32()
        size, _idx, meta = r.i32(), r.i32(), r.i32()
        if version >= 19:
            r.u64()
        raw.append((level, to, no, size, meta))
    strings = r.bytes(sbuf)

    def s(off):
        src, off = (COMMON, off & 0x7FFFFFFF) if off & 0x80000000 else (strings, off)
        e = src.find(b"\0", off)
        return src[off:e].decode("utf-8", "replace")

    nodes = [TypeNode(s(to), s(no), size, meta, level) for level, to, no, size, meta in raw]
    stack = []
    for node in nodes:
        while stack and stack[-1].level >= node.level:
            stack.pop()
        if stack:
            stack[-1].children.append(node)
        stack.append(node)
    return nodes[0] if nodes else None


class Obj:
    def __init__(self, sf, path_id, start, size, type_idx):
        self.sf, self.path_id, self.start, self.size = sf, path_id, start, size
        t = sf.types[type_idx]
        self.class_id, self.tree, self.script_index = t["class_id"], t["tree"], t["script_index"]

    def raw(self):
        b = self.sf.data_offset + self.start
        return self.sf.data[b:b + self.size]

    def read(self):
        if not self.tree:
            raise UnityError("object has no type tree")
        r = Reader(self.sf.data, self.sf.data_offset + self.start, self.sf.big)
        return _read_node(r, self.tree)


PRIM = {"bool": "bool", "char": "u8", "UInt8": "u8", "SInt8": "u8", "short": "i16", "SInt16": "i16",
        "UInt16": "u16", "unsigned short": "u16", "int": "i32", "SInt32": "i32", "UInt32": "u32",
        "unsigned int": "u32", "Type*": "i32", "long long": "i64", "SInt64": "i64", "UInt64": "u64",
        "unsigned long long": "u64", "FileSize": "u64", "float": "f32", "double": "f64"}


def _read_node(r, node):
    t = node.type
    if t == "string":
        n = r.i32()
        v = r.bytes(n).decode("utf-8", "replace")
        r.align()
        return v
    if t in PRIM:
        v = getattr(r, PRIM[t])()
        if node.flags & 0x4000:
            r.align()
        return v
    if t == "TypelessData":
        v = r.bytes(r.i32())
        r.align()
        return v
    ch = node.children
    if ch and ch[0].type == "Array":                # vector, map, staticvector ... (wrapper around Array)
        v = _read_array(r, ch[0])
        if node.flags & 0x4000 or ch[0].flags & 0x4000:
            r.align()
        return v
    if t == "Array":
        v = _read_array(r, node)
        if node.flags & 0x4000:
            r.align()
        return v
    out = {}
    for c in ch:
        out[c.name] = _read_node(r, c)
    if node.flags & 0x4000:
        r.align()
    return out


def _read_array(r, arr):
    n = r.i32()
    item = arr.children[1]
    if item.type in ("UInt8", "char", "SInt8") and not item.children:
        return r.bytes(n)
    if item.type in PRIM and not item.children:
        fmt = PRIM[item.type]
        return [getattr(r, fmt)() for _ in range(n)]
    return [_read_node(r, item) for _ in range(n)]


class SerializedFile:
    def __init__(self, data, name=""):
        self.data, self.name = data, name
        r = Reader(data)
        r.u32(); r.u32()
        self.version = r.u32()
        self.data_offset = r.u32()
        if self.version < 9:
            raise UnityError(f"serialized file format {self.version} is too old")
        self.big = r.u8() != 0
        r.bytes(3)
        if self.version >= 22:
            r.u32(); r.i64()
            self.data_offset = r.i64()
            r.i64()
        r.big = self.big
        self.unity = r.cstr()
        r.i32()
        has_tree = r.bool() if self.version >= 13 else True
        self.types = []
        for _ in range(r.i32()):
            cid = r.i32()
            if self.version >= 16:
                r.u8()
            sidx = r.i16() if self.version >= 17 else -1
            if self.version >= 13:
                if (self.version < 16 and cid < 0) or (self.version >= 16 and cid == 114):
                    r.bytes(16)
                r.bytes(16)
            tree = None
            if has_tree:
                tree = _type_tree(r, self.version)
                if self.version >= 21:
                    r.bytes(4 * r.i32())
            self.types.append({"class_id": cid, "tree": tree, "script_index": sidx})
        if 7 <= self.version < 14:
            r.i32()
        self._objs = []
        for _ in range(r.i32()):
            if self.version >= 14:
                r.align()
            pid = r.i64() if self.version >= 14 else r.i32()
            start = r.i64() if self.version >= 22 else r.u32()
            size = r.u32()
            tidx = r.i32()
            if self.version < 16:
                r.u16()
            if self.version < 11:
                r.u16()
            if 15 <= self.version < 17:
                r.u8()
            self._objs.append((pid, start, size, tidx))

    def objects(self):
        return [Obj(self, *o) for o in self._objs]
