"""Cyberpunk 2077 module for save_recap.py (reads metadata.9.json in each save folder)."""

import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from recap_core import guide_links, score_quest, rank_quests, render_text  # noqa: E402
from platform_paths import saved_games_dirs, proton_prefixes, source_label, mac_app_support  # noqa: E402
import xgp  # noqa: E402

# ===========================================================================
# 1. Game knowledge  (the part to keep extending)
# ===========================================================================

# The save stores quest *names* as localization keys ("LocKey#8554").
# Confirmed by matching keys to quest paths across real saves (game v2.5).
LOCKEY_QUESTS = {
    "LocKey#8529": "Playing for Time",
    "LocKey#8554": "Ghost Town",
    "LocKey#8628": "The Space in Between",
    "LocKey#8629": "Disasterpiece",
    "LocKey#19158": "Heroes",
}

SIDE_QUESTS = {
    # path fragment -> display name
    "sq018": "Heroes",
    "sq032": "Tapeworm",
    "sq_q001_wakako": "Payday from Wakako",
}

LIFEPATHS = {"streetkid": "Street Kid", "nomad": "Nomad",
             "corporate": "Corpo", "corpo": "Corpo"}

LIFEPATH_INTRO = {
    "Street Kid": {
        "safe": "You grew up on Night City's streets. A car-theft job for a local fixer went sideways, and that's how you met Jackie Welles.",
        "full": "You grew up on Night City's streets. Kirk Sawyer's car-theft job went sideways, and you got arrested with Jackie Welles, who became your partner and best friend.",
    },
    "Nomad": {
        "safe": "You left your nomad clan and drove into Night City with a smuggled package, along with your new partner Jackie Welles.",
        "full": "You left your nomad clan behind. Smuggling a package across the border is how you met Jackie Welles, who became your partner and best friend.",
    },
    "Corpo": {
        "safe": "You worked counterintelligence at Arasaka until a job went wrong and your corporate life fell apart. You ended up on the street, partnered with Jackie Welles.",
        "full": "You worked counterintelligence at Arasaka until your boss Jenkins's scheme collapsed. Arasaka threw you out with nothing, and you started over on the street with Jackie Welles.",
    },
}

