"""
davedata.py -- mission names and chapter titles for Dave the Diver, read from the player's own install.

The save only holds mission IDs. The game keeps the tables that explain them in its
Addressables bundles:
    StreamingAssets/aa/catalog.json                 which bundle holds which asset
    Assets/AssetBundleResources/GameDataSheet/DR_GameData_Mission.json   missions, tasks, conditions
    Assets/AssetBundleResources/GameDataSheet/DR_GameData_System.json    rewards
    Assets/Excel/Auto/Texts/MissionText.asset, UIText.asset              English text

The first time, we find those bundles through the catalog, read what's needed and cache a
small summary in %APPDATA%\\SaveRecap\\dave_data.json (rebuilt when the game updates).
Nothing from the game is shipped with Save Recap.
"""

import base64
import json
import re
import struct
from pathlib import Path

from platform_paths import roaming_appdata, mac_app_support, steam_libraries, user_home
import unityfs

CACHE_VERSION = 1
MISSION_SHEET = "Assets/AssetBundleResources/GameDataSheet/DR_GameData_Mission.json"
SYSTEM_SHEET = "Assets/AssetBundleResources/GameDataSheet/DR_GameData_System.json"
TEXTS = {"MissionText": "Assets/Excel/Auto/Texts/MissionText.asset",
         "UIText": "Assets/Excel/Auto/Texts/UIText.asset"}
TAG = re.compile(r"<[^>]+>")


def cache_path():
    return roaming_appdata() / "SaveRecap" / "dave_data.json"


# ---------------------------------------------------------------------------
# Finding the install
# ---------------------------------------------------------------------------

def find_install():
    """The game's StreamingAssets/aa folder (Steam on Windows/Mac/Linux, Game Pass, common folders)."""
    cands = []
    for lib in steam_libraries():
        common = lib / "steamapps" / "common"
        try:
            for d in common.iterdir():
                if "dave" in d.name.lower():
                    cands.append(d)
        except OSError:
            continue
    for base in [Path("C:/XboxGames"), Path("D:/XboxGames"), Path("C:/Program Files/WindowsApps"),
                 user_home() / "Applications", Path("/Applications"), mac_app_support() / "Steam/steamapps/common"]:
        try:
            for d in base.iterdir():
                if "dave" in d.name.lower():
                    cands.append(d)
        except OSError:
            continue
    for c in cands:
        try:
            for cat in list(c.glob("*_Data/StreamingAssets/aa/catalog.json")) + \
                    list(c.glob("Content/*_Data/StreamingAssets/aa/catalog.json")) + \
                    list(c.glob("*.app/Contents/Resources/Data/StreamingAssets/aa/catalog.json")) + \
                    list(c.glob("Contents/Resources/Data/StreamingAssets/aa/catalog.json")):
                return cat.parent
        except OSError:
            continue
    return None


# ---------------------------------------------------------------------------
# Addressables catalog: asset address -> bundle file
# ---------------------------------------------------------------------------

def bundles_for(aa, wanted):
    """{asset path: [bundle files]} for the asset paths in `wanted`."""
    c = json.loads((aa / "catalog.json").read_text(encoding="utf-8"))
    ids = c["m_InternalIds"]
    kd = base64.b64decode(c["m_KeyDataString"])
    bd = base64.b64decode(c["m_BucketDataString"])
    ed = base64.b64decode(c["m_EntryDataString"])
    nb = struct.unpack_from("<i", bd, 0)[0]
    o, buckets = 4, []
    for _ in range(nb):
        _, cnt = struct.unpack_from("<ii", bd, o)
        o += 8
        buckets.append(struct.unpack_from(f"<{cnt}i", bd, o))
        o += 4 * cnt
    ne = struct.unpack_from("<i", ed, 0)[0]
    entries = [struct.unpack_from("<7i", ed, 4 + 28 * i) for i in range(ne)]
    out = {}
    for e in entries:
        iid = ids[e[0]]
        if iid in wanted and iid not in out and e[2] >= 0:
            files = []
            for x in buckets[e[2]]:
                b = ids[entries[x][0]].replace("\\", "/")
                if b.endswith(".bundle"):
                    files.append(aa / "/".join(b.split("/")[-2:]))   # <platform>/<hash>.bundle
            out[iid] = files
    return out


