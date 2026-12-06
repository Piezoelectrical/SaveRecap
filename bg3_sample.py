"""
bg3_sample.py -- make a small sample of your Baldur's Gate 3 saves (and game text) to send to Claude.

Copies into BG3_sample.zip, next to this script:
  * from a few saves: SaveInfo.json, meta.lsf and a list of what each save contains
  * from your two newest saves: Globals.lsf (where the quest journal is kept)
  * from your BG3 install, if found: the quest journal definitions and only the English
    text they use (so quests can be shown by their real names)
Your saves and game files are only read, never changed. Usually a few MB.
"""

import json
import os
import re
import string
import sys
import time
import traceback
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lspk  # noqa: E402

SMALL_FILES = ("SaveInfo.json", "meta.lsf", "meta.lsx")
MAX_SAVES = 5
HANDLE = re.compile(rb"h[0-9a-f]{8}g[0-9a-f]{4}g[0-9a-f]{4}g[0-9a-f]{4}g[0-9a-f]{12}")


# ---------------------------------------------------------------------------
# Saves
# ---------------------------------------------------------------------------

def story_folders():
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    bases = [local / "Larian Studios" / "Baldur's Gate 3",
             home / "Documents" / "Larian Studios" / "Baldur's Gate 3",
             Path.home() / ".local/share/Steam/steamapps/compatdata/1086940/pfx/drive_c/users/steamuser"
                           "/AppData/Local/Larian Studios/Baldur's Gate 3"]
    out = []
    for b in bases:
        profiles = b / "PlayerProfiles"
        if profiles.is_dir():
            for prof in profiles.iterdir():
                story = prof / "Savegames" / "Story"
                if story.is_dir():
                    out.append(story)
    return out


def pick(saves):
    saves = sorted(saves, key=lambda p: p.stat().st_mtime)
    if len(saves) <= MAX_SAVES:
        return saves
    step = (len(saves) - 1) / (MAX_SAVES - 1)
    return [saves[round(k * step)] for k in range(MAX_SAVES)]


# ---------------------------------------------------------------------------
# Game install
# ---------------------------------------------------------------------------

def _reg(hive, path, value):
    try:
        import winreg
        with winreg.OpenKey(hive, path) as k:
            return winreg.QueryValueEx(k, value)[0]
    except Exception:
        return None