# Base-game main story, in order.
#   ids    - fragments of the quest path ("confirmed" ones were seen in real saves)
#   root   - the quest file id that appears in finishedQuests once the whole line is done
#   thread - Act 2 has parallel leads you can do in any order
#   safe / full - recap without / with the big twists
MAIN_STORY = [
    {"name": "The Rescue", "ids": ["q001_intro"], "root": "q001", "act": "prologue", "thread": "main",
     "safe": "Jump ahead six months: you and Jackie pulled a woman, Sandra Dorsett, out of a Scavenger den.",
     "full": "Jump ahead six months: you and Jackie rescued Sandra Dorsett from Scavengers who were harvesting her implants."},
    {"name": "The Pickup", "ids": ["q003_maelstrom", "q003"], "root": "q003", "act": "prologue", "thread": "main",
     "safe": "The fixer Dexter DeShawn hired you for a big job. Step one: getting a combat robot, the Flathead, from the Maelstrom gang, with Militech's Meredith Stout involved.",
     "full": "Dexter DeShawn hired you for a big job. Step one: getting the Flathead robot from Maelstrom at All Foods, with Militech agent Meredith Stout pulling strings."},
    {"name": "The Information", "ids": ["q004_braindance", "q004"], "root": "q004", "act": "prologue", "thread": "main",
     "safe": "Evelyn Parker and the braindance editor Judy Álvarez helped you scout the target, an Arasaka hotel.",
     "full": "Evelyn Parker and Judy Álvarez used a braindance to show you Konpeki Plaza and the target: the Relic, an Arasaka biochip held by Yorinobu Arasaka."},
    {"name": "The Heist", "ids": ["q005_heist", "q005"], "root": "q005", "act": "prologue", "thread": "main",
     "safe": "The Konpeki Plaza job went badly wrong. You got out with the Relic chip, but the night cost you dearly.",
     "full": "During the heist you watched Yorinobu murder his father, Saburo Arasaka. Jackie was mortally wounded, the Relic chip ended up in your head, and Dex shot you and left you for dead."},
    {"name": "Playing for Time", "ids": ["q101_resurrection"], "root": "q101", "act": "act2", "thread": "main",
     "safe": "You survived, just. The chip in your head is slowly killing you, and you now share your mind with a ghost: the rockerboy Johnny Silverhand.",
     "full": "Goro Takemura, Saburo's bodyguard, pulled you out of a landfill. The Relic saved your life but is overwriting your mind with Johnny Silverhand's engram, and you have weeks to live."},
    # --- Evelyn / Judy lead (q105, confirmed paths) ---
    {"name": "Automatic Love", "ids": ["q105_dollhouse", "q105_01"], "root": "q105", "act": "act2", "thread": "Evelyn",
     "safe": "Looking for Evelyn Parker, you went to Clouds, an upscale dollhouse in Japantown.",
     "full": "At Clouds you learned Evelyn had been taken away, and you dealt with Woodman, who ran the place."},
    {"name": "The Space in Between", "ids": ["q105_02_jigjig", "q105_02"], "root": "q105", "act": "act2", "thread": "Evelyn",
     "safe": "Evelyn's trail led to Fingers, a ripperdoc on Jig-Jig Street.",
     "full": "You found Fingers, the ripperdoc on Jig-Jig Street, and made him tell you what happened to Evelyn."},
    {"name": "Disasterpiece", "ids": ["q105_03_braindance_studio", "q105_03"], "root": "q105", "act": "act2", "thread": "Evelyn",
     "safe": "You and Judy tracked down a black-market braindance studio.",
     "full": "You and Judy tracked down a black-market braindance studio connected to Evelyn."},
    {"name": "Double Life", "ids": ["q105_04"], "root": "q105", "act": "act2", "thread": "Evelyn",
     "safe": "The search for Evelyn came to a head.",
     "full": "The search for Evelyn came to a head."},
    # --- Panam lead (q103, confirmed: starts with Rogue at the Afterlife) ---
    {"name": "Ghost Town", "ids": ["q103_warhead", "q103_01"], "root": "q103", "act": "act2", "thread": "Panam",
     "safe": "Rogue sent you to the Badlands to meet Panam Palmer, a nomad of the Aldecaldos clan.",
     "full": "Rogue sent you to Panam Palmer. You helped her ambush Nash and the Raffen Shiv, getting her car back and earning a favor."},
    {"name": "Lightning Breaks", "ids": ["q103_02"], "root": "q103", "act": "act2", "thread": "Panam",
     "safe": "With the Aldecaldos, you went after someone who might know how the chip works.",
     "full": "With the Aldecaldos, you went after an AV carrying Anders Hellman, the Arasaka scientist behind the Relic."},
    {"name": "Life During Wartime", "ids": ["q103_03"], "root": "q103", "act": "act2", "thread": "Panam",
     "safe": "You learned more about what the chip is doing to you.",
     "full": "Hellman explained the Relic plainly: Johnny's engram is overwriting you, and there is no easy fix."},
    # --- Voodoo Boys lead (ids unconfirmed) ---
    {"name": "M'ap Tann Pèlen", "ids": ["q110_voodoo", "q110_01"], "root": "q110", "act": "act2", "thread": "Voodoo Boys",
     "safe": "In Pacifica, the Voodoo Boys' fixer Placide agreed to help you, if you did them a favor first.",
     "full": "Placide promised the Voodoo Boys would help you reach Alt Cunningham, if you did a job for them first."},
    {"name": "I Walk the Line", "ids": ["q110_02"], "root": "q110", "act": "act2", "thread": "Voodoo Boys",
     "safe": "You dealt with a NetWatch agent hunting the Voodoo Boys.",
     "full": "You chose between the Voodoo Boys and NetWatch agent Bryce Mosley, who wanted you to betray them."},
    {"name": "Transmission", "ids": ["q110_03"], "root": "q110", "act": "act2", "thread": "Voodoo Boys",
     "safe": "The Voodoo Boys' leader Brigitte sent you into cyberspace to find someone who might help with the chip.",
     "full": "Brigitte sent you into cyberspace to meet Alt Cunningham, the netrunner who made Soulkiller, the tech behind the Relic."},
    # --- Takemura lead (ids unconfirmed) ---
    {"name": "Down on the Street", "ids": ["q112_takemura", "q112_01"], "root": "q112", "act": "act2", "thread": "Takemura",
     "safe": "Takemura wants to expose Yorinobu, and recruited you to get to Saburo's daughter, Hanako Arasaka.",
     "full": "Takemura wants to expose Yorinobu as Saburo's killer. The plan: reach Hanako Arasaka and tell her the truth."},
    {"name": "Gimme Danger", "ids": ["q112_02"], "root": "q112", "act": "act2", "thread": "Takemura",
     "safe": "You scouted Arasaka's parade in Japantown with Takemura.",
     "full": "You scouted the Arasaka memorial parade with Takemura, planning to snatch Hanako during it."},
    {"name": "Play It Safe", "ids": ["q112_03"], "root": "q112", "act": "act2", "thread": "Takemura",
     "safe": "You carried out Takemura's plan during the parade.",
     "full": "You kidnapped Hanako Arasaka from her float during the parade."},
    {"name": "Search and Destroy", "ids": ["q112_04"], "root": "q112", "act": "act2", "thread": "Takemura",
     "safe": "Arasaka came for you, and the fight changed your situation with Hanako.",
     "full": "Arasaka stormed the hideout. You rescued Hanako, who agreed to help in exchange for your help against Yorinobu."},
    # --- Johnny lead (ids unconfirmed) ---
    {"name": "Chippin' In", "ids": ["q115_rogue", "q115_01"], "root": "q115", "act": "act2", "thread": "Johnny",
     "safe": "You helped Johnny track down people and things from his past.",
     "full": "You helped Johnny get his old Porsche back and found his old flame Rogue, now a top fixer."},
    {"name": "Never Fade Away", "ids": ["q115_02"], "root": "q115", "act": "act2", "thread": "Johnny",
     "safe": "Johnny settled some unfinished business from his past.",
     "full": "With Rogue, Johnny chased the truth about what happened to Alt in 2023."},
    # --- Act 3 ---
    {"name": "Nocturne Op55N1", "ids": ["q201", "nocturne"], "root": "q201", "act": "act3", "thread": "main",
     "safe": "Every lead led here: the final decision about how to deal with Arasaka and the chip.",
     "full": "With your allies lined up, you faced the final choice: who you trust for the last move against Arasaka Tower."},
]

