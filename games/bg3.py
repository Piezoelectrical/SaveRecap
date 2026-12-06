"""
Baldur's Gate 3 module for save_recap.py

Saves: %LOCALAPPDATA%\\Larian Studios\\Baldur's Gate 3\\PlayerProfiles\\<profile>\\Savegames\\Story\\<save>\\<save>.lsv
Each .lsv is a Larian package (lspk.py). From it this reads two small files:
    SaveInfo.json  party (class, subclass, level, XP, race, origin), current map, difficulty, version
    meta.lsf       save time, play time (seconds), leader name, campaign id, modded flag, mods, players
Confirmed on real saves (game 4.1.1, 2023). Quest-journal state is in the much larger
story data and isn't read yet.
"""

import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from recap_core import render_text, guide_links  # noqa: E402
from platform_paths import local_appdata, documents_dirs, proton_prefixes  # noqa: E402
import lspk  # noqa: E402
import lsf  # noqa: E402
import xgp  # noqa: E402
import bg3data  # noqa: E402
from recap_core import score_quest, rank_quests  # noqa: E402

NAME = "Baldur's Gate 3"
KEY = "bg3"
WIKI = "https://bg3.wiki/wiki/"

# Map-code prefixes -> (act number, act label, region name, wiki page)
REGIONS = {
    "TUT": (0, "Prologue", "the Nautiloid", "Nautiloid"),
    "WLD": (1, "Act 1", "the Wilderness", "Wilderness"),
    "CRE": (1, "Act 1", "the Mountain Pass and the Githyanki Creche", "Mountain_Pass"),
    "SCL": (2, "Act 2", "the Shadow-Cursed Lands", "Shadow-Cursed_Lands"),
    "BGO": (3, "Act 3", "Rivington and Wyrm's Crossing", "Rivington"),
    "CTY": (3, "Act 3", "the Lower City of Baldur's Gate", "Lower_City"),
    "WQH": (3, "Act 3", "the Water Queen's House", "Lower_City"),
    "END": (3, "Act 3", "the High Hall and the final battle", "Upper_City"),
    "EPI": (4, "Epilogue", "the epilogue", "Epilogue"),
}
MASTER_ORDER = ["TUT", "WLD", "CRE", "SCL", "BGO", "CTY", "WQH", "END", "EPI"]

# Story so far, by region visited: (title, safe, full)
STORY = {
    "TUT": ("The Nautiloid",
            "A mind flayer ship abducted you and put a tadpole in your head. The ship fled through the Nine Hells and crashed, and you escaped the wreck.",
            "A mind flayer ship abducted you and put a tadpole in your head, along with Lae'zel, Shadowheart and others. The ship fled through the Nine Hells and crashed, and you escaped the wreck."),
    "WLD": ("The Wilderness",
            "Stranded with other survivors, you searched the Wilderness for a cure for the tadpole, which strangely hadn't turned you yet.",
            "Stranded with other survivors, you searched the Wilderness for a cure for the tadpole, which strangely hadn't turned you. The goblins raiding the area turned out to serve the Absolute, a cult whose leaders also carry tadpoles, and a mysterious guardian began visiting your dreams."),
    "CRE": ("The Mountain Pass",
            "You took the mountain road toward the githyanki, hoping their knowledge could get the tadpole out.",
            "You took the mountain road to Rosymorn Monastery and the Githyanki Creche, where Lae'zel hoped her people's zaith'isk could purify you."),
    "SCL": ("The Shadow-Cursed Lands",
            "You crossed into the Shadow-Cursed Lands, following the cult of the Absolute toward its stronghold.",
            "You crossed into the Shadow-Cursed Lands, sheltering with Jaheira and the Harpers at Last Light Inn, and took the fight to Ketheric Thorm and the cult at Moonrise Towers."),
    "BGO": ("Outside Baldur's Gate",
            "You reached the outskirts of Baldur's Gate, where the Absolute's plans were coming to a head.",
            "You reached Rivington and Wyrm's Crossing, outside Baldur's Gate, where the Absolute's Chosen, Lord Enver Gortash and Orin the Red, had their own plans for the city."),
    "CTY": ("Baldur's Gate",
            "You entered the Lower City of Baldur's Gate.",
            "You entered the Lower City of Baldur's Gate and closed in on Gortash and Orin."),
    "WQH": ("The Water Queen's House", "You visited the Water Queen's House.", "You visited the Water Queen's House."),
    "END": ("The final battle",
            "You reached the High Hall for the final battle.",
            "You reached the High Hall to face the Netherbrain."),
    "EPI": ("The epilogue", "You reached the epilogue.", "You reached the epilogue."),
}

