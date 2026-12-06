"""
Grand Theft Auto V module for save_recap.py (Legacy and Enhanced editions)

Story saves are SGTA50000 ... SGTA50015 (slot 16 = autosave) under
    Documents\\Rockstar Games\\GTA V\\Profiles\\<profile>\\          (Legacy)
    Documents\\Rockstar Games\\GTAV Enhanced\\Profiles\\<profile>\\  (Enhanced)
The game data is AES-encrypted, but the save's title -- the last mission and the
completion percentage, as shown in the load menu -- is stored as plain text at
the start of the file (offset 4, 256 bytes of UTF-16). This module reads only
that title; it does not decrypt anything.
"""

import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from recap_core import guide_links, render_text  # noqa: E402
from platform_paths import documents_dirs, proton_prefixes, source_label  # noqa: E402

NAME = "Grand Theft Auto V"
KEY = "gta5"
SLOT_RE = re.compile(r"^SGTA5(\d{4})$")
EDITIONS = [("GTAV Enhanced", "Enhanced"), ("GTA V", "Legacy")]

# Story chapters: (name, safe summary, full summary)
CHAPTERS = [
    ("Prologue",
     "In 2004, a bank job in North Yankton went badly wrong for Michael, Trevor and their crew. Nine years later, Michael lives a comfortable, unhappy life in Los Santos under a new name.",
     "In 2004, a bank job in North Yankton went badly wrong. Michael survived thanks to a secret deal with the FIB, and nine years later lives in Los Santos under witness protection."),
    ("Act 1: Los Santos",
     "Franklin, a repo man for car dealer Simeon, crossed paths with Michael De Santa while repossessing a car from Michael's son. After Michael wrecked a house belonging to cartel boss Martin Madrazo, he owed Madrazo a fortune and pulled Franklin into crime with his old fixer, Lester Crest.",
     "Franklin, a repo man for car dealer Simeon, crossed paths with Michael De Santa while repossessing a car from Michael's son. After Michael wrecked a house belonging to cartel boss Martin Madrazo, he owed Madrazo a fortune and pulled Franklin into crime with his old fixer, Lester Crest."),
    ("The Jewel Store Job",
     "To pay off Madrazo, Michael, Franklin and Lester planned and pulled off a robbery of the Vangelico jewelry store.",
     "To pay off Madrazo, Michael, Franklin and Lester planned and pulled off a robbery of the Vangelico jewelry store."),
    ("Act 2: Trevor",
     "Out in Blaine County, Trevor Philips, Michael's unpredictable old partner, saw the jewel heist on the news, worked out that Michael was alive, and came to Los Santos. The three of them got dragged into dirty work for corrupt federal agents.",
     "Trevor saw the jewel heist on the news, realized Michael had faked his death, and came to Los Santos. Corrupt FIB agents Steve Haines and Dave Norton forced Michael, Trevor and Franklin to do their dirty work, and Michael's family walked out on him."),
    ("The Merryweather Heist",
     "The crew pulled a job against the private military company Merryweather at the Port of Los Santos.",
     "The crew pulled a job against the private military company Merryweather at the Port of Los Santos."),
    ("Blitz Play",
     "Lester gave Franklin his first assassination job, and the crew robbed an armored truck.",
     "Lester gave Franklin his first assassination job, and the crew robbed an armored truck."),
    ("The Paleto Score",
     "Michael started working on a movie with producer Solomon Richards, and the crew robbed the bank in Paleto Bay.",
     "Michael started working on a movie with producer Solomon Richards, and the crew robbed the bank in Paleto Bay."),
    ("The Bureau Raid",
     "Old secrets surfaced between Michael and Trevor, and the crew broke into the FIB's headquarters to get out from under the agents' control. Michael started patching things up with his family.",
     "In North Yankton, Trevor learned about Michael's deal with the FIB and that their old friend Brad was buried in Michael's grave. The crew raided the FIB building to wipe the files the corrupt agents held over them, and Michael reunited with his family."),
    ("The Big Score",
     "Lester planned the biggest job of all: the gold in the Union Depository.",
     "Lester planned the biggest job of all: the gold in the Union Depository."),
    ("The Ending",
     "Franklin made his final choice.",
     "Franklin had to choose: kill Trevor, kill Michael, or take everyone on with both of them."),
]