ACT_ORDER = {"prologue": 0, "act2": 1, "act3": 2}

# Choices and moments, in story order.
#   ("fact", "<fact>=<value>")  -> matched against the save's "facts" list
#   ("debug", "<prefix>")       -> matched against debugString of any save in the playthrough
#   (safe text, full text); safe text None = only shown with --spoilers
NOTES = [
    ("fact", "q003_meredith_won=1", ("In The Pickup, you sided with Militech agent Meredith Stout.",) * 2),
    ("fact", "q003_royce_dead=1", ("Royce, Maelstrom's leader, died in the fight at All Foods.",) * 2),
    ("fact", "q003_royce_dead=0", ("You left Royce, Maelstrom's leader, alive.",) * 2),
    ("debug", "q003_sout", ("Meredith Stout got back in touch after The Pickup, and you met up.",) * 2),
    ("fact", "sq018_done=1", ("Side job Heroes: you spent time with Mama Welles at El Coyote Cojo.",
                              "Side job Heroes: you said goodbye to Jackie at his ofrenda with Mama Welles.")),
    ("debug", "q105_jj_fingers_interrogation_done_punch", ("You got answers out of Fingers the hard way.",) * 2),
    ("fact", "sq032_03_mikoshi_known=1", (None, "Johnny told you about Mikoshi, Arasaka's vault of digitized minds.")),
]


# ===========================================================================
# 2. Finding and reading saves
# ===========================================================================

def _xbox_name(container, fname, head):
    """Xbox app copies: make sure the summary file and screenshot get their usual names."""
    h = head.lstrip()
    if h.startswith(b"{") and b"Data" in head:
        return "metadata.9.json"
    if head.startswith(b"\x89PNG"):
        return "screenshot.png"
    return None


def default_save_dirs():
    """Steam / GOG / Epic share one folder (Saved Games may be moved); plus Proton and the Xbox app."""
    cands = [d / "CD Projekt Red" / "Cyberpunk 2077" for d in saved_games_dirs()]
    cands += [pfx / "Saved Games" / "CD Projekt Red" / "Cyberpunk 2077" for pfx in proton_prefixes([1091500])]
    mac = mac_app_support() / "CD Projekt Red" / "Cyberpunk 2077"          # native Mac version (2025)
    cands += [mac / "Saves", mac / "saves", mac]
    try:
        cands += xgp.materialize(["cyberpunk"], layout="folders", rename=_xbox_name)
    except OSError:
        pass
    out = []
    for p in dict.fromkeys(cands):
        try:
            if p.is_dir() and any(find_metadata_file(d) for d in p.iterdir() if d.is_dir()) \
                    and all(p.resolve() != o.resolve() for o in out):
                out.append(p)
        except OSError:
            pass
    return out


def find_metadata_file(save_dir: Path):
    hits = sorted(save_dir.glob("metadata*.json"))
    return hits[-1] if hits else None


def load_metadata(meta_path: Path) -> dict:
    with open(meta_path, "r", encoding="utf-8-sig") as f:
        raw = json.load(f)
    node = raw
    for key in ("Data", "metadata"):
        if isinstance(node, dict):
            match = next((k for k in node if k.lower() == key.lower()), None)
            if match:
                node = node[match]
    return node if isinstance(node, dict) else raw


def get(meta: dict, *names, default=None):
    lower = {k.lower(): v for k, v in meta.items()}
    for n in names:
        v = lower.get(n.lower())
        if v not in (None, "", []):
            return v
    return default


def save_time(meta: dict, meta_path: Path) -> datetime:
    """The save's own timestamp ("01:02:31, 1.11.2026"); file date as fallback."""
    ts = get(meta, "timestampString")
    if ts:
        for fmt in ("%H:%M:%S, %d.%m.%Y", "%H:%M:%S, %m/%d/%Y"):
            try:
                return datetime.strptime(ts.strip(), fmt)
            except ValueError:
                pass
    return datetime.fromtimestamp(meta_path.stat().st_mtime)


def load_all_saves(root: Path):
    saves = []
    for d in root.iterdir():
        if d.is_dir():
            mp = find_metadata_file(d)
            if mp:
                try:
                    meta = load_metadata(mp)
                except (OSError, ValueError):
                    continue
                saves.append({"dir": d, "meta_path": mp, "meta": meta,
                              "time": save_time(meta, mp)})
    saves.sort(key=lambda s: s["time"], reverse=True)
    return saves


def group_characters(saves):
    """Group saves by playthroughID (one per character). Sorted by start date, oldest first."""
    from datetime import timedelta
    groups = {}
    for s in saves:
        pid = str(get(s["meta"], "playthroughID", default="unknown"))
        groups.setdefault(pid, []).append(s)
    chars = []
    for pid, ss in groups.items():
        ss.sort(key=lambda s: s["time"], reverse=True)
        latest = ss[0]
        # No creation date is stored. Real time always >= time played, so
        # (save time - playthrough time) is the latest possible start date.
        starts = []
        for s in ss:
            try:
                starts.append(s["time"] - timedelta(seconds=float(get(s["meta"], "playthroughTime", "playTime"))))
            except (TypeError, ValueError):
                starts.append(s["time"])
        chars.append({"id": pid, "saves": ss, "latest": latest, "started": min(starts)})
    chars.sort(key=lambda c: c["started"])
    return chars


