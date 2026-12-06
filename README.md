<div align="center">

<img src="icon.png" width="112" alt="Save Recap icon">

# Save Recap

**Pick up where you left off.**

A "previously on…" for your games, read straight from your save files.

![Windows](https://img.shields.io/badge/Windows-supported-1b1e25?style=flat-square&logo=windows&logoColor=e3b25a)
![macOS](https://img.shields.io/badge/macOS-supported-1b1e25?style=flat-square&logo=apple&logoColor=e3b25a)
![Linux](https://img.shields.io/badge/Linux%20%26%20Steam%20Deck-supported-1b1e25?style=flat-square&logo=linux&logoColor=e3b25a)
![Read-only](https://img.shields.io/badge/your%20saves-read--only-3fb27f?style=flat-square)
![Offline](https://img.shields.io/badge/runs-100%25%20offline-7fb4ff?style=flat-square)



https://github.com/user-attachments/assets/5194b132-d15d-4865-aa69-b07667ee749c



</div>

---

## Why

You haven't touched a game in months. You load your save and have no idea who that character is, why you're standing in this town, what you were trying to do, or how your build was meant to play.

**Save Recap reads your save and tells you, in seconds**, so you can jump back in instead of starting over. It's made for people whose gaming time comes in bursts: parents, busy schedules, anyone with a backlog of half-finished 60-hour games.

## What you get

| | |
|---|---|
| 📍 **Where you are** | The act, chapter or area, your current main quest and objective, and how far through the story you are |
| 📖 **The story so far** | A short summary up to your current point and no further. One **Spoilers** tick decides whether twists are named or kept vague |
| 🕹️ **Your last session** | What changed the last time you played: quests finished, levels gained, places reached |
| 🧙 **Your party** | Level, class and build, with a one-line reminder of how each one plays |
| ⚖️ **Choices you made** | Key decisions recorded in the save, where the game tracks them |
| ⭐ **Side quests worth doing next** | Quests in progress, ranked **High / Medium / Low** by value for your time: nearby, nearly done, or about to disappear |
| 🔗 **Guides** | Wiki and video walkthrough links for exactly where you are |

## Supported games

| Game | What it reads |
|---|---|
| **Baldur's Gate 3** | Act and area, party, full quest journal with real quest names, companion stories, co-op |
| **Cyberpunk 2077** | Story position, choices, side jobs, several characters, modded-save note |
| **Clair Obscur: Expedition 33** | Act and chapter, party levels, last session, side quests |
| **Stardew Valley** | Calendar, Community Center bundles, skills, friendships, your last in-game day |
| **Grand Theft Auto V** | Story position and completion %, Legacy and Enhanced editions |

Works with **Steam, Epic, GOG, the Rockstar Launcher and the Xbox app (Game Pass)**.

## Want your game added?

Open an [issue](../../issues/new) with the game's name and attach a save file (zip the save folder first). Saves from several points in the story help most, ideally one early and one late. Save Recap can only support games it has real saves to learn from.

## Download

Grab the latest version from **[Releases](../../releases/latest)**:

- **Windows:** `Save Recap.exe`. Windows may show a "protected your PC" warning the first time, because the app isn't signed. Click **More info → Run anyway**.
- **Mac:** `Save-Recap-Mac.zip`. Unzip it, then right-click **Save Recap.app** and choose **Open** the first time.
- **Linux / Steam Deck:** `Save-Recap-Linux.tar.gz`. Extract it and run `save-recap`. `install_linux_shortcut.sh` adds it to your app menu.

Then pick a game, pick a character or save slot, and read your recap. It finds your saves on its own. If they're somewhere unusual, use **Add a save folder**.

## Safe and private

- 🔒 **Read-only.** It never changes your saves.
- 💻 **Runs entirely on your computer.** Nothing is uploaded, and no account is needed.
- 🎮 **No game text is shipped.** Baldur's Gate 3 quest names come from your own install.

## Good to know

- Recaps are only as detailed as each game's save file. GTA V, for example, only exposes the last mission and completion %.
- Story summaries stop at your current point. Guide links can contain spoilers.

<details>
<summary><b>Run from source or build it yourself</b></summary>

Needs Python 3.10 or newer, with no extra packages.

```bash
python save_recap.py                    # opens the app
python save_recap.py --game bg3 --list  # terminal version
```

To build: `build_exe.bat` (Windows), `build_mac.sh` (Mac) or `build_linux.sh` (Linux). Every push to this repository also builds all three automatically (see the Actions tab). `README.txt` has the technical details.

</details>