def game_data_dirs():
    """Every Baldur's Gate 3 'Data' folder we can find (Steam libraries, GOG, Xbox app, common places)."""
    cands = []
    try:
        import winreg
        steam = [_reg(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                 _reg(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")]
        gog = _reg(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\GOG.com\Games\1456460669", "path")
    except ImportError:
        steam, gog = [], None
    steam += [str(Path.home() / ".local/share/Steam"), str(Path.home() / ".steam/steam")]
    libs = []
    for s in filter(None, steam):
        libs.append(Path(s))
        vdf = Path(s) / "steamapps" / "libraryfolders.vdf"
        try:
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="replace")):
                libs.append(Path(m.group(1).replace("\\\\", "\\")))
        except OSError:
            pass
    for lib in libs:
        cands.append(lib / "steamapps" / "common" / "Baldurs Gate 3" / "Data")
    if gog:
        cands.append(Path(gog) / "Data")
    if sys.platform == "win32":
        for d in string.ascii_uppercase:
            root = Path(f"{d}:\\")
            if not root.exists():
                continue
            for sub in ("Program Files (x86)\\Steam\\steamapps\\common", "Program Files\\Steam\\steamapps\\common",
                        "SteamLibrary\\steamapps\\common", "Steam\\steamapps\\common", "Games\\Steam\\steamapps\\common",
                        "GOG Games", "Games", "XboxGames"):
                for name in ("Baldurs Gate 3", "Baldur's Gate 3"):
                    cands.append(root / sub / name / "Data")
                    cands.append(root / sub / name / "Content" / "Data")
    out = []
    for c in cands:
        try:
            if c.is_dir() and any(c.glob("*.pak")) and c not in out:
                out.append(c)
        except OSError:
            pass
    return out


def export_game_text(z, report):
    dirs = game_data_dirs()
    if not dirs:
        report.append("Game install: not found (quest names will come from their internal IDs).")
        return
    data = dirs[0]
    report.append(f"Game install: {data}")
    paks = [p for p in sorted(data.glob("*.pak"))
            if re.match(r"^(Gustav|Shared)", p.name, re.I) and not re.search(r"_\d+\.pak$", p.name)]
    handles = set()
    found = []
    for pak in paks:
        t0 = time.time()
        print(f"  reading the file list of {pak.name} (can take a minute)...", flush=True)
        try:
            pkg = lspk.Package(pak)
        except Exception as e:
            report.append(f"    {pak.name}: couldn't open ({e})")
            continue
        names = [n for n in pkg.names() if "/Story/Journal/" in n.replace("\\", "/")]
        report.append(f"    {pak.name}: {len(pkg.files)} files, {len(names)} journal files ({time.time() - t0:.0f}s)")
        for n in names:
            try:
                blob = pkg.read(n)
            except Exception as e:
                report.append(f"      couldn't read {n}: {e}")
                continue
            if len(blob) > 40_000_000:
                report.append(f"      skipped {n} ({len(blob) / 1e6:.0f} MB)")
                continue
            z.writestr(f"game/{pak.stem}/{n}", blob)
            handles.update(h.decode() for h in HANDLE.findall(blob))
            found.append(n)
    report.append(f"    journal files copied: {len(found)}; text handles referenced: {len(handles)}")
    loc = data / "Localization" / "English.pak"
    if handles and loc.is_file():
        try:
            import loca
            pkg = lspk.Package(loc)
            ln = next((n for n in pkg.names() if n.lower().endswith("english.loca")), None)
            if ln:
                texts = loca.read_loca(pkg.read(ln), handles)
                z.writestr("game/english_journal_text.json", json.dumps(texts, ensure_ascii=False, indent=0))
                report.append(f"    English text for {len(texts)} of {len(handles)} handles copied")
            else:
                report.append("    english.loca not found inside English.pak")
        except Exception:
            report.append("    couldn't read the English text (details in game/loca_error.txt)")
            z.writestr("game/loca_error.txt", traceback.format_exc())
    elif handles:
        report.append(f"    {loc} not found")


# ---------------------------------------------------------------------------

def main():
    folders = [Path(sys.argv[1])] if len(sys.argv) > 1 else story_folders()
    if not folders:
        print("Couldn't find your Baldur's Gate 3 saves.")
        print("Run it with the folder: py bg3_sample.py \"C:\\path\\to\\Savegames\\Story\"")
        return 1
    saves = [p for f in folders for p in f.glob("*/*.lsv")]
    if not saves:
        print(f"No .lsv saves found in: {', '.join(map(str, folders))}")
        return 1
    chosen = pick(saves)
    newest = sorted(saves, key=lambda p: p.stat().st_mtime)[-2:]
    out = Path(__file__).resolve().parent / "BG3_sample.zip"
    report = [f"BG3 sample v2 made {datetime.now():%Y-%m-%d %H:%M}",
              f"Save folders: {', '.join(map(str, folders))}",
              f"{len(saves)} saves found, {len(chosen)} sampled; Globals from the {len(newest)} newest", ""]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, path in enumerate(sorted(set(chosen) | set(newest), key=lambda p: p.stat().st_mtime), 1):
            tag = f"{n:02d}_{path.parent.name}"[:80]
            stamp = datetime.fromtimestamp(path.stat().st_mtime)
            report.append(f"[{tag}] {path.name}  {path.stat().st_size / 1e6:.1f} MB  saved {stamp:%Y-%m-%d %H:%M}")
            try:
                with open(path, "rb") as f:
                    z.writestr(f"{tag}/header.bin", f.read(64))
                pkg = lspk.Package(path)
                listing = [f"package version {pkg.version}, flags {pkg.flags}, parts {pkg.parts}"]
                for name, e in pkg.files.items():
                    listing.append(f"{name}\t{e['size']}\tdisk {e['disk']}\tflags {e['flags']:#04x}")
                z.writestr(f"{tag}/contents.txt", "\n".join(listing))
                wanted = [x for x in pkg.names() if x in SMALL_FILES or x.lower().endswith(".json")]
                if path in newest:
                    wanted += [x for x in pkg.names() if x == "Globals.lsf"]
                for name in wanted:
                    if pkg.files[name]["size"] < 60_000_000:
                        z.writestr(f"{tag}/{name}", pkg.read(name))
                        report.append(f"    copied {name}")
            except Exception:
                z.writestr(f"{tag}/error.txt", traceback.format_exc())
                report.append("    couldn't read this save (details in error.txt)")
        report.append("")
        try:
            export_game_text(z, report)
        except Exception:
            z.writestr("game/error.txt", traceback.format_exc())
            report.append("Game install: error while reading (details in game/error.txt)")
        z.writestr("report.txt", "\n".join(report))
    print("\n".join(report))
    print(f"\nDone: {out}  ({out.stat().st_size / 1e6:.1f} MB)")
    print("Attach that file in the chat with Claude.")
    if sys.platform == "win32":
        os.startfile(out.parent)
    return 0


if __name__ == "__main__":
    code = main()
    if sys.platform == "win32":
        input("\nPress Enter to close...")
    sys.exit(code)