# Story missions in order -> chapter index. Heist variants share a step.
MISSIONS = [
    (["Prologue"], 0),
    (["Franklin and Lamar"], 1), (["Repossession"], 1), (["Complications"], 1), (["Father/Son"], 1),
    (["Chop"], 1), (["Marriage Counseling", "Marriage Counselling"], 1), (["Daddy's Little Girl"], 1),
    (["Friend Request"], 1), (["The Long Stretch"], 1),
    (["Casing the Jewel Store"], 2), (["Carbine Rifles", "BZ Gas Grenades"], 2), (["Bugstars Equipment"], 2),
    (["The Jewel Store Job"], 2),
    (["Mr. Philips"], 3), (["Trevor Philips Industries"], 3), (["Nervous Ron"], 3), (["Crystal Maze"], 3),
    (["Friends Reunited"], 3), (["Fame or Shame"], 3), (["Dead Man Walking"], 3), (["Three's Company"], 3),
    (["By the Book"], 3), (["Hood Safari"], 3), (["Did Somebody Say Yoga?"], 3),
    (["Scouting the Port"], 4), (["Minisub"], 4), (["Cargobob"], 4), (["The Merryweather Heist"], 4),
    (["The Hotel Assassination"], 5), (["Boiler Suits"], 5), (["Masks"], 5), (["Trash Truck"], 5),
    (["Tow Truck"], 5), (["Blitz Play"], 5),
    (["I Fought the Law..."], 6), (["Eye in the Sky"], 6), (["Mr. Richards"], 6), (["Caida Libre"], 6),
    (["Deep Inside"], 6), (["Minor Turbulence"], 6), (["Paleto Score Setup"], 6), (["Predator"], 6),
    (["Military Hardware"], 6), (["The Paleto Score"], 6),
    (["Derailed"], 7), (["Monkey Business"], 7), (["Hang Ten"], 7), (["Surveying the Score"], 7),
    (["Bury the Hatchet"], 7), (["Pack Man"], 7), (["Fresh Meat"], 7), (["The Ballad of Rocco"], 7),
    (["Cleaning out the Bureau"], 7), (["Architect's Plans"], 7), (["Fire Truck"], 7),
    (["The Bureau Raid"], 7), (["The Wrap Up"], 7), (["Reuniting the Family"], 7), (["Legal Trouble"], 7),
    (["Lamar Down"], 7),
    (["Meltdown"], 8), (["Planning the Big Score"], 8), (["Stingers", "Sidetracked"], 8),
    (["Gauntlet", "Driller"], 8), (["The Big Score"], 8),
    (["Something Sensible"], 9), (["The Time's Come"], 9), (["The Third Way", "Deathwish"], 9),
]
ENDINGS = {"Something Sensible": "you chose to kill Trevor",
           "The Time's Come": "you chose to kill Michael",
           "The Third Way": "you chose to take everyone on, with Michael and Trevor at your side",
           "Deathwish": "you chose to take everyone on, with Michael and Trevor at your side"}

# Missions that only unlock once the story is over (a save after one means the story is done).
POST_STORY = {"thelastone"}

CREW_TIPS = {
    "Michael": "Michael's special ability slows time while aiming.",
    "Franklin": "Franklin's special ability slows time while driving.",
    "Trevor": "Trevor's special ability is a rage mode: more damage dealt, less taken.",
}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


MISSION_INDEX = {_norm(n): i for i, (names, _) in enumerate(MISSIONS) for n in names}


# ---------------------------------------------------------------------------
# Finding and reading saves
# ---------------------------------------------------------------------------

def find_roots():
    """Profiles folders for both editions, in every Documents location (and Proton)."""
    cands = []
    for docs in documents_dirs():
        for folder, _ in EDITIONS:
            cands.append(docs / "Rockstar Games" / folder / "Profiles")
    for pfx in proton_prefixes([271590, 3240220]):
        for folder, _ in EDITIONS:
            cands.append(pfx / "Documents" / "Rockstar Games" / folder / "Profiles")
    return [c for c in cands if c.is_dir() and any(slots(c))]


def root_label(root):
    """Shown on the game's button in the app."""
    where = source_label(root)
    return f"{edition(Path(root) / 'x')} edition" + (f", {where}" if where else "")


def slots(root):
    """Every SGTA5xxxx file under a Profiles folder (profile folders may be nested one level)."""
    out = []
    root = Path(root)
    try:
        for p in list(root.glob("SGTA5*")) + list(root.glob("*/SGTA5*")) + list(root.glob("*/*/SGTA5*")):
            if p.is_file() and SLOT_RE.match(p.name):
                out.append(p)
    except OSError:
        pass
    return out


def read_title(path):
    with open(path, "rb") as f:
        head = f.read(4 + 256)
    if len(head) < 260:
        raise ValueError("file too short to be a GTA V save")
    return head[4:260].decode("utf-16-le", "replace").split("\x00")[0].strip()


