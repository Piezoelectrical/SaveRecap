"""
Stardew Valley module for save_recap.py

Saves are XML (no file extension):
    %APPDATA%\\StardewValley\\Saves\\<Name>_<id>\\<Name>_<id>        the whole farm
    %APPDATA%\\StardewValley\\Saves\\<Name>_<id>\\SaveGameInfo        farmer summary (small)
    ...\\<Name>_<id>_old, SaveGameInfo_old                          the day before

Stardew has no single story to recap, so the "story" here is your progress:
the calendar, Community Center (or Joja), unlocks, skills and friendships.
Written against the documented 1.6 save layout; not yet checked on a real save.
"""

import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from recap_core import guide_links, score_quest, rank_quests, render_text  # noqa: E402
from platform_paths import roaming_appdata  # noqa: E402
import xgp  # noqa: E402

NAME = "Stardew Valley"
KEY = "stardew"
WIKI = "https://stardewvalleywiki.com/"
XSI = "{http://www.w3.org/2001/XMLSchema-instance}type"

SEASONS = ["Spring", "Summer", "Fall", "Winter"]
SKILLS = [("farmingLevel", "Farming"), ("fishingLevel", "Fishing"), ("foragingLevel", "Foraging"),
          ("miningLevel", "Mining"), ("combatLevel", "Combat")]
HOUSE = {0: "the starter cabin", 1: "a house with a kitchen", 2: "a house with a nursery",
         3: "a fully upgraded house with a cellar"}

# Community Center rooms: mail flag when done, and what finishing it unlocks.
CC_ROOMS = [
    ("Pantry", "ccPantry", "the Greenhouse"),
    ("Crafts Room", "ccCraftsRoom", "the bridge to the Quarry"),
    ("Fish Tank", "ccFishTank", "removing the glittering boulder by the mountain lake"),
    ("Boiler Room", "ccBoilerRoom", "the minecarts"),
    ("Bulletin Board", "ccBulletin", "a friendship boost with the townspeople"),
    ("Vault", "ccVault", "the bus to the Calico Desert"),
]
JOJA_FLAGS = ["jojaPantry", "jojaCraftsRoom", "jojaFishTank", "jojaBoilerRoom", "jojaVault"]

# Other milestones: mail flag -> (shown always, shown with spoilers only?)
MILESTONES = [
    ("HasRustyKey", "You have the Rusty Key to the sewers."),
    ("HasSkullKey", "You have the Skull Key to the Skull Cavern."),
    ("ccMovieTheater", "The movie theater is open."),
    ("JojaMember", "You bought a Joja membership."),
]


# ===========================================================================
# Reading
# ===========================================================================