def describe_character(c):
    m = c["latest"]["meta"]
    lp = get(m, "lifePath")
    lp = LIFEPATHS.get(str(lp).lower(), lp) or "?"
    gender = {"female": "F", "male": "M"}.get(str(get(m, "bodyGender", default="")).lower(), "")
    lvl = int(get(m, "level", default=0) or 0)
    quest = quest_name(get(m, "trackedQuestEntry")) or quest_name(get(m, "trackedQuest")) or "?"
    return (f"{lp} V ({gender}), level {lvl}, {fmt_hours(get(m, 'playthroughTime')) or '?'} played, "
            f"on: {quest}"), (f"started on or before {c['started']:%d %b %Y}, "
                              f"last played {c['latest']['time']:%d %b %Y} ({ago_text(c['latest']['time'])}), "
                              f"{len(c['saves'])} save{'s' if len(c['saves']) != 1 else ''}")


def pick_character(chars, choice=None):
    """Choose a character: by --character number/ID, by prompt, or the most recently played."""
    recent = max(chars, key=lambda c: c["latest"]["time"])
    if choice:
        if choice.isdigit() and 1 <= int(choice) <= len(chars):
            return chars[int(choice) - 1]
        hit = [c for c in chars if c["id"].startswith(choice.lower())]
        if len(hit) == 1:
            return hit[0]
        sys.exit(f'No character "{choice}". Run --characters to see them.')
    if len(chars) == 1 or not sys.stdin.isatty():
        return recent
    print("You have more than one character (oldest first):\n")
    for i, c in enumerate(chars, 1):
        line1, line2 = describe_character(c)
        mark = "   <- most recent" if c is recent else ""
        print(f"  {i}. {line1}{mark}\n     {line2}\n")
    default = chars.index(recent) + 1
    while True:
        ans = input(f"Which character? [1-{len(chars)}, Enter = {default}]: ").strip()
        if not ans:
            print()
            return recent
        if ans.isdigit() and 1 <= int(ans) <= len(chars):
            print()
            return chars[int(ans) - 1]
        print("  Please type one of the numbers above.")


# ===========================================================================
# 3. Interpreting quests
# ===========================================================================

def find_story_quest(qid=None, name=None):
    """Index into MAIN_STORY from a quest path, a LocKey, or a typed quest name."""
    if qid and str(qid).startswith("LocKey#"):
        name = name or LOCKEY_QUESTS.get(str(qid))
        qid = None
    if name:
        n = re.sub(r"[^a-z0-9]", "", name.lower())
        for i, q in enumerate(MAIN_STORY):
            qn = re.sub(r"[^a-z0-9]", "", q["name"].lower())
            if n and (qn == n or n in qn):
                return i
    if qid:
        path = str(qid).lower()
        best, best_len = None, 0
        for i, q in enumerate(MAIN_STORY):
            for frag in q["ids"]:
                if re.search(r"(^|/)" + re.escape(frag) + r"(_|/|$)", path) and len(frag) > best_len:
                    best, best_len = i, len(frag)
        return best
    return None


def quest_name(qid):
    """Readable name for a quest path or LocKey, or None if unknown."""
    if not qid:
        return None
    qid = str(qid)
    if qid.startswith("LocKey#"):
        return LOCKEY_QUESTS.get(qid)
    idx = find_story_quest(qid=qid)
    if idx is not None:
        return MAIN_STORY[idx]["name"]
    for frag, name in SIDE_QUESTS.items():
        if f"/{frag}" in qid.lower():
            return name
    seg = qid.split("/")[2] if qid.count("/") >= 2 else qid
    words = re.sub(r"^(q|sq|mq)\d+[a-z]?_", "", seg).split("_")
    return " ".join(w.capitalize() for w in words if w)


def quest_step(entry_path):
    """'.../02_blackmarket_braindance/talk_judy2' -> 'blackmarket braindance, talk to judy'."""
    if not entry_path or "/" not in str(entry_path):
        return None
    parts = str(entry_path).split("/")[-2:]
    clean = []
    for p in parts:
        p = re.sub(r"^\d+[a-z]?(_\d+)?_", "", p)
        p = re.sub(r"\d+$", "", p).replace("_", " ").strip()
        p = re.sub(r"^talk ", "talk to ", p)
        if p and p != "base":
            clean.append(p)
    return ", ".join(clean) or None


def quest_kind(path):
    p = str(path or "").lower()
    if "/main_quest/" in p:
        return "main story"
    if "/side_quest/" in p:
        return "side job"
    if "/minor_quest/" in p:
        return "gig"
    return None


# ===========================================================================
# 4. Building the facts
# ===========================================================================

def fmt_hours(seconds):
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return None
    return f"{int(s // 3600)}h {int((s % 3600) // 60):02d}m"


def ago_text(when: datetime):
    days = (datetime.now() - when).days
    if days < 1:
        return "today"
    if days < 60:
        return f"{days} days ago"
    return f"about {days // 30} months ago"