DIFFICULTY = {"difficultyeasy": "Explorer", "difficultymedium": "Balanced", "difficultyhard": "Tactician",
              "difficultyhonour": "Honour Mode", "honour": "Honour Mode"}
SUBREGIONS = {"CAMP_SUB": "resting at camp"}
ORIGINS = {"Generic": None, "DarkUrge": "The Dark Urge"}

CLASS_TIPS = {
    "Barbarian": "Rage as a bonus action at the start of a fight.",
    "Bard": "Bardic Inspiration helps allies' rolls; you have plenty of spell options.",
    "Cleric": "Your main healer: keep spell slots for emergencies and concentrate on one buff.",
    "Druid": "Wild Shape gives you a second health bar.",
    "Fighter": "Action Surge gives a second action once per short rest.",
    "Monk": "Spend Ki points on flurries and stuns; you hit many times per turn.",
    "Paladin": "Divine Smite turns spell slots into big melee damage.",
    "Ranger": "Hunter's Mark, then shoot from high ground for advantage.",
    "Rogue": "Sneak Attack needs advantage or an ally next to the target.",
    "Sorcerer": "Sorcery points twin or quicken spells.",
    "Warlock": "Eldritch Blast is your bread and butter; slots come back on a short rest.",
    "Wizard": "Learn spells from scrolls you find; prepare spells at camp.",
}


# ---------------------------------------------------------------------------
# Finding and reading saves
# ---------------------------------------------------------------------------

def find_roots():
    bases = [local_appdata() / "Larian Studios" / "Baldur's Gate 3"]
    bases += [d / "Larian Studios" / "Baldur's Gate 3" for d in documents_dirs()]       # Mac / older setups
    bases += [pfx / "AppData/Local/Larian Studios/Baldur's Gate 3" for pfx in proton_prefixes([1086940])]
    bases += xgp.packaged_appdata(["baldursgate3"], "Larian Studios", "Baldur's Gate 3")
    roots = []
    for b in bases:
        prof = b / "PlayerProfiles"
        if not prof.is_dir():
            continue
        for p in prof.iterdir():
            story = p / "Savegames" / "Story"
            if story.is_dir() and any(story.glob("*/*.lsv")) and story not in roots:
                roots.append(story)
    return roots


def pretty(code):
    """'WoodHalfElf' -> 'Wood Half-Elf', 'TotemWarriorPath' -> 'Totem Warrior Path'."""
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(code or "")).strip()
    return s.replace("Half Elf", "Half-Elf").replace("Half Orc", "Half-Orc")


def read_save(path):
    pkg = lspk.Package(path)
    info = json.loads(pkg.read("SaveInfo.json").decode("utf-8-sig")) if "SaveInfo.json" in pkg.files else {}
    meta = {}
    if "meta.lsf" in pkg.files:
        root = lsf.read_lsf(pkg.read("meta.lsf"))
        node = lsf.find(root, "MetaData")
        while node and not node["attrs"] and node["children"]:
            node = next((c for c in node["children"] if c["name"] == "MetaData"), None) or node["children"][0]
        meta = dict(node["attrs"]) if node else {}
        mods = [m["attrs"] for m in _walk(root) if m["name"] == "ModuleShortDesc"]
        meta["_mods"] = [m.get("Name") for m in mods
                         if m.get("Name") not in ("GustavDev", "Gustav", "Shared", "SharedDev", "GustavX",
                                                   "Honour", "MainUI", "ModBrowser", "DiceSet_01", "DiceSet_02",
                                                   "DiceSet_03", "DiceSet_04", "DiceSet_06")]
        meta["_players"] = sum(1 for m in _walk(root) if m["name"] == "ClientData")
    when = datetime.fromtimestamp(meta["SaveTime"]) if meta.get("SaveTime") else \
        datetime.fromtimestamp(path.stat().st_mtime)
    return {"path": path, "info": info, "meta": meta, "time": when,
            "played": float(meta.get("TimeStamp") or 0),
            "level_code": info.get("Current Level") or meta.get("Level") or "",
            "levels_visited": [n.split("/")[-1][:-4] for n in pkg.names()
                               if n.startswith("LevelCache/") and n.endswith(".lsf")],
            # GameSessionID stays the same across a playthrough; GameID changes from save to save.
            "campaign": meta.get("GameSessionID") or meta.get("GameID") or path.parent.name.split("__")[0]}


