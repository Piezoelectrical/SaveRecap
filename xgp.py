"""
xgp.py -- read Xbox app (PC Game Pass / Microsoft Store) save containers.

The Xbox app keeps saves under
    %LOCALAPPDATA%\\Packages\\<package>\\SystemAppData\\wgs\\<user id>_<title id>\\
as a containers.index file plus GUID-named folders and files. This module reads
that index (layout as documented by the community XGP-save-extractor project),
finds each save's real file name, and copies the saves into a temporary folder
laid out the way the Steam version expects. The original files are only read.
"""

import shutil
import struct
import tempfile
import uuid
from pathlib import Path

from platform_paths import local_appdata


class WgsError(Exception):
    pass


class _R:
    def __init__(self, data):
        self.d, self.p = data, 0

    def take(self, n):
        if self.p + n > len(self.d):
            raise WgsError("unexpected end of file")
        v = self.d[self.p:self.p + n]
        self.p += n
        return v

    def i32(self):
        return struct.unpack("<i", self.take(4))[0]

    def u8(self):
        return self.take(1)[0]

    def lpstr(self):
        n = self.i32()
        if n < 0 or n > 10_000:
            raise WgsError("bad string length")
        return self.take(n * 2).decode("utf-16-le", "replace").rstrip("\x00")


def read_index(user_dir):
    """[{"name": container name, "files": [{"name", "path"}]}] for one user's wgs folder."""
    r = _R((user_dir / "containers.index").read_bytes())
    r.take(4)
    count = r.i32()
    r.lpstr()                         # display name (console only)
    package = r.lpstr().split("!")[0]
    r.take(8); r.take(4); r.lpstr(); r.take(8)
    containers = []
    for _ in range(count):
        name = r.lpstr()
        r.lpstr(); r.lpstr()
        num = r.u8()
        r.take(4)
        folder = user_dir / uuid.UUID(bytes_le=r.take(16)).hex.upper()
        r.take(8); r.take(16)
        cfile = folder / f"container.{num}"
        if not cfile.is_file():
            continue
        c = _R(cfile.read_bytes())
        c.take(4)
        files = []
        for _ in range(c.i32()):
            fname = c.take(128).decode("utf-16-le", "replace").split("\x00")[0]
            g1 = uuid.UUID(bytes_le=c.take(16)).hex.upper()
            g2 = uuid.UUID(bytes_le=c.take(16)).hex.upper()
            cands = [folder / g for g in dict.fromkeys((g1, g2)) if (folder / g).is_file()]
            if len(cands) == 1:
                files.append({"name": fname, "path": cands[0]})
        containers.append({"name": name, "files": files})
    return package, containers


def user_dirs(package_match):
    """wgs user folders for packages whose folder name contains any of package_match (lowercase)."""
    base = local_appdata() / "Packages"
    out = []
    try:
        pkgs = [p for p in base.iterdir() if p.is_dir() and any(m in p.name.lower() for m in package_match)]
    except OSError:
        return out
    for pkg in pkgs:
        wgs = pkg / "SystemAppData" / "wgs"
        if not wgs.is_dir():
            continue
        for u in wgs.iterdir():
            if u.is_dir() and "_" in u.name and "backup" not in u.name.lower() \
                    and (u / "containers.index").is_file():
                out.append((pkg, u))
    return out


def _safe_parts(name):
    parts = [p for p in str(name).replace("\\", "/").split("/") if p not in ("", ".", "..")]
    return [p.replace(":", "_") for p in parts]


def materialize(package_match, layout="folders", rename=None):
    """
    Copy every Xbox app save for matching packages into a temp folder and return those folders.
      layout="folders": <container name>/<file name>   (one folder per save, e.g. Cyberpunk, Stardew)
      layout="flat":    <name> for every file           (one file per save, e.g. Clair Obscur)
      rename(container_name, file_name, first_bytes) -> file name to use, or None to keep the default.
    """
    roots = []
    for pkg, udir in user_dirs(package_match):
        try:
            _, containers = read_index(udir)
        except (WgsError, OSError, struct.error, ValueError):
            continue
        dest = Path(tempfile.gettempdir()) / "SaveRecap" / "xbox" / pkg.name / udir.name
        shutil.rmtree(dest, ignore_errors=True)
        wrote = False
        for c in containers:
            for f in c["files"]:
                try:
                    head = f["path"].open("rb").read(64)
                except OSError:
                    continue
                if layout == "flat":
                    default = f["name"] if f["name"] and f["name"].lower() not in ("data", "save") else c["name"]
                    rel = _safe_parts(default)[-1:]
                else:
                    rel = _safe_parts(c["name"]) + _safe_parts(f["name"])
                new = rename(c["name"], f["name"], head) if rename else None
                if new:
                    rel = rel[:-1] + [new] if layout == "folders" else [new]
                if not rel:
                    continue
                target = dest.joinpath(*rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f["path"], target)
                wrote = True
        if wrote:
            roots.append(dest)
    return roots


def packaged_appdata(package_match, *subpath):
    """Some store apps keep normal save folders, just redirected under LocalCache."""
    base = local_appdata() / "Packages"
    out = []
    try:
        for pkg in base.iterdir():
            if pkg.is_dir() and any(m in pkg.name.lower() for m in package_match):
                for kind in ("Roaming", "Local"):
                    p = pkg / "LocalCache" / kind / Path(*subpath)
                    if p.is_dir():
                        out.append(p)
    except OSError:
        pass
    return out
