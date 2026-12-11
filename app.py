"""
Save Recap -- desktop app.

Scans for supported games, lets you pick a game and a character / save slot,
and shows the recap with checkboxes for spoilers and side quests.
Built on tkinter (included with Python on Windows), so nothing to install.

Start it by double-clicking "Save Recap.pyw", or:  python save_recap.py
"""

import json
import os
import sys
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, font as tkfont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from games import cyberpunk, clair_obscur, stardew, gta5, bg3, dave  # noqa: E402
from platform_paths import source_label  # noqa: E402

GAMES = [cyberpunk, clair_obscur, stardew, gta5, bg3, dave]
PROFILE_WORD = {"cyberpunk": "character", "e33": "save slot", "stardew": "farm", "gta5": "save", "bg3": "playthrough", "dave": "save slot"}
APP_TITLE = "Save Recap"

# ---------------------------------------------------------------------------
# Look
# ---------------------------------------------------------------------------

C = {
    "bg": "#14161b", "side": "#1b1e25", "card": "#1f232b", "line": "#2c313b",
    "text": "#e9e9ec", "muted": "#9aa1ad", "accent": "#e3b25a", "link": "#7fb4ff",
    "High": "#3fb27f", "Medium": "#d9a03f", "Low": "#5c6370", "select": "#2a3040",
}


def pick_font(root):
    families = set(tkfont.families(root))
    for f in ("Segoe UI", "SF Pro Text", ".AppleSystemUIFont", "Helvetica Neue", "Cantarell", "Noto Sans",
              "Ubuntu", "DejaVu Sans", "Arial"):
        if f in families:
            return f
    return "TkDefaultFont"


# ---------------------------------------------------------------------------
# Settings (remembered between runs)
# ---------------------------------------------------------------------------

def settings_path():
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "SaveRecap" / "settings.json"


def load_settings():
    try:
        return json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(s):
    try:
        p = settings_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(s, indent=2), encoding="utf-8")
    except OSError:
        pass


def detect_game(folder):
    """Which supported game does a folder the user picked belong to?"""
    folder = Path(folder)
    try:
        entries = list(folder.iterdir())
    except OSError:
        return None, None
    names = [e.name for e in entries]
    if any(n.upper().startswith("EXPEDITION_") and n.lower().endswith(".sav") for n in names):
        return clair_obscur, folder
    for e in entries:                                # Sandfall\...\SaveGames\<id>\
        try:
            if e.is_dir() and any(x.name.upper().startswith("EXPEDITION_") for x in e.iterdir() if x.is_file()):
                return clair_obscur, e
        except OSError:
            continue
    if dave.slot_files(folder):                      # Dave the Diver SteamSData\<id>
        return dave, folder
    for e in entries:                                # Dave the Diver SteamSData (one level up)
        if e.is_dir() and dave.slot_files(e):
            return dave, e
    if any(folder.glob("*/*.lsv")):                   # Baldur's Gate 3 ...\Savegames\Story
        return bg3, folder
    if any(folder.glob("*.lsv")):                     # one BG3 save folder
        return bg3, folder.parent
    if gta5.slots(folder):                            # Rockstar Games\GTA V(Enhanced)\Profiles\...
        return gta5, folder
    if (folder / "SaveGameInfo").is_file():          # picked one Stardew farm folder
        return stardew, folder.parent
    if any(e.is_dir() and (e / "SaveGameInfo").is_file() for e in entries):
        return stardew, folder
    if any(e.is_dir() and any(e.glob("metadata*.json")) for e in entries):
        return cyberpunk, folder
    if any(folder.glob("metadata*.json")):           # picked a single save folder
        return cyberpunk, folder.parent
    return None, None


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------