def _walk(roots):
    stack = list(roots)
    while stack:
        n = stack.pop()
        yield n
        stack.extend(n["children"])


def load_saves(root):
    out = []
    for p in Path(root).glob("*/*.lsv"):
        try:
            out.append(read_save(p))
        except Exception:                       # one damaged save shouldn't hide the rest
            continue
    out.sort(key=lambda s: s["time"])
    return out


def campaigns(saves):
    groups = {}
    for s in saves:
        groups.setdefault(s["campaign"], []).append(s)
    return [sorted(v, key=lambda s: s["time"]) for v in groups.values()]


# ---------------------------------------------------------------------------
# Interpreting
# ---------------------------------------------------------------------------

def region(code):
    return REGIONS.get(str(code)[:3].upper())


def party(save):
    chars = ((save["info"].get("Active Party") or {}).get("Characters")) or []
    leader = save["meta"].get("LeaderName")
    coop = (save["meta"].get("_players") or 1) > 1
    out, named_leader = [], False
    for c in chars:
        origin = c.get("Origin") or "Generic"
        if origin == "Generic":
            name = leader if leader and not named_leader else \
                ("Co-op partner's character" if coop else "Custom character")
            named_leader = named_leader or bool(leader)
        else:
            name = ORIGINS.get(origin, pretty(origin)) or pretty(origin)
        classes = c.get("Classes") or []
        cls = " / ".join(pretty(k.get("Main")) + (f" ({pretty(k.get('Sub'))})" if k.get("Sub") else "")
                         for k in classes) or "?"
        main = pretty((classes[0] or {}).get("Main")) if classes else ""
        out.append({"name": name, "level": c.get("Level"), "race": pretty(c.get("Race")),
                    "classes": cls, "main": main, "xp": c.get("Experience Points (Total)"),
                    "where": SUBREGIONS.get(c.get("Subregion"), "")})
    return out


def difficulty(info, meta):
    d = info.get("Difficulty")
    names = d if isinstance(d, list) else [d]
    for n in names:
        key = str(n or "").lower()
        if key in DIFFICULTY:
            return DIFFICULTY[key]
        if "honour" in key:
            return "Honour Mode"
    return None


def fmt_hours(sec):
    return f"{int(sec // 3600)}h {int((sec % 3600) // 60):02d}m" if sec else None


def ago(when):
    d = (datetime.now() - when).days
    return "today" if d < 1 else f"{d} days ago" if d < 60 else f"about {d // 30} months ago"


def describe(camp):
    s = camp[-1]
    p = party(s)
    reg = region(s["level_code"])
    lead = s["meta"].get("LeaderName") or (p[0]["name"] if p else "?")
    lvl = max((m["level"] or 0) for m in p) if p else None
    a = f"{lead}: {reg[1] + ', ' + reg[2] if reg else s['level_code']}" + (f", level {lvl}" if lvl else "")
    started = min(x["time"] - timedelta(seconds=x["played"]) for x in camp)
    b = (f"{fmt_hours(s['played']) or '?'} played, started on or before {started:%d %b %Y}, "
         f"last played {s['time']:%d %b %Y} ({ago(s['time'])}), {len(camp)} save{'s' if len(camp) != 1 else ''}")
    return a, b


def _previous_session_save(camp, gap_hours=3):
    """The last save from before the most recent play session (or the save before the newest)."""
    for i in range(len(camp) - 1, 0, -1):
        if camp[i]["time"] - camp[i - 1]["time"] >= timedelta(hours=gap_hours):
            return camp[i - 1]
    return camp[-2] if len(camp) > 1 else None