def build_facts(save: dict, siblings: list) -> dict:
    meta = save["meta"]
    entry = get(meta, "trackedQuestEntry")              # a real quest path
    tracked_key = get(meta, "trackedQuest")             # a LocKey
    main_key = get(meta, "mainQuest")                   # a LocKey
    finished = set(str(get(meta, "finishedQuests", default="")).split())

    # Where in the main story? Prefer the tracked quest path if it's a main quest.
    story_index = None
    if quest_kind(entry) == "main story":
        story_index = find_story_quest(qid=entry)
    if story_index is None:
        story_index = find_story_quest(qid=main_key)

    # Everything seen across this playthrough's saves (autosaves rotate, so partial).
    pid = get(meta, "playthroughID")
    same = [s for s in siblings if get(s["meta"], "playthroughID") == pid] or [save]
    seen_paths = {get(s["meta"], "trackedQuestEntry") for s in same} - {None}
    debug_seen = {str(get(s["meta"], "debugString", default="")) for s in same}
    facts_list = get(meta, "facts", default=[]) or []

    lifepath = get(meta, "lifePath")
    attrs = {}
    for key, label in [("strength", "Body"), ("reflexes", "Reflexes"),
                       ("technicalAbility", "Technical Ability"),
                       ("intelligence", "Intelligence"), ("cool", "Cool")]:
        v = get(meta, key)
        if isinstance(v, (int, float)):
            attrs[label] = int(v)

    return {
        "save_name": save["dir"].name,
        "last_played": save["time"].strftime("%Y-%m-%d %H:%M"),
        "time_away": ago_text(save["time"]),
        "playtime": fmt_hours(get(meta, "playthroughTime", "playTime")),
        "saves_in_playthrough": len(same),
        "lifepath": LIFEPATHS.get(str(lifepath).lower(), lifepath) if lifepath else None,
        "level": int(get(meta, "level", default=0)) or None,
        "street_cred": int(get(meta, "streetCred", default=0)) or None,
        "attributes": attrs,
        "difficulty": get(meta, "difficulty"),
        "tracked_quest": quest_name(entry) or quest_name(tracked_key),
        "tracked_kind": quest_kind(entry),
        "tracked_step": quest_step(entry),
        "main_quest": quest_name(main_key),
        "story_index": story_index,
        "finished_roots": sorted(finished),
        "seen_paths": sorted(seen_paths),
        "facts": facts_list,
        "debug_seen": sorted(debug_seen),
        "phantom_liberty": any("ep1" in str(x).lower()
                               for x in (get(meta, "additionalContentIds", default=[]) or [])),
        "point_of_no_return": bool(get(meta, "isPointOfNoReturn", default=False)),
        "endgame_save": bool(get(meta, "isEndGameSave", default=False)),
        "screenshot": str(next(save["dir"].glob("screenshot*"), "")) or None,
    }


# ===========================================================================
# 5. Story so far + choices
# ===========================================================================

def lead_status(f):
    """For each Act 2 lead: 'done', 'started', or None, from finishedQuests + seen paths."""
    status = {}
    for i, q in enumerate(MAIN_STORY):
        if q["act"] != "act2" or q["thread"] == "main":
            continue
        t = q["thread"]
        if q["root"] in f["finished_roots"]:
            status[t] = "done"
        elif status.get(t) != "done" and any(find_story_quest(qid=p) == i for p in f["seen_paths"]):
            status[t] = "started"
    return status


def story_so_far(f, spoilers=False):
    key = "full" if spoilers else "safe"
    done = []
    if f["lifepath"] in LIFEPATH_INTRO:
        done.append(("Prologue", LIFEPATH_INTRO[f["lifepath"]][key]))
    idx = f.get("story_index")
    if idx is None:
        return done, None, {}
    cur = MAIN_STORY[idx]
    cur_act = ACT_ORDER[cur["act"]]
    status = lead_status(f)
    for i, q in enumerate(MAIN_STORY):
        if i == idx:
            continue
        q_act = ACT_ORDER[q["act"]]
        if q_act < cur_act and (q["thread"] == "main" or cur["act"] == "act3"):
            done.append((q["name"], q[key]))
        elif q_act == cur_act and i < idx and q["thread"] in ("main", cur["thread"]):
            done.append((q["name"], q[key]))
        elif q_act == cur_act and q["thread"] not in ("main", cur["thread"]) \
                and status.get(q["thread"]) == "done":
            done.append((q["name"], q[key]))       # a whole other lead you finished
    others = {t: s for t, s in status.items() if t != cur["thread"] and s != "done"}
    return done, cur, others


def choices(f, spoilers=False):
    k = 1 if spoilers else 0
    facts = set(f["facts"])
    out = []
    for kind, key, note in NOTES:
        hit = key in facts if kind == "fact" else any(d.startswith(key) for d in f["debug_seen"])
        if hit and note[k]:
            out.append(note[k])
    return out


# ===========================================================================
# 6. Rendering
# ===========================================================================

TIPS = {
    "Intelligence": "You built a netrunner: open your quickhacks while scanning and hack before you shoot.",
    "Reflexes": "You built for speed: dashing and blades or assault rifles are your strengths.",
    "Body": "You built a bruiser: shotguns, LMGs and brute force work well, and you can open doors with Body.",
    "Technical Ability": "You built a tech: crafting, tech weapons that shoot through walls, and tech-locked doors.",
    "Cool": "You built for stealth: crouch, use silenced weapons and knives, and take out enemies quietly.",
}


