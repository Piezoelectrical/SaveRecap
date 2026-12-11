"""
Dave the Diver module for save_recap.py

Saves (Steam):
    Windows  %USERPROFILE%\\AppData\\LocalLow\\nexon\\DAVE THE DIVER\\SteamSData\\<id>\\GameSave_NN_GD.sav
    Mac      ~/Library/Application Support/nexon/DAVE THE DIVER/SteamSData/<id>/
    Linux    the Proton prefix's AppData/LocalLow/nexon/DAVE THE DIVER/SteamSData/<id>/

GameSave_NN_GD.sav is one save slot: JSON, XOR'd with the repeating key "GameData".
(_UP, _UO and _PZ files hold the user profile, options and puzzles, and aren't needed here.)

The save keeps the chapter, missions, money, Cooksta, staff, recipes and fish as IDs and
numbers. Mission names, steps and rewards come from the player's own install (davedata.py);
without it, missions are counted rather than named. Checked against a real Steam save (v1.0.0.972).
"""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from recap_core import guide_links, score_quest, rank_quests, render_text  # noqa: E402
import davedata  # noqa: E402
from platform_paths import local_appdata, mac_app_support, proton_prefixes  # noqa: E402
import xgp  # noqa: E402

NAME = "Dave the Diver"
KEY = "dave"
STEAM_APP = 1868140
XOR_KEY = b"GameData"
DAY_ONE = datetime(2022, 10, 1)          # the in-game calendar starts on 1 October

# Chapters, with the number of main missions each one has (41 in the base story).
# Titles for chapters 5 and 6 differ between sources, so only the number is shown for those.
CHAPTERS = [
    ("Prologue", "A Sushi Bar by the Blue Hole", 3,
     "Your old friend Cobra talked you into a job at the Blue Hole: dive by day to catch fish, "
     "and help run Bancho Sushi by night."),
    ("Chapter 1", "Traces of the Sea People", 8,
     "Signs of an ancient people living somewhere deep in the Blue Hole turned up, and you started "
     "following their trail, with a giant squid ending up on the menu along the way."),
    ("Chapter 2", "Into the Deep", 5,
     "You pushed deeper into the Blue Hole and worked on a way to understand the Sea People's language."),
    ("Chapter 3", "A Request from the Sea People", 2,
     "You reached the Sea People's village and set about earning their trust."),
    ("Chapter 4", "Abandoned Cave", 3,
     "You explored an abandoned cave in search of the key to a frozen passage."),
    ("Chapter 5", "", 10,
     "You made it through the frozen passage toward the glacier, with pirates getting in the way."),
    ("Chapter 6", "", 8, ""),
    ("Chapter 7", "Broken Control Room", 2, ""),
]
TOTAL_MAIN = sum(c[2] for c in CHAPTERS)


# ===========================================================================
# Finding and reading saves
# ===========================================================================

def _local_low():
    return local_appdata().parent / "LocalLow"


def find_roots():
    """Every SteamSData/<id> folder (Windows, Mac, Proton), plus Xbox app copies."""
    bases = [_local_low() / "nexon" / "DAVE THE DIVER",
             mac_app_support() / "nexon" / "DAVE THE DIVER"]
    bases += [p / "AppData" / "LocalLow" / "nexon" / "DAVE THE DIVER" for p in proton_prefixes([STEAM_APP])]
    out = []
    for b in bases:
        for sub in ("SteamSData", ""):
            d = b / sub if sub else b
            try:
                for cand in [d] + [x for x in d.iterdir() if x.is_dir()]:
                    if slot_files(cand) and cand not in out:
                        out.append(cand)
            except OSError:
                continue
    try:
        out += [r for r in xgp.materialize(["davethediver", "mintrocket"], layout="flat", rename=_xbox_name)
                if slot_files(r)]
    except OSError:
        pass
    return out


def _xbox_name(container, name, head):
    """Xbox app saves have hex names: keep the ones that decode as a game save."""
    plain = bytes(b ^ XOR_KEY[i % 8] for i, b in enumerate(head[:20]))
    if plain.startswith(b'{"AchieveUserData"'):
        safe = "".join(ch for ch in (container or name or "slot") if ch.isalnum())[:16] or "slot"
        return f"GameSave_{safe}_GD.sav"
    return None