def last_session(camp, gap_hours=3):
    groups = []
    for s in camp:
        if groups and s["time"] - groups[-1][-1]["time"] < timedelta(hours=gap_hours):
            groups[-1].append(s)
        else:
            groups.append([s])
    if not groups or len(groups[-1]) < 2 and len(groups) < 2:
        return None
    g = groups[-1]
    first, last = (g[0], g[-1]) if len(g) > 1 else (groups[-2][-1], g[-1])
    lines = []
    p0 = {m["name"]: m for m in party(first)}
    for m in party(last):
        old = p0.get(m["name"])
        if old and m["level"] and old["level"] and m["level"] > old["level"]:
            lines.append(f"{m['name']} reached level {m['level']} (was {old['level']})")
        elif not old and m["name"] not in ("Custom character", "Co-op partner's character"):
            lines.append(f"{m['name']} joined the active party")
    r0, r1 = region(first["level_code"]), region(last["level_code"])
    if r1 and r0 != r1:
        lines.append(f"Travelled from {r0[2] if r0 else first['level_code']} to {r1[2]}")
    hours = (last["played"] - first["played"]) / 3600
    if not lines:
        return None
    return {"title": f"Your last session ({last['time']:%d %b %Y}"
                     + (f", about {hours:.1f}h" if hours > 0.05 else "") + ")", "lines": lines}



# ---------------------------------------------------------------------------
# Quest journal (Globals.lsf -> Journal)
# ---------------------------------------------------------------------------

# Journal sections -> (act the quests belong to, or None for story-wide)
CATEGORY_ACT = {"Tutorial": 0, "Crashside": 1, "Grove": 1, "Underdark": 1, "Creche": 1,
                "Shadowcurse": 2, "BaldursGate": 3}
CATEGORY_LABEL = {"MainQuest": "Main story", "Companions": "Companions", "PersonalStory": "Your story",
                  "Tutorial": "The Nautiloid", "Crashside": "Act 1: Wilderness", "Grove": "Act 1: Emerald Grove",
                  "Underdark": "Act 1: Underdark", "Creche": "Act 1: Mountain Pass",
                  "Shadowcurse": "Act 2: Shadow-Cursed Lands", "BaldursGate": "Act 3: Baldur's Gate"}
STORY_WIDE = ("MainQuest", "Companions", "PersonalStory")
ID_PREFIX = re.compile(r"^(?:HIDDEN_[A-Z]+_|ORI_COM_|ORI_Avatar_|[A-Z]{3}_)")


def read_journal(path):
    """{quest id: {"unlocked", "done", "objective", "steps": [...]}} or None."""
    pkg = lspk.Package(path)
    if "Globals.lsf" not in pkg.files:
        return None
    root = lsf.read_lsf(pkg.read("Globals.lsf"))
    j = lsf.find(root, "Journal")
    if not j:
        return None
    out = {}
    quests = lsf.find(j["children"], "Quests")
    for qp in (quests["children"][0]["children"] if quests and quests["children"] else []):
        qid = qp["attrs"].get("MapKey")
        node = next((q for mv in qp["children"] for q in mv["children"] if q["name"] == "Quest"), None)
        if not qid or not node:
            continue
        a = node["attrs"]
        out[qid] = {"unlocked": bool(a.get("QuestUnlocked")), "done": bool(a.get("QuestDisabled")),
                    "objective": a.get("ObjectiveID") or "",
                    "steps": [c["attrs"].get("QuestUnlockedSteps") for c in node["children"]
                              if c["name"] == "QuestUnlockedSteps"]}
    return out


def camel(s):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|_", " ", str(s or "")).strip()


NAME_FIXES = {"Shadow Heart": "Shadowheart", "Laezel": "Lae'zel", "MT": "Moonrise Towers",
              "Gith Creche": "Githyanki Creche"}


def fix_names(text):
    for a, b in NAME_FIXES.items():
        text = re.sub(rf"\b{re.escape(a)}\b", b, text)
    return text


# Fallback when the game's definitions aren't available: the ID's prefix names the area.
PREFIX_CATEGORY = {"TUT": "Tutorial", "DEN": "Grove", "FOR": "Crashside", "PLA": "Crashside", "CHA": "Crashside",
                   "HAG": "Crashside", "GOB": "Crashside", "CRA": "Crashside", "WLD": "Crashside",
                   "UND": "Underdark", "CRE": "Creche", "SCL": "Shadowcurse", "SHA": "Shadowcurse",
                   "BGO": "BaldursGate", "CTY": "BaldursGate", "LOW": "BaldursGate", "WQH": "BaldursGate",
                   "IRN": "BaldursGate", "END": "BaldursGate"}