DATE_TAIL = re.compile(r"\s*-\s*\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}(\s+\d{1,2}:\d{2}(:\d{2})?)?\s*$")


def parse_title(title):
    """'The Last One (100.0%) - 04/22/16 15:55:25' -> ('The Last One', 100.0)."""
    t = DATE_TAIL.sub("", title).strip()
    m = re.match(r"^(.*?)\s*\((\d+(?:[.,]\d+)?)\s*%\)\s*(.*)$", t)
    if not m:
        return t, None
    name = (m.group(1) or m.group(3)).strip()
    return name, float(m.group(2).replace(",", "."))


def short_title(mission, pct):
    return f"{mission} ({pct:.1f}%)" if pct is not None else mission


def edition(path):
    s = str(path).replace("\\", "/")
    return "Enhanced" if "/GTAV Enhanced/" in s else "Legacy"


def ago(when):
    d = (datetime.now() - when).days
    return "today" if d < 1 else f"{d} days ago" if d < 60 else f"about {d // 30} months ago"


def slot_info(path):
    title = read_title(path)
    mission, pct = parse_title(title)
    n = int(SLOT_RE.match(path.name).group(1))
    return {"path": path, "slot": n + 1, "autosave": n == 15, "raw_title": title,
            "title": short_title(mission, pct), "mission": mission,
            "pct": pct, "time": datetime.fromtimestamp(path.stat().st_mtime),
            "index": MISSION_INDEX.get(_norm(mission)), "edition": edition(path)}


# ---------------------------------------------------------------------------
# Recap
# ---------------------------------------------------------------------------

def list_profiles(root=None):
    roots = [Path(root)] if root else find_roots()
    out = []
    for r in roots:
        for p in slots(r):
            try:
                s = slot_info(p)
            except (OSError, ValueError):
                continue
            slot = "Autosave" if s["autosave"] else f"Slot {s['slot']}"
            where = source_label(p)
            out.append({"id": str(p), "label": f"{slot}: {s['title'] or '(untitled)'}",
                        "sublabel": f"{s['edition']} edition" + (f", {where}" if where else "")
                                    + f", last played {s['time']:%d %b %Y} ({ago(s['time'])})",
                        "last_played": s["time"]})
    out.sort(key=lambda x: x["last_played"])
    if out:
        out[-1]["recent"] = True
    return out


