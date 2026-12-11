SAVE RECAP v0.12.1 -- "Previously on..." for big games
=====================================================

Supported games
  - Cyberpunk 2077
  - Clair Obscur: Expedition 33
  - Stardew Valley
  - Grand Theft Auto V (Legacy and Enhanced)
  - Baldur's Gate 3
  - Dave the Diver

Store versions (PC)
  Steam, Epic, GOG, Rockstar Launcher: these share each game's normal save
    folder, including a Documents or Saved Games folder that was moved or is
    synced to OneDrive.
  Xbox app (PC Game Pass / Microsoft Store): saves are read from the Xbox
    app's own containers and shown as a separate entry ("Xbox app").
  Steam Deck / Linux (Proton): found automatically.
  Consoles (Xbox, PlayStation, Switch): their saves aren't on your PC, so
    they can't be read. Copy them to the PC first if the game allows it.

Dave the Diver note: each GameSave_NN_GD.sav is one save slot (JSON hidden
with a simple XOR). The recap shows your chapter, main-mission count, in-game
day, gold, Bei, Cooksta rank and followers, your Bancho Sushi staff, recipes,
fish and dive records, and what changed since your previous slot. Mission names,
current steps and rewards are read from your own Dave the Diver install the first
time (a few seconds) and cached in %APPDATA%\SaveRecap\dave_data.json; side
missions are then ranked by value for your time. Without the install, missions are
counted rather than named.

Baldur's Gate 3 note: the recap reads each save's summary (party, classes,
levels, area, play time, difficulty, co-op, mods) and its quest journal (active
and completed quests, current objectives, companion stories, quest progress
since your last session). Quest names and journal text are read from your own
BG3 install the first time and cached in %APPDATA%\SaveRecap\bg3_journal.json;
without the install, quests show cleaned-up internal names.

GTA V note: story saves are encrypted. The app reads only the save's title
(last mission + completion %), so it knows where you are in the story but not
your side activities or money.

Open the app
  Windows:  double-click "Save Recap.pyw"
  Mac:      double-click "Save Recap.command"
            (first time: right-click it -> Open, because it isn't from the App Store)
  Linux:    run ./save-recap.sh   (./install_linux_shortcut.sh adds it to your app menu)

  It finds which games you have saves for. Pick a game on the left, pick a
  character or save slot, and tick the boxes:
    - Spoilers           name the big story twists (off = kept vague)
    - Side quests        show side quests in progress, ranked by how worth it they are
  Links open walkthroughs for where you are (they can contain spoilers).
  "Add a save folder..." lets you point it at saves in an unusual place.

Python
  Windows / Mac: Python 3.8+ from python.org (it includes the window toolkit).
                 On a Mac, Homebrew's Python also needs:  brew install python-tk
  Linux:         most distributions need the toolkit package:
                   Debian/Ubuntu/Mint: sudo apt install python3-tk
                   Fedora:             sudo dnf install python3-tkinter
                   Arch:               sudo pacman -S tk
  The ready-made builds below include everything, no Python needed.

Ready-made builds (no Python needed)
  Windows:  double-click build_exe.bat           -> dist\Save Recap.exe
  Mac:      in Terminal, run ./build_mac.sh      -> dist/Save Recap.app
  Linux:    run ./build_linux.sh                 -> dist/save-recap
  Each has to be built on its own system. Or push this folder to GitHub: the
  included workflow builds all three automatically (Actions tab -> latest run
  -> Artifacts). Downloaded Mac builds aren't signed, so open them the first
  time with right-click -> Open. The Mac build is for Apple Silicon (M1 and newer).

Where it looks for saves on Mac and Linux
  Native games: Cyberpunk 2077, Baldur's Gate 3 and Dave the Diver on Mac, Stardew Valley on Mac/Linux.
  Windows games run through Steam's Proton (Linux, Steam Deck): found in every Steam
  library, including Flatpak and Snap installs of Steam.

Terminal version (optional)
  python save_recap.py --game cyberpunk     (or --game e33, stardew, gta5, bg3)
  Other options: --spoilers, --no-side, --characters, --character 2, --dump, --help

Files
  Save Recap.pyw         double-click to open the app (Windows)
  Save Recap.command     double-click to open the app (Mac)
  save-recap.sh          open the app (Linux); install_linux_shortcut.sh adds a menu entry
  build_mac.sh, build_linux.sh   ready-made builds for Mac and Linux
  build_exe.bat          builds Save Recap.exe
  icon.ico/.icns/.png    the app icon (Windows/Mac/Linux)
  app.py                 the app window
  save_recap.py          terminal version / starts the app with no options
  recap_core.py          shared recap format, side-quest ranking, guide links
  gvas.py                reader for Unreal Engine save files (Clair Obscur)
  games\cyberpunk.py     Cyberpunk 2077
  games\clair_obscur.py  Clair Obscur: Expedition 33
  games\stardew.py       Stardew Valley
  games\gta5.py          Grand Theft Auto V
  platform_paths.py      where save folders live (moved folders, OneDrive, Proton)
  xgp.py                 reads Xbox app (Game Pass) save containers
  games\bg3.py           Baldur's Gate 3
  games\dave.py          Dave the Diver
  davedata.py, unityfs.py read mission names from your Dave the Diver install
  lspk.py, lsf.py        read Larian save packages and resources (BG3)
  bg3data.py, loca.py    read quest names/text from your BG3 install
  zstd_py.py             zstd/LZ4 decompression without extra installs
  bg3_sample.py, Make BG3 sample.bat
                         make a small BG3 sample to send to Claude

Needs Python 3.8+ from python.org (it includes the window toolkit, tkinter).
It only reads your saves; it never changes them.