def render(f: dict, spoilers: bool) -> str:
    L = ["=" * 64, "  CYBERPUNK 2077 -- PREVIOUSLY ON...", "=" * 64]
    L.append(f"Last played: {f['last_played']} ({f['time_away']})   Save: {f['save_name']}")
    if f["playtime"]:
        L.append(f"Time in Night City: {f['playtime']}")
    L.append("")

    L.append("WHERE YOU ARE")
    if f["tracked_quest"]:
        kind = f" ({f['tracked_kind']})" if f["tracked_kind"] else ""
        L.append(f"  Tracking: {f['tracked_quest']}{kind}")
        if f["tracked_step"]:
            L.append(f"  Current step: {f['tracked_step']}")
    if f["main_quest"] and f["main_quest"] != f["tracked_quest"]:
        L.append(f"  Also open: {f['main_quest']}")
    if f["point_of_no_return"]:
        L.append("  !! POINT OF NO RETURN: finish any side content you care about first.")
    if f["endgame_save"]:
        L.append("  This is a post-ending save.")
    L.append("")

    L.append("WHO YOU ARE")
    who = " ".join(x for x in [f"Level {f['level']}" if f["level"] else None, f["lifepath"], "V"] if x)
    L.append(f"  {who}" + (f", Street Cred {f['street_cred']}" if f["street_cred"] else "")
             + (f", {f['difficulty']} difficulty" if f["difficulty"] else ""))
    if f["attributes"]:
        a = f["attributes"]
        L.append("  Attributes: " + ", ".join(f"{k} {v}" for k, v in sorted(a.items(), key=lambda kv: -kv[1])))
        L.append(f"  Tip: {TIPS[max(a, key=a.get)]}")
    L.append("")

    L.append("THE STORY SO FAR" + ("  [spoilers ON]" if spoilers
                                   else "  [twists kept vague: run with --spoilers for full detail]"))
    done, cur, others = story_so_far(f, spoilers)
    for name, text in done:
        L.append(f"  - {name}: {text}")
    if cur:
        lead = f" ({cur['thread']} lead)" if cur["thread"] != "main" else ""
        L.append(f"  > NOW: {cur['name']}{lead}. You're in the middle of this one, so no summary.")
    else:
        L.append("  (Couldn't place this save in the main story. Try --at \"Quest Name\".)")
    for lead, s in others.items():
        if s == "started":
            first = next(q["name"] for q in MAIN_STORY if q["thread"] == lead)
            L.append(f"  Started, not finished: {first} ({lead} lead)")
    L.append("")

    ch = choices(f, spoilers)
    if ch:
        L.append("CHOICES AND MOMENTS")
        for c in ch:
            L.append(f"  - {c}")
        L.append("")
    if f["screenshot"]:
        L.append(f"Last thing you saw: {f['screenshot']}")
    return "\n".join(L)


# ===========================================================================
# 7. Optional narrative recap via Claude
# ===========================================================================