def build_recap(profile_id=None, spoilers=False, side=True, root=None, at=None):
    roots = [Path(root)] if root else find_roots()
    files = [p for r in roots for p in slots(r)]
    if not files:
        raise ValueError("No GTA V story saves found.")
    path = next((p for p in files if str(p) == str(profile_id)), None) or \
        max(files, key=lambda p: p.stat().st_mtime)
    s = slot_info(path)
    k = 2 if spoilers else 1
    idx = s["index"]

    placed_by = None
    story_done = (s["pct"] is not None and s["pct"] >= 100) or _norm(s["mission"]) in POST_STORY
    if idx is None and story_done:
        idx = len(MISSIONS) - 1
        placed_by = ("100% completion" if s["pct"] and s["pct"] >= 100
                     else f"\"{s['mission']}\" only unlocks after the story")
    if idx is None:
        # Use the furthest story save in the same profile made up to this save's time.
        best = None
        for other in slots(path.parent):
            try:
                o = slot_info(other)
            except (OSError, ValueError):
                continue
            if o["index"] is not None and o["time"] <= s["time"] and (best is None or o["index"] > best["index"]):
                best = o
        if best:
            idx = best["index"]
            label = "autosave" if best["autosave"] else f"slot {best['slot']}"
            placed_by = f"your {label} save after \"{best['mission']}\" ({best['time']:%d %b %Y})"
    if at:
        idx = MISSION_INDEX.get(_norm(at), idx)
    chapter = MISSIONS[idx][1] if idx is not None else None
    finished = chapter == len(CHAPTERS) - 1
    # A save right after a chapter's last mission (e.g. the heist itself) means that chapter is done.
    if chapter is not None and not finished and (idx + 1 >= len(MISSIONS) or MISSIONS[idx + 1][1] != chapter):
        chapter += 1                                # the next chapter has begun; the story isn't over

    where_lines = [f"Last save: {s['title']}" if s["title"] else "Last save has no title"]
    if s["pct"] is not None:
        where_lines.append(f"Completion: {s['pct']:.1f}% (story missions alone count for about 55% of 100%)")
    if idx is not None and not finished and idx + 1 < len(MISSIONS):
        nxt = " / ".join(MISSIONS[idx + 1][0])
        where_lines.append(f"Next story mission in the usual order: {nxt}")
    where_lines.append(f"{s['edition']} edition, {'autosave' if s['autosave'] else 'slot ' + str(s['slot'])}")

    if chapter is None:
        headline = s["mission"] or "Unknown point in the story"
        notes = ["Your last save was made after a side mission or activity, so it can't be placed in the "
                 "story exactly. Pick a save made after a story mission, or use the terminal option "
                 "--at \"Mission name\"."]
    elif finished:
        headline = ("You've finished the story and reached 100%" if s["pct"] and s["pct"] >= 100
                    else "You've finished the story")
        notes = []
    else:
        headline = CHAPTERS[chapter][0]
        notes = []
    if placed_by and chapter is not None:
        if story_done:
            notes.append(f"\"{s['mission']}\" isn't a story mission, but "
                         + ("at 100% completion the whole story is done." if s["pct"] and s["pct"] >= 100
                            else "it only unlocks after the story, so the story is done."))
        else:
            notes.append(f"Your last save came after a side mission, so this is based on {placed_by}.")

    items = []
    if chapter is not None:
        last_done = chapter + 1 if finished else chapter
        for i in range(0, last_done):
            items.append({"group": "", "title": CHAPTERS[i][0], "text": CHAPTERS[i][k]})
        if finished:
            end = ENDINGS.get(s["mission"])
            if end and spoilers:
                items.append({"group": "", "title": "Your ending", "text": f"In {s['mission']}, {end}."})
    now = None
    if chapter is not None and not finished:
        now = f"{CHAPTERS[chapter][0]}. You're in this chapter now, so no summary."

    crew = ["Michael", "Franklin"] + (["Trevor"] if chapter is not None and chapter >= 3 else [])
    if chapter == 0:
        crew = ["Michael", "Trevor"]
    party = [{"name": c, "level": None, "note": CREW_TIPS[c]} for c in crew]
    if finished:
        party = [{"name": c, "level": None, "note": CREW_TIPS[c]} for c in ("Michael", "Franklin", "Trevor")]

    guides = []
    topic = " / ".join(MISSIONS[idx + 1][0]) if idx is not None and not finished and idx + 1 < len(MISSIONS) \
        else (s["mission"] or "story")
    if not finished:
        guides = [dict(g, label=f"{topic}: {g['label']}") for g in guide_links(NAME, topic.split(" / ")[0])]
    elif not (s["pct"] and s["pct"] >= 100):
        guides = [dict(g, label=f"What's left for 100%: {g['label']}")
                  for g in guide_links(NAME, "100% completion", "checklist")]
    guides.append({"label": "100% completion: Checklist",
                   "url": "https://www.gtabase.com/grand-theft-auto-v/guides/gta-5-100-completion-guide-checklist"})

    sq = None
    if side:
        sq = {"open": [], "done": [],
              "note": "Side missions, collectibles and money are inside the encrypted part of GTA V saves, "
                      "which this tool doesn't decrypt. The completion % above includes them."}

    return {
        "game": NAME, "key": KEY, "spoilers": spoilers,
        "profile": f"{'Autosave' if s['autosave'] else 'Slot ' + str(s['slot'])}: {s['title']}",
        "header": {"last_played": f"{s['time']:%Y-%m-%d %H:%M}", "time_away": ago(s["time"]),
                   "playtime": None},
        "screenshot": None,
        "where": {"headline": headline, "lines": where_lines,
                  "progress": (idx + 1, len(MISSIONS), "story missions behind you (in the usual order)")
                  if idx is not None else None},
        "who": {"lines": (["Depending on the ending you chose, not all three may still be around."] if finished else [])
                + (["Switch between characters with the character wheel."] if len(party) > 1 else []),
                "party": party},
        "last_session": None,
        "story": {"items": items, "now": now, "notes": notes},
        "choices": {"title": "Choices", "items": []},
        "side_quests": sq,
        "guides": guides,
        "notes": [],
    }


def run(args):
    root = args.root
    if args.characters or args.list:
        for i, p in enumerate(list_profiles(root), 1):
            print(f"{i}. {p['label']}\n   {p['sublabel']}\n")
        return
    pid = args.save
    if args.character and not pid:
        profs = list_profiles(root)
        c = args.character
        if c.isdigit() and 1 <= int(c) <= len(profs):
            pid = profs[int(c) - 1]["id"]
    if args.dump:
        roots = [Path(root)] if root else find_roots()
        for r in roots:
            for p in slots(r):
                print(f"{p}: {read_title(p)!r}")
        return
    rec = build_recap(pid, args.spoilers, not args.no_side, root, args.at)
    if args.json:
        import json
        print(json.dumps(rec, indent=2, default=str))
        return
    print(render_text(rec))