PERSONAL_GLO = ("GLO_ArtefactDiscovery", "GLO_UnleashPowers", "GLO_PrinceOrpheus")


def guess_category(qid):
    if qid.startswith("HIDDEN_"):
        return "Hidden"
    if qid.startswith("ORI_COM_"):
        return "Companions"
    if qid.startswith("ORI_"):
        return "PersonalStory"
    if qid.startswith(PERSONAL_GLO):
        return "PersonalStory"
    if qid.startswith("GLO_"):
        return "MainQuest"
    return PREFIX_CATEGORY.get(qid[:3], "")


class Journal:
    """Readable names for quest IDs: the game's own text if available, else cleaned-up IDs."""

    def __init__(self, defs):
        self.defs = defs or {}
        self.q = self.defs.get("quests", {})

    def category(self, qid):
        cat = self.q.get(qid, {}).get("category", "")
        return cat or guess_category(qid)

    def visible(self, qid):
        cat = self.category(qid)
        return "Hidden" not in cat and not qid.startswith("HIDDEN_") and self.q.get(qid, {}).get("visible", True)

    def title(self, qid):
        t = self.q.get(qid, {}).get("title")
        if t:
            return t
        main, _, sub = qid.partition("_SUB_")
        name = fix_names(camel(ID_PREFIX.sub("", main)))
        return f"{name}: {fix_names(camel(sub))}" if sub else name

    def full_title(self, qid):
        parent = self.q.get(qid, {}).get("parent") or (qid.split("_SUB_")[0] if "_SUB_" in qid else "")
        if parent and parent != qid:
            pt, t = self.title(parent), self.title(qid)
            return t if t.startswith(pt) else f"{pt}: {t}"
        return self.title(qid)

    def step(self, qid, sid):
        st = self.q.get(qid, {}).get("steps", {}).get(sid, {})
        return st.get("desc") or st.get("dev") or fix_names(camel(sid))

    def objective(self, qid, oid):
        text = self.defs.get("objectives", {}).get(oid)
        if text:
            return text
        if oid.endswith("_COMPLETION"):
            return "Completed"
        rest = oid[len(qid) + 1:] if oid.lower().startswith(qid.lower() + "_") else oid
        rest = rest.split("_SUB_")[-1] if "_SUB_" in rest else rest
        return fix_names(camel(ID_PREFIX.sub("", rest) if rest == oid else rest))

    def act(self, qid):
        return CATEGORY_ACT.get(self.category(qid))

    def wiki(self, qid):
        t = self.q.get(qid, {}).get("title")
        if t:
            return {"label": "Wiki", "url": WIKI + re.sub(r"\s+", "_", t.strip())}
        return None


def journal_view(jr, jn, cur_act):
    """Split the journal into what the recap shows."""
    main, companions, side, done = [], [], [], []
    for qid, q in jr.items():
        if not q["unlocked"] or not jn.visible(qid):
            continue
        if q["done"]:
            if "_SUB_" not in qid:
                done.append(jn.title(qid))
            continue
        cat = jn.category(qid)
        last = q["steps"][-1] if q["steps"] else ""
        row = {"id": qid, "title": jn.full_title(qid), "objective": jn.objective(qid, q["objective"]),
               "last": jn.step(qid, last) if last else "", "steps": len(q["steps"]), "category": cat}
        if cat == "MainQuest":
            main.append(row)
        elif cat in ("Companions", "PersonalStory"):
            companions.append(row)
        else:
            side.append(row)
    return main, companions, side, sorted(set(done))


def side_quest_rows(rows, jn, cur_act):
    out = []
    for r in rows:
        act = jn.act(r["id"])
        q = {"name": r["title"], "detail": f"Next: {r['objective']}" if r["objective"] else "",
             "progress": None, "why": [f"{r['steps']} step{'s' if r['steps'] != 1 else ''} in"] if r["steps"] else []}
        cur = {}
        if r["category"] == "Companions":
            cur = {"value": 1, "reward": "moves a companion's story forward"}
        elif r["category"] == "PersonalStory":
            cur = {"value": 1, "reward": "moves your own story forward"}
        if act is not None and cur_act is not None:
            if act == cur_act:
                q["nearby"] = True
                if act in (1, 2):
                    q["urgent"] = f"Act {act} areas close when you move on to Act {act + 1}"
            elif act < cur_act:
                q["later"] = "its area may already be closed"
        link = jn.wiki(r["id"])
        q["links"] = ([link] if link else []) + guide_links(NAME, r["title"].split(":")[0], "quest")[-2:]
        out.append(score_quest(q, cur))
    return rank_quests(out)