def find_roots():
    """Steam/GOG (and Mac/Linux), plus the Xbox app's redirected or container saves."""
    home = Path.home()
    cands = [roaming_appdata() / "StardewValley" / "Saves",
             Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")) / "StardewValley" / "Saves"]
    cands += xgp.packaged_appdata(["stardewvalley"], "StardewValley", "Saves")
    try:
        cands += xgp.materialize(["stardewvalley"], layout="folders")
    except OSError:
        pass
    out = []
    for c in cands:
        if c.is_dir() and any(farm_folders(c)) and c not in out:
            out.append(c)
        elif c.is_dir():                                  # Xbox copies may nest one level deeper
            for sub in c.iterdir():
                if sub.is_dir() and any(farm_folders(sub)) and sub not in out:
                    out.append(sub)
    return out


def farm_folders(root):
    try:
        return [d for d in Path(root).iterdir()
                if d.is_dir() and (d / "SaveGameInfo").is_file() and (d / d.name).is_file()]
    except OSError:
        return []


def txt(el, path, default=None):
    if el is None:
        return default
    x = el.find(path)
    return x.text if x is not None and x.text is not None else default


def num(el, path, default=0):
    try:
        return float(txt(el, path, default))
    except (TypeError, ValueError):
        return default


def strings(el, path):
    x = el.find(path) if el is not None else None
    return [s.text for s in x] if x is not None else []


def read_info(folder):
    """SaveGameInfo is a <Farmer> element: name, farm, date, money, play time."""
    p = ET.parse(folder / "SaveGameInfo").getroot()
    season = txt(p, "seasonForSaveGame")
    try:
        season = SEASONS[int(season)]
    except (TypeError, ValueError, IndexError):
        season = str(season or "?").capitalize()
    return {
        "name": txt(p, "name", "Farmer"), "farm": txt(p, "farmName", "?"),
        "money": int(num(p, "money")), "ms": num(p, "millisecondsPlayed"),
        "day": int(num(p, "dayOfMonthForSaveGame", 1)), "season": season,
        "year": int(num(p, "yearForSaveGame", 1)),
        "time": datetime.fromtimestamp((folder / folder.name).stat().st_mtime),
    }


def parse_farm(path):
    return ET.parse(path).getroot()


def location(root, xsi_type):
    locs = root.find("locations")
    if locs is None:
        return None
    for loc in locs:
        if loc.get(XSI) == xsi_type or txt(loc, "name") == xsi_type:
            return loc
    return None


def bool_dict(el):
    """<bundles><item><key><int>3</int></key><value><ArrayOfBoolean>...</ArrayOfBoolean></value></item>"""
    out = {}
    if el is None:
        return out
    for item in el.findall("item"):
        k = item.find("key/*")
        v = item.find("value/*")
        if k is not None and v is not None:
            try:
                out[int(k.text)] = [b.text == "true" for b in v]
            except (TypeError, ValueError):
                pass
    return out


def str_dict(el):
    out = {}
    if el is None:
        return out
    for item in el.findall("item"):
        k, v = item.find("key/*"), item.find("value/*")
        if k is not None and v is not None:
            out[k.text] = v.text
    return out


def farm_state(root):
    """Everything the recap needs from one parsed save, as plain Python values."""
    p = root.find("player")
    mail = set(strings(p, "mailReceived"))
    for flag in ("hasRustyKey", "hasSkullKey"):          # pre-1.6 saves keep these as tags
        if txt(p, flag) == "true":
            mail.add("H" + flag[1:])

    season = str(txt(root, "currentSeason", "spring")).capitalize()
    friends = {}
    fd = p.find("friendshipData") if p is not None else None
    if fd is not None:
        for item in fd.findall("item"):
            who = txt(item, "key/string")
            f = item.find("value/Friendship")
            if who and f is not None:
                friends[who] = {"points": int(num(f, "Points")), "status": txt(f, "Status", "Friendly")}

    quests = []
    ql = p.find("questLog") if p is not None else None
    if ql is not None:
        for q in ql:
            title = txt(q, "_questTitle") or txt(q, "questTitle")
            if not title or txt(q, "completed") == "true":
                continue
            quests.append({"title": title,
                           "objective": txt(q, "_currentObjective") or "",
                           "days_left": int(num(q, "daysLeft")),
                           "money": int(num(q, "moneyReward")),
                           "daily": txt(q, "dailyQuest") == "true",
                           "kind": (q.get(XSI) or "Quest")})

    orders = []
    so = root.find("specialOrders")
    if so is not None:
        for o in so:
            state = txt(o, "questState", "")
            if state and state.lower() not in ("inprogress", "0"):
                continue
            key = txt(o, "questKey", "")
            orders.append({"title": re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key.split("_")[-1]) or "Special order",
                           "requester": txt(o, "requester", "")})

    # Bundles: definitions live in <bundleData>, progress in the Community Center.
    bundle_defs = str_dict(root.find("bundleData"))
    cc = location(root, "CommunityCenter")
    progress = bool_dict(cc.find("bundles")) if cc is not None else {}
    if not progress:
        for el in root.iter("bundles"):                  # fall back: wherever they're kept
            progress = bool_dict(el)
            if progress:
                break

    museum = location(root, "LibraryMuseum")
    museum_count = len(museum.findall("museumPieces/item")) if museum is not None else 0

    return {
        "farmer": txt(p, "name", "Farmer"), "farm": txt(p, "farmName", "?"),
        "date": (int(num(root, "year", 1)), season, int(num(root, "dayOfMonth", 1))),
        "money": int(num(p, "money")), "earned": int(num(p, "totalMoneyEarned")),
        "ms": num(p, "millisecondsPlayed"),
        "skills": {label: int(num(p, tag)) for tag, label in SKILLS},
        "mine": int(num(p, "deepestMineLevel")),
        "house": int(num(p, "houseUpgradeLevel")),
        "spouse": txt(p, "spouse"),
        "mail": mail, "friends": friends, "quests": quests, "orders": orders,
        "bundle_defs": bundle_defs, "bundle_progress": progress, "museum": museum_count,
    }


