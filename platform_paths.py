"""
platform_paths.py -- where save folders live, across stores and setups.

Steam, Epic and GOG copies of a game normally share one save folder. What moves
it around is Windows itself (Documents synced to OneDrive, or a user-moved
"Saved Games" folder), Steam Deck / Proton, and the Xbox app (Game Pass /
Microsoft Store), which is handled in xgp.py.
"""

import os
from pathlib import Path

# Windows known-folder IDs as stored under "User Shell Folders".
_SHELL_KEYS = {
    "documents": ["Personal", "{F42EE2D3-909F-4907-8871-4C22FC0BF756}"],
    "saved_games": ["{4C5C32FF-BB9D-43B0-B5B4-2D72E54EAAA4}"],
}


def _registry_folder(kind):
    try:
        import winreg
    except ImportError:
        return []
    out = []
    for hive_path in (r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
                      r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, hive_path) as k:
                for name in _SHELL_KEYS[kind]:
                    try:
                        val, _ = winreg.QueryValueEx(k, name)
                        out.append(Path(os.path.expandvars(val)))
                    except OSError:
                        pass
        except OSError:
            pass
    return out


def _unique(paths):
    seen, out = set(), []
    for p in paths:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            out.append(Path(p))
    return out


def user_home():
    return Path(os.environ.get("USERPROFILE") or Path.home())


def documents_dirs():
    """Every place 'Documents' might be: moved folder, OneDrive, default."""
    home = user_home()
    cands = _registry_folder("documents") + [home / "Documents"]
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.environ.get(var):
            cands.append(Path(os.environ[var]) / "Documents")
    cands.append(home / "OneDrive" / "Documents")
    return _unique(cands)


def saved_games_dirs():
    home = user_home()
    return _unique(_registry_folder("saved_games") + [home / "Saved Games"])


def local_appdata():
    v = os.environ.get("LOCALAPPDATA")
    return Path(v) if v else user_home() / "AppData" / "Local"


def roaming_appdata():
    v = os.environ.get("APPDATA")
    return Path(v) if v else user_home() / "AppData" / "Roaming"


def mac_app_support():
    return Path.home() / "Library" / "Application Support"


def steam_libraries():
    """Every Steam library folder on this machine (Windows, Mac, Linux incl. Flatpak and Snap)."""
    import re
    home = Path.home()
    roots = []
    for hive, key, value in (("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"),
                             ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            import winreg
            with winreg.OpenKey(getattr(winreg, hive), key) as k:
                roots.append(Path(winreg.QueryValueEx(k, value)[0]))
        except Exception:
            pass
    roots += [home / ".local/share/Steam", home / ".steam/steam", home / ".steam/root",
              home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
              home / "snap/steam/common/.local/share/Steam",
              mac_app_support() / "Steam",
              Path("C:/Program Files (x86)/Steam")]
    libs = []
    for r in roots:
        if not r.is_dir():
            continue
        libs.append(r)
        try:
            vdf = (r / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
            libs += [Path(m.group(1).replace("\\\\", "\\")) for m in re.finditer(r'"path"\s+"([^"]+)"', vdf)]
        except OSError:
            pass
    return _unique(l for l in libs if l.is_dir())


def proton_prefixes(app_ids):
    """Steam Deck / Linux: each Windows game gets its own fake C: drive under compatdata, in any library."""
    out = []
    for lib in steam_libraries():
        for app in app_ids:
            pfx = lib / "steamapps" / "compatdata" / str(app) / "pfx" / "drive_c" / "users" / "steamuser"
            if pfx.is_dir():
                out.append(pfx)
    return out


def source_label(path):
    """Short label for where a save folder came from (shown in the app)."""
    s = str(path).replace("\\", "/").lower()
    if "/saverecap/xbox/" in s or "/packages/" in s:
        return "Xbox app"
    if "compatdata" in s:
        return "Steam Deck / Proton"
    if "/library/application support/" in s:
        return "Mac"
    if "onedrive" in s:
        return "OneDrive"
    return ""