class SaveRecapApp:
    def __init__(self, root):
        self.root = root
        self.settings = load_settings()
        self.sources = []          # [{"game": module, "root": Path, "profiles": [...]}]
        self.current = None        # selected source
        self.profile_ids = []
        self.link_count = 0
        self.image_ref = None
        self.embedded = []

        root.title(APP_TITLE)
        root.geometry("1180x780")
        root.minsize(900, 560)
        root.configure(bg=C["bg"])
        self.family = pick_font(root)
        self.f = lambda size=10, weight="normal": (self.family, size, weight)

        self.spoilers = tk.BooleanVar(value=bool(self.settings.get("spoilers", False)))
        self.show_side = tk.BooleanVar(value=bool(self.settings.get("side_quests", True)))

        self._style()
        self._build()
        self.scan()

    # ---- layout ---------------------------------------------------------

    def _style(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("Side.TFrame", background=C["side"])
        st.configure("Main.TFrame", background=C["bg"])
        st.configure("Side.TLabel", background=C["side"], foreground=C["text"], font=self.f(10))
        st.configure("Title.TLabel", background=C["side"], foreground=C["accent"], font=self.f(18, "bold"))
        st.configure("Section.TLabel", background=C["side"], foreground=C["muted"], font=self.f(8, "bold"))
        st.configure("Muted.TLabel", background=C["side"], foreground=C["muted"], font=self.f(9))
        st.configure("Side.TCheckbutton", background=C["side"], foreground=C["text"], font=self.f(10))
        st.map("Side.TCheckbutton", background=[("active", C["side"])])
        st.configure("Side.TButton", background=C["card"], foreground=C["text"], font=self.f(10),
                     borderwidth=0, padding=(10, 6))
        st.map("Side.TButton", background=[("active", C["select"])])
        st.configure("Game.TButton", background=C["side"], foreground=C["text"], font=self.f(11),
                     anchor="w", borderwidth=0, padding=(12, 9))
        st.map("Game.TButton", background=[("active", C["select"])])
        st.configure("GameOn.TButton", background=C["select"], foreground=C["accent"],
                     font=self.f(11, "bold"), anchor="w", borderwidth=0, padding=(12, 9))
        st.configure("TCombobox", fieldbackground=C["card"], background=C["card"],
                     foreground=C["text"], arrowcolor=C["text"])
        st.configure("Recap.Horizontal.TProgressbar", troughcolor=C["line"], background=C["accent"],
                     borderwidth=0, thickness=8)
        self.root.option_add("*TCombobox*Listbox.background", C["card"])
        self.root.option_add("*TCombobox*Listbox.foreground", C["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", C["select"])

    def _build(self):
        side = ttk.Frame(self.root, style="Side.TFrame", width=310)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        pad = {"padx": 18}

        ttk.Label(side, text=APP_TITLE, style="Title.TLabel").pack(anchor="w", pady=(20, 0), **pad)
        ttk.Label(side, text="Pick up where you left off", style="Muted.TLabel").pack(anchor="w", **pad)

        ttk.Label(side, text="GAMES", style="Section.TLabel").pack(anchor="w", pady=(22, 6), **pad)
        self.games_box = ttk.Frame(side, style="Side.TFrame")
        self.games_box.pack(fill="x", padx=8)

        ttk.Button(side, text="+  Add a save folder…", style="Side.TButton",
                   command=self.add_folder).pack(anchor="w", pady=(8, 0), **pad)

        ttk.Label(side, text="CHARACTER / SAVE SLOT", style="Section.TLabel").pack(anchor="w", pady=(22, 6), **pad)
        self.profile_box = ttk.Combobox(side, state="readonly", font=self.f(10))
        self.profile_box.pack(fill="x", **pad)
        self.profile_box.bind("<<ComboboxSelected>>", lambda e: self.show_recap())
        self.profile_sub = ttk.Label(side, text="", style="Muted.TLabel", wraplength=270, justify="left")
        self.profile_sub.pack(anchor="w", pady=(6, 0), **pad)

        ttk.Label(side, text="SHOW", style="Section.TLabel").pack(anchor="w", pady=(22, 6), **pad)
        ttk.Checkbutton(side, text="Spoilers (name the big twists)", variable=self.spoilers,
                        style="Side.TCheckbutton", command=self.options_changed).pack(anchor="w", **pad)
        ttk.Checkbutton(side, text="Side quests and suggestions", variable=self.show_side,
                        style="Side.TCheckbutton", command=self.options_changed).pack(anchor="w", pady=(4, 0), **pad)

        ttk.Button(side, text="↻  Rescan saves", style="Side.TButton",
                   command=self.scan).pack(anchor="w", pady=(22, 0), **pad)
        ttk.Label(side, text="Only reads your saves.\nIt never changes them.",
                  style="Muted.TLabel", justify="left").pack(side="bottom", anchor="w", pady=16, **pad)

        main = ttk.Frame(self.root, style="Main.TFrame")
        main.pack(side="left", fill="both", expand=True)

        head = tk.Frame(main, bg=C["bg"])
        head.pack(fill="x", padx=28, pady=(22, 6))
        self.h_title = tk.Label(head, text="", bg=C["bg"], fg=C["text"], font=self.f(20, "bold"), anchor="w")
        self.h_title.pack(fill="x")
        self.h_sub = tk.Label(head, text="", bg=C["bg"], fg=C["muted"], font=self.f(10), anchor="w")
        self.h_sub.pack(fill="x")

        body = tk.Frame(main, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=(28, 8), pady=(6, 16))
        self.text = tk.Text(body, bg=C["bg"], fg=C["text"], relief="flat", wrap="word",
                            font=self.f(11), padx=4, pady=4, borderwidth=0, highlightthickness=0,
                            cursor="arrow", spacing1=2, spacing3=2, insertwidth=0)
        sb = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self._tags()
        self.text.bind("<Key>", lambda e: "break" if e.keysym not in ("Up", "Down", "Prior", "Next") else None)

    def _tags(self):
        t = self.text
        t.tag_configure("h", font=self.f(13, "bold"), foreground=C["accent"], spacing1=16, spacing3=6)
        t.tag_configure("big", font=self.f(15, "bold"), foreground=C["text"], spacing3=4)
        t.tag_configure("body", font=self.f(11), foreground=C["text"], lmargin1=0, lmargin2=0)
        t.tag_configure("muted", font=self.f(10), foreground=C["muted"])
        t.tag_configure("bullet", font=self.f(11), foreground=C["text"], lmargin1=6, lmargin2=22, spacing3=3)
        t.tag_configure("group", font=self.f(10, "bold"), foreground=C["muted"], spacing1=8)
        t.tag_configure("bold", font=self.f(11, "bold"))
        t.tag_configure("now", font=self.f(11, "bold"), foreground=C["accent"], lmargin1=6, lmargin2=22, spacing1=6)
        t.tag_configure("indent", lmargin1=28, lmargin2=28)
        t.tag_configure("rule", font=self.f(4), foreground=C["line"])
        for lvl in ("High", "Medium", "Low"):
            t.tag_configure(f"roi_{lvl}", font=self.f(8, "bold"), foreground="#ffffff", background=C[lvl])
        t.tag_configure("warn", font=self.f(11, "bold"), foreground="#ff8a7a")

    # ---- data -----------------------------------------------------------

    def scan(self):
        found = []
        for g in GAMES:
            try:
                roots = g.find_roots()
            except OSError:
                roots = []
            for r in roots:
                label = getattr(g, "root_label", source_label)(r)
                found.append({"game": g, "root": Path(r), "where": label})
        for extra in self.settings.get("folders", []):
            g, r = detect_game(extra)
            if g and not any(s["game"] is g and s["root"] == r for s in found):
                found.append({"game": g, "root": r, "where": "added folder"})
        for s in found:
            try:
                s["profiles"] = s["game"].list_profiles(s["root"])
            except Exception as e:                      # keep the app alive on a bad save
                s["profiles"], s["error"] = [], str(e)
        self.sources = [s for s in found if s["profiles"] or s.get("error")]
        self._draw_games()
        if not self.sources:
            self.current = None
            self._empty("No saves found yet",
                        ["Supported: Cyberpunk 2077, Clair Obscur: Expedition 33, Stardew Valley, GTA V, Baldur's Gate 3 and Dave the Diver.",
                         "If your saves are somewhere unusual, click “Add a save folder…” and pick the "
                         "folder that holds them."])
            return
        last = self.settings.get("last_game")
        def newest(src):
            return max((p["last_played"].timestamp() for p in src["profiles"]), default=0.0)
        pick = next((s for s in self.sources if s["game"].KEY == last), None) or \
            max(self.sources, key=newest)
        self.select_source(pick)

    def _draw_games(self):
        for w in self.games_box.winfo_children():
            w.destroy()
        if not self.sources:
            ttk.Label(self.games_box, text="  None found", style="Muted.TLabel").pack(anchor="w", padx=10)
        for s in self.sources:
            n = len(s["profiles"])
            what = PROFILE_WORD.get(s["game"].KEY, "save")
            extra = f"  ·  {s['where']}" if s.get("where") else ""
            label = (f"{s['game'].NAME}\n{n} {what}{'s' if n != 1 else ''}{extra}" if n
                     else f"{s['game'].NAME}\ncouldn't read{extra}")
            b = ttk.Button(self.games_box, text=label, style="Game.TButton",
                           command=lambda s=s: self.select_source(s))
            b.pack(fill="x", pady=1)
            s["button"] = b

    def select_source(self, s):
        self.current = s
        for x in self.sources:
            if "button" in x:
                x["button"].configure(style="GameOn.TButton" if x is s else "Game.TButton")
        self.settings["last_game"] = s["game"].KEY
        save_settings(self.settings)
        profs = s["profiles"]
        self.profile_ids = [p["id"] for p in profs]
        self.profile_box["values"] = [p["label"] for p in profs]
        if profs:
            idx = next((i for i, p in enumerate(profs) if p.get("recent")), len(profs) - 1)
            self.profile_box.current(idx)
        else:
            self.profile_box.set("")
        self.show_recap()

    def options_changed(self):
        self.settings["spoilers"] = bool(self.spoilers.get())
        self.settings["side_quests"] = bool(self.show_side.get())
        save_settings(self.settings)
        self.show_recap()

    def add_folder(self):
        folder = filedialog.askdirectory(title="Pick the folder that holds your saves")
        if not folder:
            return
        g, r = detect_game(folder)
        if not g:
            self._empty("That folder doesn't look like a supported save folder",
                        ["For Cyberpunk 2077, pick “Saved Games\\CD Projekt Red\\Cyberpunk 2077”.",
                         "For Clair Obscur, pick “AppData\\Local\\Sandfall\\Saved\\SaveGames”.",
                         "For Stardew Valley, pick “AppData\\Roaming\\StardewValley\\Saves”.",
                         "For GTA V, pick “Documents\\Rockstar Games\\GTA V\\Profiles” (or “GTAV Enhanced”).",
                         "For Baldur's Gate 3, pick “AppData\\Local\\Larian Studios\\Baldur's Gate 3\\PlayerProfiles\\Public\\Savegames\\Story”.",
                         "For Dave the Diver, pick “AppData\\LocalLow\\nexon\\DAVE THE DIVER\\SteamSData”."])
            return
        folders = self.settings.setdefault("folders", [])
        if folder not in folders:
            folders.append(folder)
            save_settings(self.settings)
        self.scan()

    # ---- drawing the recap -------------------------------------------------

    def show_recap(self):
        s = self.current
        if not s:
            return
        if s.get("error") and not s["profiles"]:
            self._empty(f"Couldn't read {s['game'].NAME} saves", [s["error"]])
            return
        i = self.profile_box.current()
        pid = self.profile_ids[i] if 0 <= i < len(self.profile_ids) else None
        prof = s["profiles"][i] if 0 <= i < len(s["profiles"]) else None
        self.profile_sub.configure(text=prof["sublabel"] if prof else "")
        try:
            rec = s["game"].build_recap(pid, bool(self.spoilers.get()), bool(self.show_side.get()), s["root"])
        except Exception as e:
            self._empty(f"Couldn't build a recap for {s['game'].NAME}", [str(e)])
            return
        self.render(rec)

    def _clear(self):
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        for tag in t.tag_names():
            if tag.startswith("link"):
                t.tag_delete(tag)
        self.link_count = 0
        for w in self.embedded:
            w.destroy()
        self.embedded = []

    def _empty(self, title, lines):
        self.h_title.configure(text=title)
        self.h_sub.configure(text="")
        self._clear()
        for x in lines:
            self.text.insert("end", x + "\n\n", "body")
        self.text.configure(state="disabled")

    def _link(self, label, url):
        self.link_count += 1
        tag = f"link{self.link_count}"
        t = self.text
        t.tag_configure(tag, foreground=C["link"], underline=True, font=self.f(10))
        t.tag_bind(tag, "<Button-1>", lambda e, u=url: webbrowser.open(u))
        t.tag_bind(tag, "<Enter>", lambda e: t.configure(cursor="hand2"))
        t.tag_bind(tag, "<Leave>", lambda e: t.configure(cursor="arrow"))
        t.insert("end", label, tag)

    def _links(self, links, prefix=""):
        if not links:
            return
        self.text.insert("end", prefix, "muted")
        for j, l in enumerate(links):
            if j:
                self.text.insert("end", "  ·  ", "muted")
            self._link(l["label"], l["url"])

    def _rule(self):
        self.text.insert("end", "\n" + "─" * 80 + "\n", "rule")

    def render(self, r):
        t = self.text
        self._clear()
        h = r.get("header", {})
        self.h_title.configure(text=r["game"])
        bits = [r.get("profile", ""), f"last played {h.get('last_played')} ({h.get('time_away')})"]
        if h.get("playtime") and h["playtime"] not in bits[0]:
            bits.append(f"{h['playtime']} played")
        self.h_sub.configure(text="     ·     ".join(b for b in bits if b))

        # Where you are
        w = r.get("where") or {}
        t.insert("end", "WHERE YOU ARE\n", "h")
        t.insert("end", (w.get("headline") or "") + "\n", "big")
        if w.get("progress"):
            d, total, label = w["progress"]
            bar = ttk.Progressbar(t, style="Recap.Horizontal.TProgressbar", length=360,
                                  maximum=max(total, 1), value=d)
            self.embedded.append(bar)
            t.window_create("end", window=bar, padx=0, pady=6)
            t.insert("end", f"   {d} of {total} {label}\n", "muted")
        for x in w.get("lines", []):
            t.insert("end", x + "\n", "warn" if x.startswith("POINT OF NO RETURN") else "body")
        for n in r.get("notes", []):
            t.insert("end", n + "\n", "muted")

        # Last session
        ls = r.get("last_session")
        if ls:
            t.insert("end", ls["title"].upper() + "\n", "h")
            for x in ls["lines"]:
                t.insert("end", "•  " + x + "\n", "bullet")

        # Who
        who = r.get("who") or {}
        if who.get("party") or who.get("lines"):
            t.insert("end", (who.get("party_title") or "YOUR PARTY").upper() + "\n" if who.get("party") else "WHO YOU ARE\n", "h")
            for m in who.get("party", []):
                t.insert("end", "•  ", "bullet")
                t.insert("end", m["name"], ("bullet", "bold"))
                if m.get("level"):
                    t.insert("end", f"  level {m['level']}", ("bullet", "muted"))
                if m.get("note"):
                    t.insert("end", f"\n{m['note']}", ("bullet", "indent", "muted"))
                t.insert("end", "\n", "bullet")
            for x in who.get("lines", []):
                t.insert("end", x + "\n", "body")

        # Story
        st = r.get("story") or {}
        t.insert("end", "THE STORY SO FAR" + ("" if r.get("spoilers") else "   (twists kept vague)") + "\n", "h")
        group = None
        for it in st.get("items", []):
            if it.get("group") and it["group"] != group:
                group = it["group"]
                t.insert("end", group.upper() + "\n", "group")
            t.insert("end", "•  ", "bullet")
            t.insert("end", it["title"] + ". ", ("bullet", "bold"))
            t.insert("end", it["text"] + "\n", "bullet")
        if st.get("now"):
            t.insert("end", "▶  NOW: " + st["now"] + "\n", "now")
        for x in st.get("notes", []):
            t.insert("end", x + "\n", "muted")

        # Choices / moments
        ch = r.get("choices") or {}
        if ch.get("items"):
            t.insert("end", ch.get("title", "Choices").upper() + "\n", "h")
            for x in ch["items"]:
                t.insert("end", "•  " + x + "\n", "bullet")

        # Side quests
        sq = r.get("side_quests")
        if sq is not None:
            t.insert("end", "SIDE QUESTS\n", "h")
            open_q = sq.get("open", [])
            best = [q for q in open_q if q.get("roi") in ("High", "Medium")]
            if best:
                t.insert("end", "Worth doing next\n", "group")
                for q in best[:3]:
                    self._quest(q)
            rest = [q for q in open_q if q not in best[:3]]
            if rest:
                t.insert("end", ("Also in progress\n" if best else "In progress\n"), "group")
                for q in rest:
                    self._quest(q)
            if not open_q and not sq.get("note"):
                t.insert("end", "No side quests in progress.\n", "muted")
            if sq.get("done"):
                t.insert("end", "Done: " + ", ".join(sq["done"]) + "\n", "muted")
            if sq.get("note"):
                t.insert("end", sq["note"] + "\n", "muted")

        # Guides
        if r.get("guides"):
            t.insert("end", "GUIDES FOR WHERE YOU ARE\n", "h")
            t.insert("end", "Guides can contain spoilers.\n", "muted")
            by_topic = {}
            for g in r["guides"]:
                topic, _, kind = g["label"].rpartition(": ")
                by_topic.setdefault(topic or r["game"], []).append({"label": kind or g["label"], "url": g["url"]})
            for topic, links in by_topic.items():
                t.insert("end", topic + "   ", "bold")
                self._links(links)
                t.insert("end", "\n")

        # Cyberpunk keeps a screenshot with each save
        shot = r.get("screenshot")
        if shot and Path(shot).is_file():
            try:
                img = tk.PhotoImage(file=shot)
                factor = max(1, int(img.width() / 420))
                self.image_ref = img.subsample(factor, factor)
                t.insert("end", "LAST THING YOU SAW\n", "h")
                t.image_create("end", image=self.image_ref)
                t.insert("end", "\n")
            except tk.TclError:
                pass

        t.configure(state="disabled")
        t.yview_moveto(0)

    def _quest(self, q):
        t = self.text
        t.insert("end", f" {q['roi'].upper()} ", f"roi_{q['roi']}")
        t.insert("end", "  " + q["name"], ("body", "bold"))
        if q.get("progress") is not None:
            t.insert("end", f"   {int(q['progress'] * 100)}% done", "muted")
        t.insert("end", "\n")
        if q.get("detail"):
            t.insert("end", q["detail"] + "\n", ("muted", "indent"))
        if q.get("why"):
            t.insert("end", "Why: " + "; ".join(q["why"]) + "\n", ("muted", "indent"))
        if q.get("links"):
            start = t.index("end-1c")
            self._links(q["links"])
            t.tag_add("indent", start, "end-1c")
            t.insert("end", "\n")
        t.insert("end", "\n", "rule")


def main():
    if sys.platform == "win32":
        try:                                        # crisp text on high-DPI screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    # Window icon: next to the script, or inside the .exe's unpacked files.
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    ico, png = base / "icon.ico", base / "icon.png"
    try:
        if sys.platform == "win32" and ico.is_file():
            root.iconbitmap(default=str(ico))
        elif png.is_file():
            root._icon = tk.PhotoImage(file=str(png))         # keep a reference so it isn't freed
            root.iconphoto(True, root._icon)
    except tk.TclError:
        pass
    SaveRecapApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