# ===========================================================================
# Interpreting
# ===========================================================================

def bundles(state):
    """[{room, name, have, need, done}] from bundleData ('Pantry/0' -> 'Spring Crops/O 465 20/24 1 0 ...')."""
    out = []
    for key, val in state["bundle_defs"].items():
        room, _, idx = key.partition("/")
        try:
            idx = int(idx)
        except ValueError:
            continue
        parts = (val or "").split("/")
        if len(parts) < 3:
            continue
        name = parts[6] if len(parts) > 6 and parts[6] else parts[0]
        slots = len(parts[2].split()) // 3
        need = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() and int(parts[4]) > 0 else slots
        have = sum(state["bundle_progress"].get(idx, [])[:slots])
        out.append({"room": room, "name": name, "have": min(have, need), "need": need,
                    "done": have >= need})
    return out


def rooms_done(state):
    return [r for r, flag, _ in CC_ROOMS if flag in state["mail"]]


def route(state):
    if "JojaMember" in state["mail"]:
        return "joja"
    return "cc"


def hearts(points):
    return points // 250


def date_text(d):
    return f"Year {d[0]}, {d[1]} {d[2]}"


def fmt_hours(ms):
    s = ms / 1000
    return f"{int(s // 3600)}h {int((s % 3600) // 60):02d}m" if s else "?"


def ago(when):
    d = (datetime.now() - when).days
    return "today" if d < 1 else f"{d} days ago" if d < 60 else f"about {d // 30} months ago"


def wiki(page, anchor=None):
    url = WIKI + quote_plus(page.replace(" ", "_"), safe="_'")
    return url + ("#" + anchor.replace(" ", "_") if anchor else "")


def last_day(folder, now):
    """Compare today's save with the game's own copy of the day before."""
    old = folder / f"{folder.name}_old"
    if not old.is_file():
        return None
    try:
        before = farm_state(parse_farm(old))
    except (ET.ParseError, OSError):
        return None
    lines = []
    dm = now["money"] - before["money"]
    if dm:
        lines.append(f"Money: {before['money']:,}g -> {now['money']:,}g ({'+' if dm > 0 else ''}{dm:,}g)")
    for s, lvl in now["skills"].items():
        if lvl > before["skills"].get(s, 0):
            lines.append(f"{s} went up to level {lvl}")
    if now["mine"] > before["mine"]:
        lines.append(f"Reached mine floor {now['mine']} (was {before['mine']})")
    for who, f in now["friends"].items():
        h0 = hearts(before["friends"].get(who, {}).get("points", 0))
        if hearts(f["points"]) > h0:
            n = hearts(f["points"])
            lines.append(f"{who}: {n} heart{'' if n == 1 else 's'} (was {h0})")
    gone = {q["title"] for q in before["quests"]} - {q["title"] for q in now["quests"]}
    for t in sorted(gone):
        lines.append(f"Finished or dropped: {t}")
    for r, flag, _ in CC_ROOMS:
        if flag in now["mail"] and flag not in before["mail"]:
            lines.append(f"Completed the {r}!")
    b0 = {(b["room"], b["name"]): b["done"] for b in bundles(before)}
    for b in bundles(now):
        if b["done"] and not b0.get((b["room"], b["name"]), False):
            lines.append(f"Completed the {b['name']} bundle")
    return {"from": date_text(before["date"]), "lines": lines}


# ===========================================================================
# Recap
# ===========================================================================

def list_profiles(root=None):
    r = Path(root) if root else (find_roots() or [None])[0]
    if not r:
        return []
    out = []
    for folder in farm_folders(r):
        try:
            i = read_info(folder)
        except (ET.ParseError, OSError):
            continue
        out.append({"id": folder.name,
                    "label": f"{i['name']} of {i['farm']} Farm: Year {i['year']}, {i['season']} {i['day']}",
                    "sublabel": f"{fmt_hours(i['ms'])} played, {i['money']:,}g, last played "
                                f"{i['time']:%d %b %Y} ({ago(i['time'])})",
                    "last_played": i["time"]})
    out.sort(key=lambda x: x["last_played"])
    if out:
        out[-1]["recent"] = True
    return out