def _sheets(text):
    """A sheet asset is 'Name@/[json]@/Name@/[json]...'."""
    p = text.split("@/")
    return {p[i].strip(): json.loads(p[i + 1]) for i in range(0, len(p) - 1, 2)}


def _clean(s):
    return TAG.sub("", s or "").replace("\\n", " ").replace("\n", " ").strip()


# ---------------------------------------------------------------------------
# Building the summary
# ---------------------------------------------------------------------------

def build(aa):
    wanted = [MISSION_SHEET, SYSTEM_SHEET] + list(TEXTS.values())
    where = bundles_for(aa, set(wanted))
    if MISSION_SHEET not in where or TEXTS["MissionText"] not in where:
        raise FileNotFoundError("couldn't find the mission tables in this install")
    sheets, texts, opened = {}, {}, {}

    def objects(path):
        if path not in opened:
            opened[path] = [o for f in unityfs.Bundle(path).files() for o in f.objects()]
        return opened[path]

    for asset in (MISSION_SHEET, SYSTEM_SHEET):
        name = asset.rsplit("/", 1)[-1][:-5]
        for b in where.get(asset, [])[:1]:
            for o in objects(b):
                if o.class_id == 49:
                    d = o.read()
                    if d.get("m_Name") == name:
                        sheets.update(_sheets(d["m_Script"]))
    for key, asset in TEXTS.items():
        for b in where.get(asset, [])[:1]:
            for o in objects(b):
                if o.class_id != 114:
                    continue
                try:
                    d = o.read()
                except Exception:
                    continue
                if d.get("m_Name") == key:
                    texts[key] = {r.get("name"): r.get("english", "") for r in d.get("dataArray", [])
                                  if isinstance(r, dict)}
    mt, ui = texts.get("MissionText", {}), texts.get("UIText", {})
    conds = {c["TID"]: c for c in sheets.get("MissionClearCondition", [])}
    tasks = {t["TID"]: t for t in sheets.get("MissionTask", [])}
    rewards = {}
    for r in sheets.get("CommonReward", []):
        rewards.setdefault(r["TID"], []).append(r)
    missions = {}
    for m in sheets.get("Missions", []):
        name = _clean(mt.get(m.get("NameTextID"), ""))
        steps = []
        for tid in m.get("TaskList", []):
            t = tasks.get(tid, {})
            steps.append({"id": tid, "conds": [
                {"text": _clean(mt.get(conds[c]["ConditionTextID"], "")) if c in conds else "",
                 "target": conds[c]["ConditionValue"] if c in conds else 1}
                for c in t.get("ClearConditionGroupList", [])]})
        rw = []
        for g in m.get("RewardGroupList", []):
            for r in rewards.get(g, []):
                if r["RewardType"] in ("Gold", "Bei", "ResearchPoint", "TrustPoint", "SNSLikeCount"):
                    rw.append([r["RewardType"], r["RewardCount"]])
                elif r["RewardType"] in ("Charm", "EquipmentItem", "CookRecipe", "Staff", "Interior"):
                    rw.append([r["RewardType"], 1])
        missions[str(m["TID"])] = {"name": name, "type": m.get("Type"), "start": m.get("StartMethod"),
                                   "fail": m.get("MissionFailType"), "dlc": m.get("DLCType", 0),
                                   "steps": steps, "rewards": rw}
    chapters = {k[len("Chapter_"):]: v for k, v in ui.items() if k and k.startswith("Chapter_") and v}
    return {"v": CACHE_VERSION, "missions": missions, "chapters": chapters}


def load():
    """The cached summary, rebuilt when the install changes. None when the game isn't found."""
    aa = find_install()
    if not aa:
        return None
    try:
        stamp = (aa / "catalog.hash").read_text().strip() if (aa / "catalog.hash").is_file() \
            else str(int((aa / "catalog.json").stat().st_mtime))
    except OSError:
        return None
    cp = cache_path()
    try:
        c = json.loads(cp.read_text(encoding="utf-8"))
        if c.get("v") == CACHE_VERSION and c.get("stamp") == stamp:
            return c
    except (OSError, ValueError):
        pass
    try:
        data = build(aa)
    except Exception:
        return None
    data["stamp"] = stamp
    try:
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return data
