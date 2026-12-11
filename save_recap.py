#!/usr/bin/env python3
"""
save_recap.py -- "Previously on..." recaps for big games, read from your save files.

Supported:
    Cyberpunk 2077               (--game cyberpunk)
    Clair Obscur: Expedition 33  (--game e33)
    Stardew Valley               (--game stardew)
    Dave the Diver               (--game dave)
    Grand Theft Auto V           (--game gta5, Legacy and Enhanced)
    Baldur's Gate 3              (--game bg3)

Usage:
    python save_recap.py                     # opens the Save Recap app
    python save_recap.py --game cyberpunk    # text version in the terminal
    python save_recap.py --game e33 --dump   # show every field read from a Clair Obscur save
    python save_recap.py --help              # all options

No third-party packages required (Python 3.8+).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from games import cyberpunk, clair_obscur, stardew, gta5, bg3, dave  # noqa: E402

GAMES = [cyberpunk, clair_obscur, stardew, gta5, bg3, dave]
ALIASES = {"cyberpunk": cyberpunk, "cp2077": cyberpunk, "cp": cyberpunk,
           "e33": clair_obscur, "clair": clair_obscur, "clairobscur": clair_obscur,
           "expedition33": clair_obscur, "stardew": stardew, "stardewvalley": stardew, "sdv": stardew,
           "dave": dave, "davethediver": dave, "dtd": dave,
           "gta5": gta5, "gtav": gta5, "gta": gta5, "grandtheftautov": gta5,
           "bg3": bg3, "baldursgate3": bg3, "baldur'sgate3": bg3}


def pick_game(name=None):
    if name:
        g = ALIASES.get(name.lower().replace(" ", "").replace("-", ""))
        if not g:
            sys.exit(f'Unknown game "{name}". Use: cyberpunk, e33, stardew, gta5, bg3 or dave.')
        return g
    found = [g for g in GAMES if g.find_roots()]
    if not found:
        sys.exit("Didn't find saves for any supported game. Use --game and --root to point at them.")
    if len(found) == 1 or not sys.stdin.isatty():
        return found[0]
    print("Which game?\n")
    for i, g in enumerate(found, 1):
        print(f"  {i}. {g.NAME}")
    while True:
        ans = input(f"\n[1-{len(found)}]: ").strip()
        if ans.isdigit() and 1 <= int(ans) <= len(found):
            print()
            return found[int(ans) - 1]
        print("  Please type one of the numbers above.")


def main():
    if len(sys.argv) == 1:                 # no options: open the desktop app
        try:
            import app
        except ImportError as e:           # Python without tkinter: fall back to text
            print(f"(Couldn't open the app window: {e}. Showing the text version instead.)\n")
        else:
            app.main()
            return
    ap = argparse.ArgumentParser(description="Save-file recaps for big games")
    ap.add_argument("--game", help="cyberpunk, e33, stardew, gta5, bg3 or dave (default: ask, or the only one found)")
    ap.add_argument("--save", help="one save folder (Cyberpunk) or .sav file (Clair Obscur)")
    ap.add_argument("--root", help="folder that holds all the saves")
    ap.add_argument("--characters", action="store_true", help="list characters / save slots")
    ap.add_argument("--character", metavar="N", help="pick a character (Cyberpunk) or slot (Clair Obscur)")
    ap.add_argument("--list", action="store_true", help="list saves")
    ap.add_argument("--dump", action="store_true", help="print every raw field read from the save")
    ap.add_argument("--json", action="store_true", help="print the extracted facts as JSON")
    ap.add_argument("--spoilers", action="store_true", help="name the twists in the story recap")
    ap.add_argument("--no-side", action="store_true", help="leave out side quests")
    ap.add_argument("--at", metavar="QUEST", help='Cyberpunk: set story position, e.g. --at "Ghost Town"')
    ap.add_argument("--story-list", action="store_true", help="Cyberpunk: list main-story quest names")
    ap.add_argument("--llm", action="store_true", help="Cyberpunk: add a narrative recap via Claude")
    args = ap.parse_args()

    if args.story_list and not args.game:
        args.game = "cyberpunk"
    pick_game(args.game).run(args)


if __name__ == "__main__":
    main()