def build_recap(profile_id=None, spoilers=False, side=True, root=None, at=None):
    r = Path(root) if root else (find_roots() or [None])[0]
    folders = farm_folders(r) if r else []
    if not folders:
        raise ValueError(f"No Stardew Valley saves found in {r}")
    folder = next((f for f in folders if f.name == profile_id), None) or \
        max(folders, key=lambda f: (f / f.name).stat().st_mtime)
    info = read_info(folder)
    st = farm_state(parse_farm(folder / folder.name))

    # --- where you are
    year, season, day = st["date"]
    done_rooms = rooms_done(st)
    joja = route(st) == "joja"
    where_lines = [f"{st['money']:,}g in the bank, {st['earned']:,}g earned in total",
                   f"Living in {HOUSE.get(st['house'], 'your farmhouse')}"]
    if st["mine"]:
        where_lines.append(f"Deepest mine floor: {st['mine']} of 120")
    if day >= 25:
        where_lines.append(f"{season} ends on day 28: harvest crops that won't survive into the next season.")
    progress = None
    if joja:
        jd = sum(1 for f in JOJA_FLAGS if f in st["mail"])
        progress = (jd, len(JOJA_FLAGS), "Joja community projects done")
    else:
        progress = (len(done_rooms), len(CC_ROOMS), "Community Center rooms restored")

    # --- who you are
    who_lines = ["Skills: " + ", ".join(f"{k} {v}" for k, v in st["skills"].items())]
    top = max(st["skills"], key=st["skills"].get)
    if st["skills"][top]:
        who_lines.append(f"Your strongest skill is {top} (level {st['skills'][top]}).")
    if st["spouse"]:
        who_lines.append(f"Married to {st['spouse']}." if st["friends"].get(st["spouse"], {}).get("status") == "Married"
                         else f"Engaged to {st['spouse']}.")

    # --- progress so far (the "story")
    items = []
    for room, flag, unlock in CC_ROOMS:
        if flag in st["mail"]:
            items.append({"group": "Community Center", "title": room,
                          "text": f"Restored. That unlocked {unlock}." if spoilers else "Restored."})
    if joja:
        items.append({"group": "Community Center", "title": "Joja",
                      "text": "You sided with Joja and are funding community projects instead of restoring the Community Center."})
    for flag, text in MILESTONES:
        if flag in st["mail"] and flag != "JojaMember":
            items.append({"group": "Unlocks", "title": "Milestone", "text": text})
    if st["museum"]:
        items.append({"group": "Unlocks", "title": "Museum", "text": f"You've donated {st['museum']} items."})
    left = [(room, unlock) for room, flag, unlock in CC_ROOMS if flag not in st["mail"]]
    notes = []
    if not joja and left:
        if spoilers:
            notes += [f"Still to restore: {room} (unlocks {unlock})" for room, unlock in left]
        else:
            notes.append("Still to restore: " + ", ".join(r for r, _ in left))

    # --- friendships
    friends = sorted(((w, f) for w, f in st["friends"].items() if hearts(f["points"]) >= 1),
                     key=lambda x: -x[1]["points"])
    moments = []
    for w, f in friends[:6]:
        status = "" if f["status"] in ("Friendly", None) else f" ({f['status'].lower()})"
        n = hearts(f["points"])
        moments.append(f"{w}: {n} heart{'' if n == 1 else 's'}{status}")

    # --- side quests: quest log, special orders, bundles
    sq = None
    if side:
        open_q = []
        for q in st["quests"]:
            cur = {}
            why = []
            if q["days_left"] > 0:
                why.append(f"{q['days_left']} day{'s' if q['days_left'] != 1 else ''} left")
            quest = {"name": q["title"], "detail": q["objective"], "progress": None, "why": why,
                     "links": guide_links(NAME, q["title"], "quest")[-2:]}
            if 0 < q["days_left"] <= 2:
                quest["urgent"] = "about to expire"
            if q["money"] >= 300:
                cur = {"value": 1, "reward": f"pays {q['money']:,}g"}
            elif q["money"] > 0:
                cur = {"reward": f"pays {q['money']:,}g"}
                quest["why"].append(cur.pop("reward"))
            open_q.append(score_quest(quest, cur))
        for o in st["orders"]:
            open_q.append(score_quest({"name": f"Special order: {o['title']}",
                                       "detail": f"for {o['requester']}" if o["requester"] else "",
                                       "progress": None,
                                       "links": [{"label": "Wiki", "url": wiki("Quests", "Special Orders")}]}))
        if not joja:
            bl = bundles(st)
            by_room = {}
            for b in bl:
                by_room.setdefault(b["room"], []).append(b)
            restored = set(done_rooms)
            for room, bs in by_room.items():
                if room in restored:
                    continue
                remaining = [b for b in bs if not b["done"]]
                for b in remaining:
                    if b["have"] == 0 and len(remaining) > 1:
                        continue                         # only list bundles you've started, or a room's last one
                    cur = {}
                    if len(remaining) == 1:
                        cur = {"value": 2, "reward": f"the last bundle in the {room}"
                               + (f": finishing it unlocks {next(u for r, f, u in CC_ROOMS if r == room)}"
                                  if spoilers and any(r == room for r, f, u in CC_ROOMS) else "")}
                    open_q.append(score_quest({
                        "name": f"{b['name']} Bundle ({room})",
                        "detail": f"{b['have']} of {b['need']} items in",
                        "progress": b["have"] / b["need"] if b["need"] else None,
                        "links": [{"label": "Wiki", "url": wiki("Bundles", f"{b['name']} Bundle")}]}, cur))
            if not bl:
                notes.append("Bundle details weren't found in this save; showing rooms only.")
        sq = {"open": rank_quests(open_q), "done": [],
              "note": "Bundles you haven't started aren't listed, except a room's last one."}

    # --- guides
    guides = [{"label": f"{season}: Wiki", "url": wiki(season)},
              {"label": f"{season}: Crops", "url": wiki("Crops", season + " Crops")}]
    if not joja and left:
        guides.append({"label": "Community Center: Bundles", "url": wiki("Bundles")})
    if friends:
        w = friends[0][0]
        guides.append({"label": f"{w}: Gifts and hearts", "url": wiki(w)})

    ld = last_day(folder, st)
    last = {"title": f"Your last day on the farm ({ld['from']})", "lines": ld["lines"]} \
        if ld and ld["lines"] else None

    return {
        "game": NAME, "key": KEY, "spoilers": spoilers,
        "profile": f"{st['farmer']} of {st['farm']} Farm",
        "header": {"last_played": f"{info['time']:%Y-%m-%d %H:%M}", "time_away": ago(info["time"]),
                   "playtime": fmt_hours(st["ms"] or info["ms"])},
        "screenshot": None,
        "where": {"headline": date_text(st["date"]), "lines": where_lines, "progress": progress},
        "who": {"lines": who_lines, "party": []},
        "last_session": last,
        "story": {"items": items, "now": None, "notes": notes},
        "choices": {"title": "Friendships", "items": moments},
        "side_quests": sq,
        "guides": guides,
        "notes": [],
    }


# ===========================================================================
# CLI
# ===========================================================================

def run(args):
    root = args.root or (str(Path(args.save).parent) if args.save else None)
    profs = list_profiles(root)
    if not profs:
        sys.exit("Couldn't find Stardew Valley saves. Pass --root with your Saves folder.")
    if args.characters or args.list:
        for i, p in enumerate(profs, 1):
            print(f"{i}. {p['label']}\n   {p['sublabel']}\n   ID: {p['id']}\n")
        return
    pid = None
    if args.save:
        pid = Path(args.save).name
    elif args.character:
        c = args.character
        pid = profs[int(c) - 1]["id"] if c.isdigit() and 1 <= int(c) <= len(profs) else c
    if args.dump:
        r = Path(root) if root else find_roots()[0]
        folder = r / (pid or profs[-1]["id"])
        st = farm_state(parse_farm(folder / folder.name))
        for k, v in st.items():
            print(f"{k}: {str(v)[:300]}")
        return
    rec = build_recap(pid, args.spoilers, not args.no_side, root)
    if args.json:
        import json
        print(json.dumps(rec, indent=2, default=str))
        return
    print(render_text(rec))