def slot_files(folder):
    try:
        return sorted(p for p in Path(folder).glob("GameSave_*_GD.sav") if p.is_file())
    except OSError:
        return []


def decode(path):
    data = Path(path).read_bytes()
    plain = bytes(b ^ XOR_KEY[i % 8] for i, b in enumerate(data))
    return json.loads(plain.decode("utf-8"))


def ticks(t):
    """.NET ticks (100 ns since year 1) to a datetime."""
    try:
        return datetime(1, 1, 1) + timedelta(microseconds=int(t) // 10)
    except (TypeError, ValueError, OverflowError):
        return None


def slot_id(path):
    return Path(path).name[len("GameSave_"):-len("_GD.sav")]


def state(path):
    j = decode(path)
    g, p = j.get("GameInfo", {}), j.get("PlayerInfo", {})
    missions = j.get("Mission", {}) or {}
    main_done = sorted(k for k, v in missions.items() if k.startswith("10010") and v.get("missionState") == 4)
    main_open = sorted(k for k, v in missions.items() if k.startswith("10010") and v.get("missionState") == 2)
    side_open = [k for k, v in missions.items()
                 if not k.startswith(("10010", "10019")) and v.get("missionState") == 2]
    side_done = [k for k, v in missions.items()
                 if not k.startswith(("10010", "10019")) and v.get("missionState") == 4]
    today = ticks(g.get("todayDate")) or DAY_ONE
    staff = []
    dave_guid = None
    for s in (j.get("Staff") or {}).values():
        raw = s.get("name", "")
        if raw == "Staff_Dave":
            dave_guid = s.get("guid")
            continue
        nm = raw.split("_")[-1] if raw.count("_") >= 2 else ""
        staff.append({"name": nm or "a staff member", "level": s.get("level", 1)})
    staff.sort(key=lambda s: -s["level"])
    sns = j.get("SNSInfo") or {}
    season = j.get("SeasonEvent") or {}
    nxt = season.get("reservedSeasonEvent") or {}
    try:
        nxt_day = datetime.fromisoformat(nxt.get("EventDate", "")[:19]) if nxt.get("ID") else None
    except ValueError:
        nxt_day = None
    board = [b for b in (j.get("MermanVillBoard") or []) if b.get("m_missionTid")]
    return {
        "slot": slot_id(path),
        "saved": ticks(j.get("LastUpdateTime")) or datetime.fromtimestamp(Path(path).stat().st_mtime),
        "playthrough": dave_guid,
        "day": (today - DAY_ONE).days + 1,
        "chapter": int((j.get("Chapter") or {}).get("currentChapter", 0) or 0),
        "main_done": main_done, "main_open": main_open,
        "missions": {k: {"state": v.get("missionState"), "task": v.get("taskID"), "now": v.get("nowCounts") or []}
                     for k, v in missions.items()},
        "side_open": side_open, "side_done": side_done,
        "gold": int(p.get("m_Gold", 0) or 0), "bei": int(p.get("m_Bei", 0) or 0),
        "flame": int(p.get("m_ChefFlame", 0) or 0),
        "depth": float(p.get("m_BestReachDepth", 0) or 0),
        "best_catch": int(p.get("m_BestCatchFish", 0) or 0),
        "dives": int(str(g.get("totalDivingCount", 0) or 0)),
        "night_dives": int(g.get("nightDivingCount", 0) or 0),
        "cooksta_rank": int(sns.get("m_Grade", 0) or 0),
        "followers": int(sns.get("m_Follow_Count", 0) or 0),
        "staff": staff,
        "recipes": len(j.get("UnlockRecipe") or {}),
        "served": len(j.get("ServedRecipe") or {}),
        "fish": len(j.get("CaughtFish") or {}),
        "next_event_day": (nxt_day - DAY_ONE).days + 1 if nxt_day else None,
        "village_requests": sum(1 for b in board if b.get("m_postState") not in (0, 6)),
        "version": j.get("BuildVersion", ""),
    }


def chapter_of(n_done):
    """Which chapter a count of finished main missions puts you in (by mission counts)."""
    total = 0
    for i, c in enumerate(CHAPTERS):
        total += c[2]
        if n_done < total:
            return i
    return len(CHAPTERS) - 1


_DATA = {"loaded": False, "data": None}


def game_data():
    """Mission names and chapter titles from the player's own install (cached), or None."""
    if not _DATA["loaded"]:
        _DATA["loaded"] = True
        try:
            _DATA["data"] = davedata.load()
        except Exception:
            _DATA["data"] = None
    return _DATA["data"]


def chapter_name(i):
    i = max(0, min(i, len(CHAPTERS) - 1))
    label, title, _, _ = CHAPTERS[i]
    d = game_data()
    if d:
        title = d.get("chapters", {}).get("Prologue" if i == 0 else str(i)) or title
    return f"{label}: {title}" if title else label


def mission_info(mid):
    """(name, mission record) from the game data, or (None, None). Hidden trackers have no name."""
    d = game_data()
    m = (d or {}).get("missions", {}).get(str(mid))
    if not m or not m.get("name") or m["name"].startswith("("):
        return None, None
    return m["name"], m


def mission_step(m, saved):
    """(step number, step count, text of the current step with counts, progress 0-1)."""
    steps = m.get("steps") or []
    idx = next((i for i, st in enumerate(steps) if st["id"] == saved.get("task")), 0)
    conds = steps[idx]["conds"] if steps else []
    now = saved.get("now") or []
    parts, left, got, need = [], [], 0, 0
    for j, c in enumerate(conds):
        n = now[j] if j < len(now) else 0
        t = max(1, int(c.get("target") or 1))
        got += min(n, t)
        need += t
        if c.get("text"):
            part = c["text"] + (f" ({min(n, t)}/{t})" if t > 1 else "")
            parts.append(part)
            if n < t:
                left.append(part)
    parts = left or parts
    frac = got / need if need else 0
    total = max(1, len(steps))
    return idx + 1, total, "; ".join(parts), (idx + frac) / total


def ago(when):
    days = (datetime.now() - when).days
    if days < 1:
        return "today"
    if days < 60:
        return f"{days} days ago"
    return f"about {round(days / 30.4)} months ago"


# ===========================================================================
# Recap
# ===========================================================================

def _states(root):
    out = []
    for f in slot_files(root):
        try:
            out.append(state(f))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
    return out


def list_profiles(root=None):
    r = Path(root) if root else (find_roots() or [None])[0]
    if not r:
        return []
    out = []
    for s in _states(r):
        out.append({"id": s["slot"],
                    "label": f"Slot {s['slot']}: {chapter_name(s['chapter'])}, day {s['day']}",
                    "sublabel": f"{s['gold']:,} gold, Cooksta rank {s['cooksta_rank']}, "
                                f"last saved {s['saved']:%d %b %Y} ({ago(s['saved'])})",
                    "last_played": s["saved"]})
    out.sort(key=lambda x: x["last_played"])
    if out:
        out[-1]["recent"] = True
    return out


def last_session(cur, all_states):
    """Compare with the newest other slot of the same playthrough from an earlier in-game day."""
    prev = [s for s in all_states if s["slot"] != cur["slot"] and s["playthrough"] == cur["playthrough"]
            and s["day"] < cur["day"] and s["saved"] <= cur["saved"]]
    if not prev:
        return None
    b = max(prev, key=lambda s: (s["day"], s["saved"]))
    L = []
    if cur["gold"] != b["gold"]:
        d = cur["gold"] - b["gold"]
        L.append(f"Gold: {b['gold']:,} to {cur['gold']:,} ({'+' if d > 0 else ''}{d:,})")
    if cur["followers"] > b["followers"]:
        L.append(f"Cooksta followers: {b['followers']:,} to {cur['followers']:,}")
    if cur["cooksta_rank"] > b["cooksta_rank"]:
        L.append(f"Cooksta rank went up to {cur['cooksta_rank']}")
    if len(cur["main_done"]) > len(b["main_done"]):
        n = len(cur["main_done"]) - len(b["main_done"])
        L.append(f"Finished {n} main mission{'s' if n != 1 else ''}")
    if cur["chapter"] > b["chapter"]:
        L.append(f"Started {chapter_name(cur['chapter'])}")
    new_main = set(cur["main_open"]) - set(b["main_open"]) - set(b["main_done"])
    for mid in sorted(new_main):
        nm, _ = mission_info(mid)
        L.append(f"Started the main mission {nm}" if nm else "Picked up the next main mission")
    for label, ids in (("Finished", set(cur["side_done"]) - set(b["side_done"])),
                       ("Picked up", set(cur["side_open"]) - set(b["side_open"]) - set(b["side_done"]))):
        names = [n for n in (mission_info(m)[0] for m in sorted(ids)) if n]
        if names:
            shown = ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
            L.append(f"{label}: {shown}")
        elif ids and not game_data():
            L.append(f"{label} {len(ids)} side mission{'s' if len(ids) != 1 else ''}")
    if cur["recipes"] > b["recipes"]:
        L.append(f"Unlocked {cur['recipes'] - b['recipes']} new recipes")
    if cur["fish"] > b["fish"]:
        L.append(f"Caught {cur['fish'] - b['fish']} new kinds of fish")
    if cur["dives"] > b["dives"]:
        L.append(f"Dived {cur['dives'] - b['dives']} times")
    if cur["depth"] > b["depth"] + 1:
        L.append(f"New depth record: {cur['depth']:.0f} m")
    lv = {s["name"]: s["level"] for s in b["staff"]}
    for s in cur["staff"]:
        if s["name"] in lv and s["level"] > lv[s["name"]]:
            L.append(f"{s['name']} reached level {s['level']} (was {lv[s['name']]})")
    return {"title": f"Your last session (day {b['day']} to day {cur['day']})", "lines": L}


def build_recap(profile_id=None, spoilers=False, side=True, root=None, at=None):
    r = Path(root) if root else (find_roots() or [None])[0]
    states = _states(r) if r else []
    if not states:
        raise ValueError(f"No Dave the Diver saves found in {r}")
    st = next((s for s in states if s["slot"] == profile_id), None) or max(states, key=lambda s: s["saved"])

    ch = st["chapter"] if 0 <= st["chapter"] < len(CHAPTERS) else chapter_of(len(st["main_done"]))
    done = len(st["main_done"])

    # --- where you are
    where = [f"In-game day {st['day']}"]
    for mid in st["main_open"]:
        nm, m = mission_info(mid)
        if nm:
            k, n, text, _ = mission_step(m, st["missions"][mid])
            where.append(f"Main mission: {nm}" + (f" (step {k} of {n})" if n > 1 else ""))
            if text:
                where.append(f"Next step: {text}")
        else:
            where.append(f"Main mission {done + 1} of about {TOTAL_MAIN} is open")
    where.append(f"{st['gold']:,} gold, {st['bei']:,} Bei, {st['flame']} Artisan's Flame")
    if st["next_event_day"] and st["next_event_day"] >= st["day"]:
        gap = st["next_event_day"] - st["day"]
        when = "today" if gap == 0 else "tomorrow" if gap == 1 else f"in {gap} days"
        where.append(f"A seasonal event is on the calendar for day {st['next_event_day']} ({when}).")

    # --- who you are: Dave and Bancho Sushi
    who = [f"Cooksta rank {st['cooksta_rank']}, {st['followers']:,} followers",
           f"{st['recipes']} recipes unlocked, {st['served']} served at Bancho Sushi",
           f"{st['dives']} dives ({st['night_dives']} at night), deepest {st['depth']:.0f} m, "
           f"best haul {st['best_catch']} fish in one dive",
           f"{st['fish']} kinds of fish caught so far"]
    party = [{"name": s["name"], "level": s["level"], "note": ""} for s in st["staff"]]

    # --- story so far
    items = []
    for i, (label, _, _, text) in enumerate(CHAPTERS[:ch]):
        if text:
            title = chapter_name(i).split(": ", 1)[-1]
            items.append({"group": label, "title": title, "text": text})
    now = f"{chapter_name(ch)}. You're in the middle of this one, so no summary."

    # --- side missions: counted, since their names aren't in the save
    sq, notes = None, []
    if side and game_data():
        open_q, done_names = [], []
        for mid in st["side_open"]:
            nm, m = mission_info(mid)
            if not nm or m.get("dlc"):
                continue
            k, n, text, prog = mission_step(m, st["missions"][mid])
            kind = ("Ocean lab research" if m.get("type") == "OceanLab"
                    else "Sea People village request" if m.get("start") == "Board" else "Side mission")
            q = {"name": nm, "detail": f"{kind}. Next: {text}" if text else kind,
                 "progress": prog if prog > 0 else None, "why": [],
                 "links": guide_links(NAME, nm, "mission")[-2:]}
            cur = {}
            for typ, amount in m.get("rewards", []):
                if typ == "Gold":
                    cur = {"value": 1 if amount >= 1000 else 0, "reward": f"pays {amount:,} gold"}
                elif typ == "Bei":
                    cur = {"value": 1 if amount >= 75 else 0, "reward": f"pays {amount} Bei"}
                elif typ in ("Charm", "EquipmentItem"):
                    cur = {"value": 1, "reward": "rewards new gear"}
                elif typ == "CookRecipe":
                    cur = {"value": 1, "reward": "unlocks a recipe"}
                elif typ == "ResearchPoint" and not cur:
                    q["why"].append(f"{amount} research points")
            if m.get("fail") == "WeatherChanged":
                q["urgent"] = "fails if the weather changes first"
            if cur and not cur.get("value"):
                q["why"].append(cur.pop("reward"))
            open_q.append(score_quest(q, cur))
        for mid in st["side_done"]:
            nm, m = mission_info(mid)
            if nm and not m.get("dlc"):
                done_names.append(nm)
        sq = {"open": rank_quests(open_q), "done": [], "done_count": len(done_names),
              "note": f"{len(done_names)} side missions done so far."}
    elif side:
        line = f"Side missions: {len(st['side_open'])} in progress, {len(st['side_done'])} done"
        if st["village_requests"]:
            line += (f", including {st['village_requests']} Sea People village "
                     f"request{'s' if st['village_requests'] != 1 else ''}")
        where.append(line)
        notes.append("Side missions are counted, not named: Save Recap reads their names from your "
                     "Dave the Diver install, and couldn't find it on this PC.")

    topic = next((n for n in (mission_info(m)[0] for m in st["main_open"]) if n), None) or chapter_name(ch)
    guides = [{"label": f"{topic}: " + l["label"], "url": l["url"]} for l in guide_links(NAME, topic)[-2:]]
    guides.append({"label": "Fish and where to find them",
                   "url": guide_links(NAME, "fish locations", "guide")[0]["url"]})

    return {
        "game": NAME, "key": KEY, "spoilers": spoilers,
        "profile": f"Slot {st['slot']}: {chapter_name(ch)}, day {st['day']}",
        "header": {"last_played": f"{st['saved']:%Y-%m-%d %H:%M}", "time_away": ago(st["saved"]),
                   "playtime": None},
        "screenshot": None,
        "where": {"headline": chapter_name(ch), "lines": where,
                  "progress": (done, TOTAL_MAIN, "main missions behind you (rough count)")},
        "who": {"lines": who, "party": party, "party_title": "Your crew at Bancho Sushi"},
        "last_session": last_session(st, states),
        "story": {"items": items, "now": now, "notes": []},
        "choices": {"title": "", "items": []},
        "side_quests": sq,
        "guides": guides,
        "notes": notes,
    }


# ===========================================================================
# CLI
# ===========================================================================

def run(args):
    root = args.root or (str(Path(args.save).parent) if args.save else None)
    profs = list_profiles(root)
    if not profs:
        sys.exit("Couldn't find Dave the Diver saves. Pass --root with your SteamSData\\<id> folder.")
    if args.characters or args.list:
        for i, p in enumerate(profs, 1):
            print(f"{i}. {p['label']}\n   {p['sublabel']}\n   ID: {p['id']}\n")
        return
    pid = None
    if args.save:
        pid = slot_id(args.save)
    elif args.character:
        c = args.character
        pid = profs[int(c) - 1]["id"] if c.isdigit() and 1 <= int(c) <= len(profs) else c
    if args.dump:
        r = Path(root) if root else find_roots()[0]
        f = next((p for p in slot_files(r) if slot_id(p) == (pid or profs[-1]["id"])), None)
        for k, v in state(f).items():
            print(f"{k}: {str(v)[:300]}")
        return
    rec = build_recap(pid, args.spoilers, not args.no_side, root)
    if args.json:
        print(json.dumps(rec, indent=2, default=str))
        return
    print(render_text(rec))