def journal_changes(before, after, jn):
    lines = []
    for qid, q in after.items():
        if not q["unlocked"] or not jn.visible(qid):
            continue
        b = before.get(qid)
        if q["done"] and (not b or not b["done"]):
            lines.append(f"Completed: {jn.full_title(qid)}")
        elif not b or not b["unlocked"]:
            lines.append(f"New quest: {jn.full_title(qid)}")
        else:
            new = [x for x in q["steps"] if x not in b["steps"]]
            if new:
                lines.append(f"{jn.full_title(qid)}: {jn.step(qid, new[-1])}")
    order = lambda l: (0 if l.startswith("Completed") else 1 if l.startswith("New") else 2)
    return sorted(lines, key=order)


# ---------------------------------------------------------------------------
# Recap
# ---------------------------------------------------------------------------

def list_profiles(root=None):
    roots = [Path(root)] if root else find_roots()
    out = []
    for r in roots:
        for camp in campaigns(load_saves(r)):
            a, b = describe(camp)
            out.append({"id": camp[-1]["campaign"], "label": a, "sublabel": b, "last_played": camp[-1]["time"]})
    out.sort(key=lambda x: x["last_played"])
    if out:
        out[-1]["recent"] = True
    return out


def build_recap(profile_id=None, spoilers=False, side=True, root=None, at=None):
    roots = [Path(root)] if root else find_roots()
    camps = [c for r in roots for c in campaigns(load_saves(r))]
    if not camps:
        raise ValueError("No Baldur's Gate 3 saves found.")
    camp = next((c for c in camps if c[-1]["campaign"] == profile_id), None) or \
        max(camps, key=lambda c: c[-1]["time"])
    s = camp[-1]
    info, meta = s["info"], s["meta"]
    k = 2 if spoilers else 1
    reg = region(s["level_code"])
    members = party(s)

    # Where
    headline = f"{reg[1]}: {reg[2][0].upper() + reg[2][1:]}" if reg else (s["level_code"] or "Unknown area")
    lines = []
    camp_now = [m for m in members if m["where"]]
    if camp_now and len(camp_now) == len(members):
        lines.append("Your party is resting at camp.")
    diff = difficulty(info, meta)
    extra = [x for x in [f"{diff} difficulty" if diff else None,
                         f"co-op ({meta['_players']} players)" if meta.get("_players", 1) > 1 else None,
                         f"game version {info.get('Game Version')}" if info.get("Game Version") else None] if x]
    if extra:
        lines.append(", ".join(extra).capitalize())
    lines.append(f"Save: {info.get('Save Name') or s['path'].stem}")
    act_n = reg[0] if reg else None
    progress = (act_n, 3, "acts reached") if act_n is not None and act_n <= 3 else None

    # Party
    party_rows = []
    for m in members:
        note = f"{m['race']} {m['classes']}"
        if m["main"] in CLASS_TIPS:
            note += f". {CLASS_TIPS[m['main']]}"
        party_rows.append({"name": m["name"], "level": m["level"], "note": note})

    # Story so far: every region reached, from the area list and the current map
    seen = {v[:3].upper() for v in s["levels_visited"]} | ({s["level_code"][:3].upper()} if s["level_code"] else set())
    for other in camp:
        seen |= {v[:3].upper() for v in other["levels_visited"]}
    cur = s["level_code"][:3].upper()
    items, now = [], None
    if act_n is not None and act_n >= 1:
        seen.add("TUT")                                  # everyone starts on the Nautiloid
    for code in MASTER_ORDER:
        if code in seen and code in STORY and code != cur:
            if REGIONS[code][0] <= (act_n if act_n is not None else 9):
                items.append({"group": REGIONS[code][1], "title": STORY[code][0], "text": STORY[code][k]})
    if cur in STORY:
        now = f"{STORY[cur][0]}. You're here now, so no summary."

    # Mods
    notes = []
    mods = meta.get("_mods") or []
    if meta.get("Modded") or mods:
        notes.append("Modded save" + (f": {', '.join(mods[:6])}" + (f" and {len(mods) - 6} more" if len(mods) > 6 else "")
                                      if mods else "") + ". Mods that change the story can throw the recap off.")

    guides = []
    if reg:
        guides.append({"label": f"{reg[2][0].upper() + reg[2][1:]}: Wiki", "url": WIKI + reg[3]})
        guides.append({"label": f"{reg[1]}: Walkthrough", "url": WIKI + "Walkthrough"})
    for m in members[:1]:
        if m["main"]:
            guides.append({"label": f"{m['main']} class: Wiki", "url": WIKI + m["main"]})

    # Quest journal from the save, named with the game's own text when the install is found
    journal_note = None
    try:
        jr = read_journal(s["path"])
    except Exception as e:
        jr, journal_note = None, f"Couldn't read the quest journal from this save ({e})."
    defs = None
    if jr:
        try:
            defs = bg3data.load()
        except Exception:
            defs = None
    jn = Journal(defs)
    main_q, comp_q, side_q, done_q = journal_view(jr, jn, act_n) if jr else ([], [], [], [])
    for m in [m for m in main_q if not jn.q.get(m["id"], {}).get("parent") and "_SUB_" not in m["id"]][:3]:
        lines.insert(0, f"Main quest: {m['title']}: {m['objective']}")
    comp_lines = [f"{c['title']}: {c['last']}" for c in comp_q if c["last"]][:8]

    # Quest changes since the previous session
    ls = last_session(camp)
    if jr and len(camp) > 1:
        prev = _previous_session_save(camp)
        try:
            before = read_journal(prev["path"]) if prev else None
        except Exception:
            before = None
        if before is not None:
            changes = journal_changes(before, jr, jn)[:8]
            if changes:
                ls = ls or {"title": f"Your last session ({s['time']:%d %b %Y})", "lines": []}
                ls["lines"] = ls["lines"] + changes

    if jr:
        if defs and defs.get("text_found"):
            notes.append("Quest names and journal text come from your Baldur's Gate 3 install.")
        elif defs:
            notes.append("Your game install was found, but not its English text, so quests use cleaned-up "
                         "internal names and the developers' step notes.")
        else:
            notes.append("Game install not found, so quests use cleaned-up internal names.")
    elif journal_note:
        notes.append(journal_note)

    sq = None
    if side:
        if jr:
            sq = {"open": side_quest_rows(side_q + comp_q, jn, act_n), "done": done_q,
                  "note": "Value-for-time is a rough guide: it favours quests in the area you're in, "
                          "and ones you could lose by moving on to the next act."}
        else:
            sq = {"open": [], "done": [], "note": journal_note or "No quest journal found in this save."}

    a, _ = describe(camp)
    return {
        "game": NAME, "key": KEY, "spoilers": spoilers,
        "profile": a,
        "header": {"last_played": f"{s['time']:%Y-%m-%d %H:%M}", "time_away": ago(s["time"]),
                   "playtime": fmt_hours(s["played"])},
        "screenshot": None,
        "where": {"headline": headline, "lines": lines, "progress": progress},
        "who": {"lines": [], "party": party_rows},
        "last_session": ls,
        "story": {"items": items, "now": now, "notes": []},
        "choices": {"title": "Where your companions' (and your own) stories stand", "items": comp_lines},
        "side_quests": sq,
        "guides": guides,
        "notes": notes,
    }


def run(args):
    root = args.root
    if args.characters or args.list:
        for i, p in enumerate(list_profiles(root), 1):
            print(f"{i}. {p['label']}\n   {p['sublabel']}\n   ID: {p['id']}\n")
        return
    pid = None
    if args.character:
        profs = list_profiles(root)
        c = args.character
        pid = profs[int(c) - 1]["id"] if c.isdigit() and 1 <= int(c) <= len(profs) else c
    if args.dump:
        roots = [Path(root)] if root else find_roots()
        for r in roots:
            for s in load_saves(r):
                print(s["path"], json.dumps({"info": s["info"], "meta": {k: v for k, v in s["meta"].items()}},
                                            default=str)[:600])
        return
    rec = build_recap(pid, args.spoilers, not args.no_side, root)
    if args.json:
        print(json.dumps(rec, indent=2, default=str))
        return
    print(render_text(rec))
