"""
Clair Obscur: Expedition 33 module for save_recap.py

Saves are Unreal Engine GVAS files:
    %LOCALAPPDATA%\\Sandfall\\Saved\\SaveGames\\<steam id>\\EXPEDITION_<slot>.sav
    ...\\Backup\\EXPEDITION_<slot>_<yyyy_mm_dd_h_m_s>.sav   (automatic history)
    ...\\SavesContainer.sav                                 (slot list + summary)

Field layout confirmed against a real save (game build on UE 5.4.4, save object V6):
    QuestStatuses.Main_GoldenPath.ObjectivesStatus  -> the 17 main-story steps
    E_QuestStatus::NewEnumerator0/1/2               -> not started / in progress / done
    CharactersCollection.<name>                     -> levels etc. (Gustave is "Frey")
    SaveDateTime (local time), TimePlayed (seconds), CurrentParty, LastUsedSavePoint
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gvas import read_gvas, flatten, GvasError  # noqa: E402
from recap_core import guide_links, score_quest, rank_quests, render_text  # noqa: E402
from platform_paths import local_appdata, proton_prefixes  # noqa: E402
import xgp  # noqa: E402

NAME = "Clair Obscur: Expedition 33"
KEY = "e33"

SLOT_RE = re.compile(r"^EXPEDITION_(\d+)\.sav$", re.I)
BACKUP_RE = re.compile(r"^EXPEDITION_(\d+)_\d{4}_\d+_\d+_\d+_\d+_\d+\.sav$", re.I)

# ===========================================================================
# Game knowledge
# ===========================================================================

CHAR_NAMES = {"Frey": "Gustave"}     # internal name -> display name

PLAY_TIPS = {
    "Gustave": "Gustave builds Overcharge as he uses skills, then spends it in one big hit.",
    "Lune": "Lune's skills leave elemental Stains that her other skills use up for stronger effects.",
    "Maelle": "Maelle switches between stances (offensive, defensive, virtuose) as she uses skills.",
    "Sciel": "Sciel uses Foretell: mark enemies first, then cash the marks in.",
    "Monoco": "Monoco learns new skills from enemies and uses the Bestial Wheel.",
    "Verso": "Verso climbs through Perfection ranks by landing hits and avoiding damage.",
}

PLACES = {
    "Lumiere": "Lumière", "SpringMeadows": "Spring Meadows", "Goblu": "Flying Waters",
    "AncientSanctuary": "the Ancient Sanctuary", "GestralVillage": "the Gestral Village",
    "EsquieNest": "Esquie's Nest", "SeaCliff": "the Stone Wave Cliffs",
    "ForgottenBattlefield": "the Forgotten Battlefield", "MonocoStation": "Monoco's Station",
    "OldLumiere": "Old Lumière", "Camp": "camp", "Manor": "the Manor", "WorldMap": "the Continent",
}

# Main story: QuestStatuses.Main_GoldenPath objectives, keyed by their number.
GOLDEN_PATH = {
    1: ("Lumière", "I",
        "In Lumière, the Paintress paints a number each year and everyone that age or older is erased in the Gommage. Gustave and Maelle joined Expedition 33 to stop her.",
        "In Lumière, the Paintress paints a number each year and everyone that age or older is erased in the Gommage. Gustave lost Sophie to this year's Gommage, then set out with Maelle on Expedition 33 to stop the Paintress."),
    2: ("Spring Meadows", "I",
        "The landing on the Continent went horribly wrong. Gustave survived and started gathering the other survivors, beginning with Lune, the expedition's scholar-mage.",
        "A mysterious white-haired man slaughtered most of the expedition on landing. Gustave survived and regrouped with Lune and Maelle, who had been saved by a strange figure called the Curator."),
    3: ("Flying Waters", "I",
        "You crossed Flying Waters and defeated Goblu, the Nevron guarding it.",
        "You crossed Flying Waters and defeated Goblu, the Nevron guarding it."),
    4: ("Ancient Sanctuary", "I",
        "You explored the Ancient Sanctuary.",
        "You explored the Ancient Sanctuary."),
    5: ("Gestral Village", "I",
        "You reached the Gestral Village, home of the Gestrals, a playful warrior people.",
        "You reached the Gestral Village, home of the Gestrals, a playful warrior people."),
    6: ("Esquie's Nest", "I",
        "You met Esquie, a big, cheerful creature who now carries the expedition across the Continent.",
        "You met Esquie, a big, cheerful creature who now carries the expedition across the Continent."),
    7: ("Stone Wave Cliffs", "I",
        "You made your way along the Stone Wave Cliffs, and Act I ended in heartbreak. A stranger named Verso joined the expedition.",
        "You made your way along the Stone Wave Cliffs. Then Act I ended: Renoir, the white-haired man, killed Gustave as he defended Maelle. A stranger named Verso stepped in, let the others escape, and joined the expedition."),
    8: ("Forgotten Battlefield", "II",
        "You crossed the Forgotten Battlefield.",
        "You crossed the Forgotten Battlefield."),
    9: ("Monoco's Station", "II",
        "Monoco, a Gestral fighter, joined the expedition.",
        "Monoco, a Gestral fighter loyal to Verso, joined the expedition."),
    10: ("Old Lumière", "II",
         "You explored Old Lumière, the ruins of the old city.",
         "You explored Old Lumière, the ruins of the old city."),
    11: ("The first Axon", "II",
         "Lune came up with a plan to break the barrier protecting the Paintress, and you defeated the first of two powerful Axons.",
         "A plan to destroy the Paintress's heart at Renoir's mansion failed, so Lune proposed having the Curator forge a weapon from the hearts of two Axons. You defeated the first."),
    12: ("The second Axon", "II",
         "You defeated the second Axon.",
         "You defeated the second Axon, completing the weapon to pierce the Paintress's barrier."),
    13: ("Into the Monolith", "II",
         "With the barrier down, you entered the Monolith.",
         "With the barrier down, you entered the Monolith."),
    14: ("The Paintress", "II",
         "You faced the Paintress inside the Monolith.",
         "Inside the Monolith you defeated Renoir and the Paintress."),
    15: ("Back to Lumière", "III",
         "You returned to Lumière, but nothing was what it seemed.",
         "You came home to Lumière as heroes, until the Curator, the true cause of the Gommage, wiped out its people. A flashback revealed the Dessendre family: grieving Aline became the Paintress inside her late son Verso's painting, and Maelle is her daughter Alicia, reborn without memories."),
    16: ("Confronting Renoir", "III",
         "You went back to Lumière to confront Renoir.",
         "Maelle, remembering who she is, revealed the Curator as Renoir Dessendre, who meant to erase the painted world. You fought him."),
    17: ("Renoir defeated", "III",
         "Renoir was defeated, and a final choice lay ahead.",
         "Renoir relented and left with Aline. What remained was the choice between Maelle and Verso."),
}

# Which main-story step an area belongs to (for "on your route" / "for later").
REGION_STEP = [
    ("springmeadow", 2), ("goblu", 3), ("flyingwater", 3), ("ancientsanctuary", 4),
    ("gestralvillage", 5), ("gestralbeach", 5), ("gestral", 5), ("esquienest", 6), ("esquie", 6),
    ("seacliff", 7), ("stonewave", 7), ("forgottenbattlefield", 8), ("monocostation", 9),
    ("oldlumiere", 10),
]

# Hand-written notes for side quests (value 1-2 = worth going out of your way).
SIDE_QUEST_INFO = {
    "Bonus_LostGestrals": {"note": "a collection: pick them up as you pass, no need to hunt"},
    "Bonus_JournalCollector": {"note": "a collection: pick them up as you pass, no need to hunt"},
}


# Moments from the prologue quest (Quests_LumiereAct1), shown when done.
MOMENTS = [
    ("Quests_LumiereAct1", "FinishDuelWithMaelle", ("You sparred with Maelle in Lumière.",) * 2),
    ("Quests_LumiereAct1", "FoundSophie", ("You spent Gommage day with Sophie.",
                                           "You stayed with Sophie until the Gommage took her.")),
    ("Quests_LumiereAct1", "DefeatMime", ("You beat a Mime on the streets of Lumière.",) * 2),
]

# Hand-written names for side quests whose internal names read badly.
SIDE_QUEST_NAMES = {
    "Bonus_KeyOldLumiere": "You picked up a key for a sewer door in Old Lumière",
}

SKIP_QUEST_PREFIXES = ("Main_", "MainPath_", "Relationship_", "Quests_LumiereAct1")


# ===========================================================================
# Reading saves
# ===========================================================================

def clean(obj):
    """Blueprint fields carry suffixes like 'CurrentLevel_49_97AB...'; strip them."""
    if isinstance(obj, dict):
        return {re.sub(r"_\d+_[0-9A-F]{32}$", "", str(k)): clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean(x) for x in obj]
    return obj


def ticks_to_dt(t):
    try:
        return datetime(1, 1, 1) + timedelta(microseconds=int(t) // 10)
    except (TypeError, ValueError, OverflowError):
        return None


def read_save(path):
    h, props = read_gvas(path)
    p = clean(props)
    when = ticks_to_dt((p.get("SaveDateTime") or {}).get("_ticks")) \
        or datetime.fromtimestamp(path.stat().st_mtime)
    return {"file": path, "header": h, "p": p, "time": when,
            "played": float(p.get("TimePlayed") or 0)}


def _xbox_name(container, fname, head):
    """Xbox app copies have GUID names; give Unreal saves their usual names."""
    for n in (fname, container):
        m = re.search(r"(EXPEDITION_\d+|SavesContainer)", str(n), re.I)
        if m:
            return m.group(1) + ".sav"
    if head.startswith(b"GVAS"):
        base = re.sub(r"[^A-Za-z0-9_]", "_", str(container or fname or "save"))
        return base if base.lower().endswith(".sav") else base + ".sav"
    return None


def find_roots():
    """Folders that directly contain EXPEDITION_N.sav files (Steam/Epic, Proton, Xbox app)."""
    bases = [local_appdata() / "Sandfall" / "Saved" / "SaveGames"]
    bases += [pfx / "AppData/Local/Sandfall/Saved/SaveGames" for pfx in proton_prefixes([1903340])]
    try:
        bases += xgp.materialize(["expedition33"], layout="flat", rename=_xbox_name)
    except OSError:
        pass
    roots = []
    for b in bases:
        if not b.is_dir():
            continue
        for d in [b] + [x for x in b.iterdir() if x.is_dir() and x.name.lower() != "backup"]:
            try:
                if any(SLOT_RE.match(f.name) for f in d.iterdir()) and d not in roots:
                    roots.append(d)
            except OSError:
                pass
    return roots


def load_slots(root: Path):
    slots = []
    for f in sorted(root.iterdir()):
        m = SLOT_RE.match(f.name)
        if not (m and f.is_file()):
            continue
        n = int(m.group(1))
        slot = {"slot": n, "file": f, "backups": []}
        try:
            slot["save"] = read_save(f)
        except (GvasError, OSError, ValueError) as e:
            slot["error"] = str(e)
        bdir = root / "Backup"
        if bdir.is_dir():
            for b in sorted(bdir.iterdir()):
                bm = BACKUP_RE.match(b.name)
                if bm and int(bm.group(1)) == n:
                    try:
                        slot["backups"].append(read_save(b))
                    except (GvasError, OSError, ValueError):
                        pass
            slot["backups"].sort(key=lambda s: s["time"])
        slots.append(slot)
    return slots


# ===========================================================================
# Interpreting
# ===========================================================================

def status(v):
    """'E_QuestStatus::NewEnumerator2' -> 2 (0 not started, 1 in progress, 2 done)."""
    m = re.search(r"(\d+)$", str(v))
    return int(m.group(1)) if m else 0


def golden_path(p):
    objs = ((p.get("QuestStatuses") or {}).get("Main_GoldenPath") or {}).get("ObjectivesStatus") or {}
    steps = {}
    for k, v in objs.items():
        m = re.match(r"^(\d+)_", k)
        if m:
            steps[int(m.group(1))] = status(v)
    return steps


def place_name(level_asset):
    """'Level_AncientSanctuary_Main_V2' -> 'the Ancient Sanctuary'."""
    if not level_asset or level_asset == "None":
        return None
    s = re.sub(r"^(Level_)", "", str(level_asset).split("/")[-1].split(".")[-1])
    s = re.sub(r"(_Main)?(_V\d+)?(_WP)?$", "", s)
    if s in PLACES:
        return PLACES[s]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s).replace("_", " ")


def characters(p):
    out = {}
    for internal, c in (p.get("CharactersCollection") or {}).items():
        if isinstance(c, dict):
            out[CHAR_NAMES.get(internal, internal)] = int(c.get("CurrentLevel") or 0) or None
    party = [CHAR_NAMES.get(m.get("CharacterHardcodedName"), m.get("CharacterHardcodedName"))
             for m in (p.get("CurrentParty") or []) if isinstance(m, dict)]
    return out, party


def pretty_quest(key):
    s = re.sub(r"^(Bonus|Nevron|Quests?)_", "", key)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s).replace("_", ": ", 1).replace("_", " ")
    return s


def region_step(text):
    t = re.sub(r"[^a-z]", "", str(text).lower())
    return next((n for tok, n in REGION_STEP if tok in t), None)


def side_quests(p, current_step=None):
    open_, done = [], []
    for k, q in (p.get("QuestStatuses") or {}).items():
        if k.startswith(SKIP_QUEST_PREFIXES) or not isinstance(q, dict):
            continue
        st = status(q.get("QuestStatus"))
        name = SIDE_QUEST_NAMES.get(k, pretty_quest(k))
        if st == 2:
            done.append(name)
            continue
        if st != 1:
            continue
        objs = q.get("ObjectivesStatus") or {}
        n_done = sum(1 for v in objs.values() if status(v) == 2)
        nxt = next((o for o, v in objs.items() if status(v) == 1), None)
        quest = {"name": name,
                 "detail": f"next: {re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', nxt).lower()}" if nxt else "",
                 "progress": (n_done / len(objs)) if len(objs) > 1 else None,
                 "links": guide_links(NAME, pretty_quest(k), "guide")}
        rs = region_step(k + " " + " ".join(objs))
        if rs and current_step:
            if rs in (current_step, current_step + 1):
                quest["nearby"] = True
            elif rs > current_step + 1:
                quest["later"] = f"for later: {GOLDEN_PATH[rs][0]} is main-story step {rs}"
        open_.append(score_quest(quest, SIDE_QUEST_INFO.get(k)))
    return rank_quests(open_), sorted(done)


def moments(p, spoilers):
    qs = p.get("QuestStatuses") or {}
    out = []
    for quest, obj, texts in MOMENTS:
        st = ((qs.get(quest) or {}).get("ObjectivesStatus") or {}).get(obj)
        if st is not None and status(st) == 2:
            out.append(texts[1 if spoilers else 0])
    return out


def sessions(saves, gap_hours=3):
    """Group saves (oldest first) into play sessions separated by long breaks."""
    groups = []
    for s in saves:
        if groups and (s["time"] - groups[-1][-1]["time"]) < timedelta(hours=gap_hours):
            groups[-1].append(s)
        else:
            groups.append([s])
    return groups


def last_session(slot):
    allsaves = sorted(slot["backups"] + [slot["save"]], key=lambda s: s["time"])
    groups = sessions(allsaves)
    if not groups:
        return None
    g = groups[-1]
    first, last = g[0], g[-1]
    before, after = golden_path(first["p"]), golden_path(last["p"])
    finished = [GOLDEN_PATH[n][0] for n in sorted(after) if after[n] == 2 and before.get(n) != 2 and n in GOLDEN_PATH]
    started = [GOLDEN_PATH[n][0] for n in sorted(after) if after[n] == 1 and before.get(n) == 0 and n in GOLDEN_PATH]
    lv0, _ = characters(first["p"]); lv1, _ = characters(last["p"])
    ups = {n: (lv0.get(n), l) for n, l in lv1.items() if l and lv0.get(n) and l > lv0[n]}
    return {"date": first["time"], "hours": max(0.0, last["played"] - first["played"]) / 3600 or None,
            "finished": finished, "started": started, "level_ups": ups,
            "sessions_seen": len(groups)}


def summarize(slot):
    s = slot["save"]; p = s["p"]
    steps = golden_path(p)
    levels, party = characters(p)
    open_q, done_q = [], []
    hist = sorted(slot["backups"] + [s], key=lambda x: x["time"])
    started = min((x["time"] - timedelta(seconds=x["played"]) for x in hist), default=None)
    current = next((n for n in sorted(steps) if steps[n] == 1), None)
    if current is None:
        current = next((n for n in sorted(steps) if steps[n] == 0), None)
    return {
        "slot": slot["slot"], "file": slot["file"].name,
        "last_played": s["time"], "played": s["played"], "started": started,
        "where": place_name((p.get("LastUsedSavePoint") or {}).get("LevelAssetName") or p.get("MapToLoad")),
        "steps": steps, "current_step": current,
        "levels": levels, "party": party, "gold": p.get("Gold"),
        "open_quests": open_q, "done_quests": done_q,
        "visited": [place_name(v) for v in (p.get("VisitedLevelRowNames") or [])],
    }


# ===========================================================================
# Output
# ===========================================================================

def fmt_hours(sec):
    return f"{int(sec // 3600)}h {int((sec % 3600) // 60):02d}m" if sec else "?"


def ago(when):
    d = (datetime.now() - when).days
    return "today" if d < 1 else f"{d} days ago" if d < 60 else f"about {d // 30} months ago"


def describe(f):
    lead = f["party"][0] if f["party"] else None
    step = GOLDEN_PATH.get(f["current_step"], ("?",))[0] if f["current_step"] else "story complete"
    a = (f"Slot {f['slot']}: {fmt_hours(f['played'])} played, on: {step}"
         + (f", {lead} level {f['levels'].get(lead)}" if lead and f["levels"].get(lead) else ""))
    b = ((f"started on or before {f['started']:%d %b %Y}, " if f["started"] else "")
         + f"last played {f['last_played']:%d %b %Y} ({ago(f['last_played'])})")
    return a, b


def render(f, slot, spoilers):
    k = 3 if spoilers else 2
    L = ["=" * 64, "  CLAIR OBSCUR: EXPEDITION 33 -- PREVIOUSLY ON...", "=" * 64]
    L.append(f"Last played: {f['last_played']:%Y-%m-%d %H:%M} ({ago(f['last_played'])})   Slot: {f['slot']}")
    L.append(f"Time on the expedition: {fmt_hours(f['played'])}")
    L.append("")

    L.append("WHERE YOU ARE")
    cs = f["current_step"]
    if cs and cs in GOLDEN_PATH:
        name, act = GOLDEN_PATH[cs][0], GOLDEN_PATH[cs][1]
        L.append(f"  Act {act}, main story step {cs} of {len(GOLDEN_PATH)}: {name}")
    elif not f["steps"]:
        L.append("  (Couldn't find main-story progress in this save.)")
    elif not cs:
        L.append("  You've finished the main story.")
    if f["where"]:
        L.append(f"  Last rested at an Expedition Flag in {f['where']}")
    L.append("")

    L.append("YOUR EXPEDITION")
    for n in f["party"]:
        lvl = f["levels"].get(n)
        L.append(f"  - {n}" + (f" (level {lvl})" if lvl else "") + (f": {PLAY_TIPS[n]}" if n in PLAY_TIPS else ""))
    benched = [n for n in f["levels"] if n not in f["party"]]
    if benched:
        L.append(f"  Also with you: {', '.join(benched)}")
    if f["gold"] is not None:
        L.append(f"  Chroma: {f['gold']:,}")
    L.append("")

    ls = last_session(slot)
    if ls and (ls["finished"] or ls["started"] or ls["level_ups"]):
        hrs = f", about {ls['hours']:.1f}h" if ls["hours"] else ""
        L.append(f"LAST TIME YOU PLAYED ({ls['date']:%d %b %Y}{hrs})")
        for x in ls["finished"]:
            L.append(f"  - Finished: {x}")
        for x in ls["started"]:
            L.append(f"  - Arrived at: {x}")
        if ls["level_ups"]:
            L.append("  - Level ups: " + ", ".join(f"{n} {a}->{b}" for n, (a, b) in ls["level_ups"].items()))
        L.append("")

    L.append("THE STORY SO FAR" + ("  [spoilers ON]" if spoilers
                                   else "  [twists kept vague: run with --spoilers for full detail]"))
    done = [n for n in sorted(f["steps"]) if f["steps"][n] == 2 and n in GOLDEN_PATH]
    act = None
    for n in done:
        name, a = GOLDEN_PATH[n][0], GOLDEN_PATH[n][1]
        if a != act:
            L.append(f"  Act {a}"); act = a
        L.append(f"   - {name}: {GOLDEN_PATH[n][k]}")
    if cs and cs in GOLDEN_PATH:
        L.append(f"  > NOW: {GOLDEN_PATH[cs][0]}. You're in the middle of this one, so no summary.")
    L.append("")

    m = moments(slot["save"]["p"], spoilers)
    if m:
        L.append("MOMENTS")
        L += [f"  - {x}" for x in m]
        L.append("")
    if f["open_quests"]:
        L.append(f"OPEN SIDE QUESTS ({len(f['open_quests'])} open, {f['done_quests']} done)")
        for q in f["open_quests"][:8]:
            L.append(f"  - {q}")
        if len(f["open_quests"]) > 8:
            L.append(f"  ...and {len(f['open_quests']) - 8} more")
    return "\n".join(L).rstrip()


def resolve_root(root=None):
    if root:
        return Path(root)
    roots = find_roots()
    return roots[0] if roots else None


def readable_slots(root):
    return [s for s in load_slots(root) if "save" in s]


def list_profiles(root=None):
    r = resolve_root(root)
    if not r or not r.is_dir():
        return []
    facts = sorted((summarize(s) for s in readable_slots(r)), key=lambda f: f["started"] or f["last_played"])
    recent = max(facts, key=lambda f: f["last_played"]) if facts else None
    out = []
    for f in facts:
        a, b = describe(f)
        out.append({"id": str(f["slot"]), "label": a, "sublabel": b, "recent": f is recent,
                    "last_played": f["last_played"]})
    return out


def build_recap(profile_id=None, spoilers=False, side=True, root=None, at=None):
    r = resolve_root(root)
    slots = readable_slots(r) if r else []
    if not slots:
        raise ValueError(f"No readable Clair Obscur saves found in {r}")
    facts = [summarize(s) for s in slots]
    f = next((x for x in facts if str(x["slot"]) == str(profile_id)), None) \
        or max(facts, key=lambda x: x["last_played"])
    slot = next(s for s in slots if s["slot"] == f["slot"])
    p = slot["save"]["p"]
    k = 3 if spoilers else 2
    cs = f["current_step"]

    if cs and cs in GOLDEN_PATH:
        headline = f"Act {GOLDEN_PATH[cs][1]}: {GOLDEN_PATH[cs][0]}"
    elif not f["steps"]:
        headline = "Couldn't find main-story progress in this save."
    else:
        headline = "You've finished the main story."
    done_steps = [n for n in sorted(f["steps"]) if f["steps"][n] == 2 and n in GOLDEN_PATH]
    where_lines = [f"Last rested at an Expedition Flag in {f['where']}"] if f["where"] else []

    party = [{"name": n, "level": f["levels"].get(n), "note": PLAY_TIPS.get(n, "")} for n in f["party"]]
    benched = [n for n in f["levels"] if n not in f["party"]]
    who_lines = []
    if benched:
        who_lines.append(f"Also with you: {', '.join(benched)}")
    if f["gold"] is not None:
        who_lines.append(f"Chroma: {f['gold']:,}")

    ls = last_session(slot)
    last = None
    if ls and (ls["finished"] or ls["started"] or ls["level_ups"]):
        lines = [f"Finished: {x}" for x in ls["finished"]] + [f"Arrived at: {x}" for x in ls["started"]]
        if ls["level_ups"]:
            lines.append("Level ups: " + ", ".join(f"{n} {a} -> {b}" for n, (a, b) in ls["level_ups"].items()))
        hrs = f", about {ls['hours']:.1f}h" if ls["hours"] else ""
        last = {"title": f"Last time you played ({ls['date']:%d %b %Y}{hrs})", "lines": lines}

    items = [{"group": f"Act {GOLDEN_PATH[n][1]}", "title": GOLDEN_PATH[n][0], "text": GOLDEN_PATH[n][k]}
             for n in done_steps]
    now = f"{GOLDEN_PATH[cs][0]}. You're in the middle of this one, so no summary." \
        if cs and cs in GOLDEN_PATH else None

    sq = None
    if side:
        open_q, done_q = side_quests(p, cs)
        sq = {"open": open_q, "done": done_q, "note": ""}

    guides = []
    if cs and cs in GOLDEN_PATH:
        guides = [dict(g, label=f"{GOLDEN_PATH[cs][0]}: {g['label']}")
                  for g in guide_links(NAME, GOLDEN_PATH[cs][0])]

    return {
        "game": NAME, "key": KEY, "spoilers": spoilers,
        "profile": describe(f)[0],
        "header": {"last_played": f"{f['last_played']:%Y-%m-%d %H:%M}", "time_away": ago(f["last_played"]),
                   "playtime": fmt_hours(f["played"])},
        "screenshot": None,
        "where": {"headline": headline, "lines": where_lines,
                  "progress": (len(done_steps), len(GOLDEN_PATH), "main-story steps done") if f["steps"] else None},
        "who": {"lines": who_lines, "party": party},
        "last_session": last,
        "story": {"items": items, "now": now, "notes": []},
        "choices": {"title": "Moments", "items": moments(p, spoilers)},
        "side_quests": sq,
        "guides": guides,
        "notes": [],
    }


def pick_slot(facts, choice=None):
    recent = max(facts, key=lambda f: f["last_played"])
    if choice is not None:
        hit = [f for f in facts if str(f["slot"]) == str(choice)]
        if hit:
            return hit[0]
        sys.exit(f'No slot "{choice}". Run --characters to see them.')
    if len(facts) == 1 or not sys.stdin.isatty():
        return recent
    print("You have more than one expedition (oldest first):\n")
    for f in facts:
        a, b = describe(f)
        print(f"  {a}{'   <- most recent' if f is recent else ''}\n     {b}\n")
    while True:
        ans = input(f"Which slot? [Enter = {recent['slot']}]: ").strip()
        if not ans:
            print(); return recent
        hit = [f for f in facts if str(f["slot"]) == ans]
        if hit:
            print(); return hit[0]
        print("  Please type one of the slot numbers above.")


def run(args):
    if args.save:
        target = Path(args.save)
        root = target.parent if target.is_file() else target
    else:
        roots = [Path(args.root)] if args.root else find_roots()
        if not roots:
            sys.exit("Couldn't find Clair Obscur saves. Pass --root with the folder that holds "
                     "EXPEDITION_0.sav.")
        root = roots[0]
    slots = load_slots(root)
    bad = [s for s in slots if "error" in s]
    for s in bad:
        print(f"(Skipping {s['file'].name}: couldn't read it -- {s['error']})", file=sys.stderr)
    slots = [s for s in slots if "save" in s]
    if not slots:
        sys.exit(f"No readable EXPEDITION_N.sav files in {root}")

    facts = [summarize(s) for s in slots]
    facts.sort(key=lambda f: f["started"] or f["last_played"])

    if args.save and Path(args.save).is_file():
        f = next(x for x in facts if x["file"] == Path(args.save).name)
    else:
        if args.characters or args.list:
            for f in facts:
                a, b = describe(f)
                print(f"{a}\n   {b}\n")
            return
        f = pick_slot(facts, args.character)
    slot = next(s for s in slots if s["slot"] == f["slot"])

    if args.dump:
        h = slot["save"]["header"]
        print(f"# {slot['file'].name}  engine {h.get('engine')}  class {h.get('class')}")
        for path, v in flatten(slot["save"]["p"]):
            s = v if isinstance(v, str) else json.dumps(v, default=str)
            print(f"{path} = {s[:160]}")
        return
    if args.json:
        print(json.dumps(f, indent=2, default=str, ensure_ascii=False))
        return
    print(render_text(build_recap(f["slot"], args.spoilers, not args.no_side, root)))