def llm_recap(f: dict, spoilers: bool) -> str:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return "(Set ANTHROPIC_API_KEY to enable --llm.)"
    done, cur, _ = story_so_far(f, spoilers)
    data = {k: f[k] for k in ("playtime", "time_away", "lifepath", "level", "attributes",
                              "tracked_quest", "tracked_step", "difficulty")}
    data["story_so_far"] = [f"{n}: {t}" for n, t in done]
    data["current_main_quest"] = cur["name"] if cur else None
    data["choices"] = choices(f, spoilers)
    rule = ("You may name the major twists in the story so far." if spoilers else
            "Keep major twists (deaths, betrayals, reveals) vague, as the notes do.")
    prompt = (
        "Write a short 'Previously on...' recap for a busy parent returning to Cyberpunk 2077 "
        "after a long break. Use ONLY the data below: (1) 4-6 sentences on the story so far, "
        "weaving in their choices, ending at the current quest and saying nothing about what "
        "happens in it or after; (2) 3 bullet reminders about how their build plays; (3) one "
        f"suggested next step. Under 250 words. {rule} Don't invent anything.\n\n"
        f"{json.dumps(data, indent=2, ensure_ascii=False)}"
    )
    body = json.dumps({"model": "claude-sonnet-5-5", "max_tokens": 700,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            resp = json.load(r)
        return "".join(b.get("text", "") for b in resp.get("content", []))
    except Exception as e:
        return f"(LLM recap failed: {e})"


# ===========================================================================
# CLI
# ===========================================================================

NAME = "Cyberpunk 2077"
KEY = "cyberpunk"


# ===========================================================================
# 7b. Side jobs
# ===========================================================================

# Known side jobs, keyed by the code at the start of their quest folder.
#   name   - the in-game name (used for guide links)
#   value  - 1-2 if the reward is worth going out of your way for
#   quick  - True if it's a short errand
#   note   - one line shown under "why"
SIDE_QUEST_INFO = {
    "sq018": {"name": "Heroes"},
    "sq032": {"name": "Johnny's conversations", "guide": False,
              "note": "moves forward on its own as you play the main story"},
    "sq_q001_wakako": {"name": "Wakako's payment", "quick": True, "guide": False,
                       "note": "just a payment to collect"},
}

MAIN_ROOTS = {q["root"] for q in MAIN_STORY}


def side_root(token):
    """'sq018_jackie' -> 'sq018';  'sq_q001_wakako' stays whole."""
    m = re.match(r"^((?:sq|mq)\d+)", str(token))
    return m.group(1) if m else str(token)


def side_quests(save, siblings):
    meta = save["meta"]
    pid = get(meta, "playthroughID")
    same = sorted([s for s in siblings if get(s["meta"], "playthroughID") == pid] or [save],
                  key=lambda s: s["time"])
    finished = set(str(get(meta, "finishedQuests", default="")).split())
    facts = get(meta, "facts", default=[]) or []

    seen = {}                                   # root -> {"seg", "step", "time"}
    for s in same:
        path = get(s["meta"], "trackedQuestEntry")
        if quest_kind(path) in ("side job", "gig"):
            seg = str(path).split("/")[2]
            seen[side_root(seg)] = {"seg": seg, "step": quest_step(path), "kind": quest_kind(path)}
    for fact in facts:
        m = re.match(r"^((?:sq|mq)\d+)_", fact)
        if m and m.group(1) not in seen:
            seen[m.group(1)] = {"seg": m.group(1), "step": None, "kind": "side job"}
    done_facts = {re.sub(r"_done=1$", "", x) for x in facts if x.endswith("_done=1")}

    open_, done = [], []
    for root, info in seen.items():
        if root in MAIN_ROOTS:
            continue
        cur = SIDE_QUEST_INFO.get(root, {})
        name = cur.get("name") or (re.sub(r"^((?:sq|mq)\d+_?)", "", info["seg"]).replace("_", " ").title()
                                   or root)
        if root in finished or root in done_facts:
            done.append(name)
            continue
        q = {"name": name, "detail": f"last step: {info['step']}" if info["step"] else "",
             "progress": None,
             "links": guide_links(NAME, name, "side job") if cur.get("guide", True) else []}
        open_.append(score_quest(q, cur))
    for tok in sorted(finished):                # finished side jobs we never saw in progress
        if (tok.startswith(("sq", "mq")) and tok not in MAIN_ROOTS
                and SIDE_QUEST_INFO.get(tok, {}).get("name", tok) not in done):
            done.append(SIDE_QUEST_INFO.get(tok, {}).get("name", tok))
    return {"open": rank_quests(open_), "done": sorted(set(done)),
            "note": "Cyberpunk's quick save summary only lists the jobs you tracked or finished. "
                    "Jobs you picked up but never tracked won't show until the full save is read."}


# ===========================================================================
# 7c. Structured recap (used by the app and the terminal)
# ===========================================================================

ACT_LABEL = {"prologue": "Act 1", "act2": "Act 2", "act3": "Act 3"}


def resolve_root(root=None):
    if root:
        return Path(root)
    roots = default_save_dirs()
    return roots[0] if roots else None


def mod_info(save, siblings, root):
    """Signs that a save or playthrough is modded. Returns a list of plain-language notes."""
    meta = save["meta"]
    notes, names = [], []
    flagged = bool(get(meta, "isModded", default=False))
    for m in get(meta, "enabledModioInfo", default=[]) or []:
        names.append(str(m.get("name") or m.get("id") or m) if isinstance(m, dict) else str(m))
    try:
        em = json.loads((Path(root) / "EnabledMods.json").read_text(encoding="utf-8-sig"))
        for m in em.get("enabled_mods", []) or []:
            names.append(str(m.get("name") or m.get("id") or m) if isinstance(m, dict) else str(m))
    except (OSError, ValueError, AttributeError):
        pass
    pid = get(meta, "playthroughID")
    odd = sorted({str(get(s["meta"], "trackedQuestEntry")).split("/")[0]
                  for s in siblings if get(s["meta"], "playthroughID") == pid
                  and get(s["meta"], "trackedQuestEntry")
                  and not str(get(s["meta"], "trackedQuestEntry")).startswith(("quests/", "LocKey"))})
    names = list(dict.fromkeys(n for n in names if n))
    if flagged or names:
        what = f": {', '.join(names[:6])}" + (f" and {len(names) - 6} more" if len(names) > 6 else "") if names else ""
        notes.append(f"Modded save{what}. The recap reads the game's own save summary, so it should still be "
                     "right, but mods that change the story, quests or perks can throw it off.")
    if odd:
        notes.append(f"Some tracked quests don't look like base-game quests ({', '.join(odd[:3])}); "
                     "they may come from a mod and are shown with their raw names.")
    if not notes and root:
        notes.append("No mods detected. Mods installed by hand (outside the game's own mod support) "
                     "may not show up here.")
    return notes


def list_profiles(root=None):
    r = resolve_root(root)
    if not r or not r.is_dir():
        return []
    chars = group_characters(load_all_saves(r))
    recent = max(chars, key=lambda c: c["latest"]["time"]) if chars else None
    out = []
    for c in chars:
        a, b = describe_character(c)
        out.append({"id": c["id"], "label": a, "sublabel": b, "recent": c is recent,
                    "last_played": c["latest"]["time"]})
    return out


def build_recap(profile_id=None, spoilers=False, side=True, root=None, at=None):
    r = resolve_root(root)
    saves = load_all_saves(r)
    chars = group_characters(saves)
    if not chars:
        raise ValueError(f"No Cyberpunk saves found in {r}")
    char = next((c for c in chars if c["id"] == profile_id), None) \
        or max(chars, key=lambda c: c["latest"]["time"])
    save = char["latest"]
    f = build_facts(save, saves)
    if at:
        idx = find_story_quest(name=at)
        if idx is not None:
            f["story_index"] = idx

    where_lines = []
    if f["tracked_step"]:
        where_lines.append(f"Current step: {f['tracked_step']}")
    if f["main_quest"] and f["main_quest"] != f["tracked_quest"]:
        where_lines.append(f"Also open: {f['main_quest']}")
    if f["point_of_no_return"]:
        where_lines.append("POINT OF NO RETURN: finish any side content you care about first.")

    done, cur, others = story_so_far(f, spoilers)
    items = []
    for name, text in done:
        q = next((x for x in MAIN_STORY if x["name"] == name), None)
        items.append({"group": ACT_LABEL[q["act"]] if q else "Act 1", "title": name, "text": text})
    notes = []
    for lead, s in others.items():
        if s == "started":
            first = next(q["name"] for q in MAIN_STORY if q["thread"] == lead)
            notes.append(f"Started, not finished: {first} ({lead} lead)")
    if f["phantom_liberty"]:
        notes.append("Phantom Liberty recap isn't written yet.")
    now = None
    if cur:
        lead = f" ({cur['thread']} lead)" if cur["thread"] != "main" else ""
        now = f"{cur['name']}{lead}. You're in the middle of this one, so no summary."
    elif f.get("tracked_quest"):
        now = "Couldn't place this save in the main story."

    who_lines = [" ".join(x for x in [f"Level {f['level']}" if f["level"] else None, f["lifepath"], "V"] if x)
                 + (f", Street Cred {f['street_cred']}" if f["street_cred"] else "")
                 + (f", {f['difficulty']} difficulty" if f["difficulty"] else "")]
    if f["attributes"]:
        a = f["attributes"]
        who_lines.append("Attributes: " + ", ".join(f"{k} {v}" for k, v in sorted(a.items(), key=lambda kv: -kv[1])))
        who_lines.append(TIPS[max(a, key=a.get)])

    seen_main = len([i for i in items if i["title"] != "Prologue"])
    guides = []
    if cur:
        guides = [dict(g, label=f"{cur['name']}: {g['label']}") for g in guide_links(NAME, cur["name"])]

    return {
        "game": NAME, "key": KEY, "spoilers": spoilers,
        "profile": describe_character(char)[0],
        "header": {"last_played": f["last_played"], "time_away": f["time_away"],
                   "playtime": f["playtime"]},
        "screenshot": f["screenshot"],
        "where": {"headline": f"Tracking: {f['tracked_quest']}" + (f" ({f['tracked_kind']})" if f["tracked_kind"] else "")
                  if f["tracked_quest"] else "No quest tracked",
                  "lines": where_lines,
                  "progress": (seen_main, len(MAIN_STORY), "main jobs behind you (rough count)") if cur else None},
        "who": {"lines": who_lines, "party": []},
        "last_session": None,
        "story": {"items": items, "now": now, "notes": notes},
        "choices": {"title": "Choices and moments", "items": choices(f, spoilers)},
        "side_quests": side_quests(save, saves) if side else None,
        "guides": guides,
        "notes": mod_info(save, saves, r),
    }




def find_roots():
    return default_save_dirs()


def run(args):
    if args.story_list:
        for q in MAIN_STORY:
            lead = f"  ({q['thread']} lead)" if q["thread"] != "main" else ""
            print(f"{q['act']:<9} {q['name']}{lead}")
        return

    if args.save:
        save_dir = Path(args.save)
        root = save_dir.parent
    else:
        roots = [Path(args.root)] if args.root else default_save_dirs()
        if not roots:
            sys.exit("Couldn't find the Cyberpunk save folder. Pass --root or --save.")
        root = roots[0]
    saves = load_all_saves(root)
    if args.save:
        save = next((s for s in saves if s["dir"].resolve() == save_dir.resolve()), None)
        if not save:
            sys.exit(f"No readable metadata*.json in {save_dir}")
    else:
        if not saves:
            sys.exit(f"No saves with metadata found in {root}")
        chars = group_characters(saves)
        if args.characters:
            for i, c in enumerate(chars, 1):
                line1, line2 = describe_character(c)
                print(f"{i}. {line1}\n   {line2}\n   ID: {c['id']}\n")
            return
        if args.list:
            for s in saves:
                m = s["meta"]
                q = quest_name(get(m, "trackedQuestEntry")) or "?"
                print(f"{s['time']:%Y-%m-%d %H:%M}  {s['dir'].name:<14} "
                      f"{fmt_hours(get(m, 'playthroughTime')) or '':>8}  "
                      f"char {next(i for i, c in enumerate(chars, 1) if s in c['saves'])}  {q}")
            return
        save = pick_character(chars, args.character)["latest"]

    if args.dump:
        for k in sorted(save["meta"]):
            v = save["meta"][k]
            s = v if isinstance(v, str) else json.dumps(v)
            print(f"{k}: {s[:160]}{'...' if len(s) > 160 else ''}")
        return

    f = build_facts(save, saves)
    if args.at:
        idx = find_story_quest(name=args.at)
        if idx is None:
            sys.exit(f'Unknown quest "{args.at}". Run --story-list to see the names.')
        f["story_index"] = idx
    if args.json:
        print(json.dumps(f, indent=2, ensure_ascii=False))
        return
    rec = build_recap(get(save["meta"], "playthroughID"), args.spoilers, not args.no_side, root, args.at)
    print(render_text(rec))
    if args.llm:
        print("\n--- NARRATIVE RECAP ---")
        print(llm_recap(f, args.spoilers))
