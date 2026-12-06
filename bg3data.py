"""
bg3data.py -- quest journal definitions and their English text, read from YOUR Baldur's Gate 3 install.

The save only stores quest IDs. Titles, journal entries and objectives live in the game's
own data (Gustav.pak -> Story/Journal/*.lsx, Localization/English.pak -> *.loca). This reads
them locally and caches the result in %APPDATA%\\SaveRecap, keyed by the game files' size and
date, so it only happens once per game update. Nothing here ships game text.
"""

import json
import os
import re
import string
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import lspk
import loca

HANDLE = re.compile(r"h[0-9a-f]{8}g[0-9a-f]{4}g[0-9a-f]{4}g[0-9a-f]{4}g[0-9a-f]{12}")
JOURNAL_FILES = ("quest_prototypes.lsx", "objective_prototypes.lsx", "questcategory_prototypes.lsx")
CACHE_VERSION = 2


# ---------------------------------------------------------------------------
# Finding the install
# ---------------------------------------------------------------------------

def _reg(hive_name, path, value):
    try:
        import winreg
        hive = getattr(winreg, hive_name)
        with winreg.OpenKey(hive, path) as k:
            return winreg.QueryValueEx(k, value)[0]
    except Exception:
        return None


def game_data_dirs():
    """Every Baldur's Gate 3 'Data' folder we can find (Steam libraries, GOG, Xbox app, common places)."""
    cands = []
    steam = [_reg("HKEY_CURRENT_USER", r"Software\Valve\Steam", "SteamPath"),
             _reg("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
             str(Path.home() / ".local/share/Steam"), str(Path.home() / ".steam/steam")]
    gog = _reg("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\GOG.com\Games\1456460669", "path")
    libs = []
    for s in filter(None, steam):
        libs.append(Path(s))
        try:
            vdf = (Path(s) / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
            libs += [Path(m.group(1).replace("\\\\", "\\")) for m in re.finditer(r'"path"\s+"([^"]+)"', vdf)]
        except OSError:
            pass
    try:
        from platform_paths import steam_libraries
        libs += steam_libraries()
    except Exception:
        pass
    for lib in libs:
        game = lib / "steamapps" / "common" / "Baldurs Gate 3"
        cands += [game / "Data", game / "Baldur's Gate 3.app" / "Contents" / "Data"]   # Windows/Linux, Mac
    for apps in (Path("/Applications"), Path.home() / "Applications"):                 # GOG / App Store on Mac
        cands.append(apps / "Baldur's Gate 3.app" / "Contents" / "Data")
    if gog:
        cands.append(Path(gog) / "Data")
    if sys.platform == "win32":
        for d in string.ascii_uppercase:
            root = Path(f"{d}:\\")
            if not root.exists():
                continue
            for sub in ("Program Files (x86)\\Steam\\steamapps\\common", "Program Files\\Steam\\steamapps\\common",
                        "SteamLibrary\\steamapps\\common", "Steam\\steamapps\\common",
                        "Games\\Steam\\steamapps\\common", "GOG Games", "Games", "XboxGames"):
                for name in ("Baldurs Gate 3", "Baldur's Gate 3"):
                    cands += [root / sub / name / "Data", root / sub / name / "Content" / "Data"]
    out = []
    for c in cands:
        try:
            if c.is_dir() and (c / "Gustav.pak").is_file() and c not in out:
                out.append(c)
        except OSError:
            pass
    return out


# ---------------------------------------------------------------------------
# Reading the journal definitions
# ---------------------------------------------------------------------------

def _attrs(node):
    return {a.get("id"): (a.get("value") if a.get("value") is not None else a.get("handle"))
            for a in node.findall("attribute")}


def parse_journal(files):
    """files: {name: bytes} -> (quests, objectives, categories, handles)"""
    quests, objectives, categories, handles = {}, {}, {}, set()
    if "quest_prototypes.lsx" in files:
        for n in ET.fromstring(files["quest_prototypes.lsx"]).iter("node"):
            if n.get("id") != "Quest":
                continue
            a = _attrs(n)
            steps = {}
            for st in n.iter("node"):
                if st.get("id") == "QuestStep":
                    sa = _attrs(st)
                    steps[sa.get("ID")] = {"desc": sa.get("Description"), "dev": sa.get("DevComment") or "",
                                           "objective": sa.get("Objective") or ""}
            quests[a.get("QuestID")] = {"title": a.get("QuestTitle"), "category": a.get("CategoryID") or "",
                                        "parent": a.get("ParentQuestID") or "",
                                        "visible": a.get("QuestVisiblity") != "false", "steps": steps}
    if "objective_prototypes.lsx" in files:
        for n in ET.fromstring(files["objective_prototypes.lsx"]).iter("node"):
            if n.get("id") == "Objective":
                a = _attrs(n)
                objectives[a.get("ObjectiveID")] = a.get("Description")
    if "questcategory_prototypes.lsx" in files:
        for n in ET.fromstring(files["questcategory_prototypes.lsx"]).iter("node"):
            if n.get("id") == "QuestCategory":
                a = _attrs(n)
                categories[a.get("CategoryID")] = a.get("Description")
    for blob in files.values():
        handles.update(HANDLE.findall(blob.decode("utf-8", "replace")))
    return quests, objectives, categories, handles


def read_english(data_dir, handles, log):
    """Search every .loca table in the English localization for these handles."""
    texts = {}
    sources = list((data_dir / "Localization").glob("English*.pak")) + \
        list((data_dir / "Localization").glob("*/English*.pak"))
    for pak in sources:
        try:
            pkg = lspk.Package(pak)
        except Exception as e:
            log.append(f"{pak.name}: couldn't open ({e})")
            continue
        for name in pkg.names():
            if not name.lower().endswith(".loca"):
                continue
            try:
                table = loca.read_loca(pkg.read(name))
            except Exception as e:
                log.append(f"{pak.name}/{name}: couldn't read ({e})")
                continue
            hit = {k: v for k, v in table.items() if k in handles}
            if not hit:                                  # tolerate a different spelling of the keys
                lower = {k.lower().split(";")[0]: v for k, v in table.items()}
                hit = {h: lower[h] for h in handles if h in lower}
            sample = list(table)[:2]
            log.append(f"{pak.name}/{name}: {len(table)} lines, {len(hit)} journal matches, keys like {sample}")
            texts.update(hit)
    for loose in (data_dir / "Localization").glob("**/*.loca"):
        try:
            table = loca.read_loca(loose.read_bytes())
            texts.update({k: v for k, v in table.items() if k in handles})
        except Exception:
            pass
    return texts


def cache_path():
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "SaveRecap" / "bg3_journal.json"


def load(data_dir=None, log=None):
    """Quest definitions with English text resolved, or None if the game install isn't found."""
    log = log if log is not None else []
    dirs = [Path(data_dir)] if data_dir else game_data_dirs()
    if not dirs:
        log.append("Game install not found.")
        return None
    d = dirs[0]
    stamp = []
    for p in sorted(d.glob("Gustav*.pak")) + sorted((d / "Localization").glob("English*.pak")):
        try:
            st = p.stat()
            stamp.append(f"{p.name}:{st.st_size}:{int(st.st_mtime)}")
        except OSError:
            pass
    key = f"v{CACHE_VERSION}|{d}|{'|'.join(stamp)}"
    cp = cache_path()
    try:
        cached = json.loads(cp.read_text(encoding="utf-8"))
        if cached.get("key") == key:
            return cached
    except (OSError, ValueError):
        pass

    files = {}
    for pak in sorted(d.glob("Gustav*.pak")):
        if re.search(r"_\d+\.pak$|_(Textures|Video|NavCloud)", pak.name, re.I):
            continue
        try:
            pkg = lspk.Package(pak)
        except Exception as e:
            log.append(f"{pak.name}: couldn't open ({e})")
            continue
        for name in pkg.names():
            base = name.replace("\\", "/").split("/")[-1]
            if "/Story/Journal/" in name.replace("\\", "/") and base in JOURNAL_FILES:
                try:
                    files[base] = pkg.read(name)           # later packages (patches) override earlier ones
                except Exception as e:
                    log.append(f"{pak.name}/{name}: couldn't read ({e})")
    if not files:
        log.append("Journal definitions not found in the game files.")
        return None
    quests, objectives, categories, handles = parse_journal(files)
    texts = read_english(d, handles, log)
    t = lambda h: texts.get(h) if h and h in texts else None
    data = {
        "key": key, "data_dir": str(d), "text_found": bool(texts),
        "quests": {q: {"title": t(v["title"]), "category": v["category"], "parent": v["parent"],
                       "visible": v["visible"],
                       "steps": {sid: {"desc": t(s["desc"]), "dev": s["dev"], "objective": s["objective"]}
                                 for sid, s in v["steps"].items()}}
                   for q, v in quests.items()},
        "objectives": {o: t(h) for o, h in objectives.items()},
        "categories": {c: t(h) for c, h in categories.items()},
        "log": log,
    }
    try:
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return data
