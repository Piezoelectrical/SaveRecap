"""
recap_core.py -- shared pieces for every game module.

Each game builds a *recap*: a plain dict that both the desktop app and the
terminal print from, so they always show the same thing.

recap = {
  "game": "Cyberpunk 2077",
  "profile": "Corpo V (F), level 13",
  "header": {"last_played": "...", "time_away": "...", "playtime": "..."},
  "where": {"headline": str, "lines": [str], "progress": (done, total, label) | None},
  "who": {"lines": [str], "party": [{"name", "level", "note"}]},
  "last_session": {"title": str, "lines": [str]} | None,
  "story": {"items": [{"group", "title", "text"}], "now": str | None, "notes": [str]},
  "choices": {"title": str, "items": [str]},
  "side_quests": {"open": [quest], "done": [str], "note": str} | None,
  "guides": [{"label", "url"}],
  "notes": [str],
}
quest = {"name", "detail", "progress" (0-1 or None), "roi" ("High"/"Medium"/"Low"),
         "why": [str], "links": [{"label", "url"}]}
"""

from urllib.parse import quote_plus

# ---------------------------------------------------------------------------
# Guide links
# ---------------------------------------------------------------------------

FEXTRALIFE = {"Cyberpunk 2077": "https://cyberpunk2077.wiki.fextralife.com/"}


def guide_links(game, topic, kind="walkthrough"):
    """Wiki page (where the URL pattern is known) + a guide search + a video search."""
    links = []
    if game in FEXTRALIFE:
        links.append({"label": "Wiki", "url": FEXTRALIFE[game] + quote_plus(topic)})
    q = f"{game} {topic} {kind}"
    links.append({"label": "Guides", "url": "https://www.google.com/search?q=" + quote_plus(q)})
    links.append({"label": "Video", "url": "https://www.youtube.com/results?search_query=" + quote_plus(q)})
    return links


# ---------------------------------------------------------------------------
# Side-quest value ("ROI") scoring
# ---------------------------------------------------------------------------

def score_quest(q, curated=None):
    """
    Rough value-for-time score from what we can actually know:
      +2 / +1  curated reward note (hand-written per quest, when we have one)
      +1       already at least half done (finishing is cheap)
      +1       on your route (same area as where the main story is now)
      +1       quick (curated)
      -1       far away for now (curated or by area)
    Adds q["roi"] and q["why"].
    """
    why, score = list(q.get("why", [])), 0
    c = curated or {}
    if c.get("value"):
        score += c["value"]
        why.append(c.get("reward", "good reward"))
    if c.get("quick"):
        score += 1
        why.append("quick to finish")
    p = q.get("progress")
    if p is not None and p >= 0.5:
        score += 1
        why.append(f"{int(p * 100)}% done already")
    if q.get("nearby"):
        score += 1
        why.append("on your route")
    if q.get("urgent"):
        score += 1
        why.append(q["urgent"])
    if q.get("later"):
        score -= 1
        why.append(q["later"])
    if c.get("note"):
        why.append(c["note"])
    q["score"] = score
    q["roi"] = "High" if score >= 2 else "Medium" if score == 1 else "Low"
    q["why"] = why
    return q


def rank_quests(quests):
    return sorted(quests, key=lambda q: (-q.get("score", 0), q["name"]))


# ---------------------------------------------------------------------------
# Terminal output
# ---------------------------------------------------------------------------

def render_text(r):
    L = ["=" * 66, f"  {r['game'].upper()} -- PREVIOUSLY ON...", "=" * 66]
    h = r.get("header", {})
    if r.get("profile"):
        L.append(r["profile"])
    L.append(f"Last played: {h.get('last_played')} ({h.get('time_away')})"
             + (f"   Time played: {h['playtime']}" if h.get("playtime") else ""))
    for n in r.get("notes", []):
        L.append(f"  ({n})")
    L.append("")

    w = r.get("where") or {}
    L.append("WHERE YOU ARE")
    if w.get("headline"):
        L.append(f"  {w['headline']}")
    if w.get("progress"):
        d, t, label = w["progress"]
        bar = "#" * round(20 * d / t) + "-" * (20 - round(20 * d / t))
        L.append(f"  [{bar}] {d}/{t} {label}")
    L += [f"  {x}" for x in w.get("lines", [])]
    L.append("")

    who = r.get("who") or {}
    if who.get("lines") or who.get("party"):
        L.append("WHO YOU ARE")
        L += [f"  {x}" for x in who.get("lines", [])]
        for m in who.get("party", []):
            lvl = f" (level {m['level']})" if m.get("level") else ""
            L.append(f"  - {m['name']}{lvl}" + (f": {m['note']}" if m.get("note") else ""))
        L.append("")

    ls = r.get("last_session")
    if ls:
        L.append(ls["title"].upper())
        L += [f"  - {x}" for x in ls["lines"]]
        L.append("")

    st = r.get("story") or {}
    L.append("THE STORY SO FAR" + ("  [spoilers ON]" if r.get("spoilers") else "  [twists kept vague]"))
    group = None
    for it in st.get("items", []):
        if it.get("group") and it["group"] != group:
            group = it["group"]; L.append(f"  {group}")
        L.append(f"   - {it['title']}: {it['text']}")
    if st.get("now"):
        L.append(f"  > NOW: {st['now']}")
    L += [f"  {x}" for x in st.get("notes", [])]
    L.append("")

    ch = r.get("choices") or {}
    if ch.get("items"):
        L.append(ch.get("title", "CHOICES").upper())
        L += [f"  - {x}" for x in ch["items"]]
        L.append("")

    sq = r.get("side_quests")
    if sq is not None:
        L.append(f"SIDE QUESTS ({len(sq['open'])} in progress, {sq.get('done_count', len(sq['done']))} done)")
        for q in sq["open"]:
            pct = f" {int(q['progress'] * 100)}%" if q.get("progress") is not None else ""
            L.append(f"  [{q['roi']:>6}] {q['name']}{pct}" + (f" -- {q['detail']}" if q.get("detail") else ""))
            if q.get("why"):
                L.append(f"           why: {'; '.join(q['why'])}")
        if sq.get("done"):
            L.append(f"  Done: {', '.join(sq['done'])}")
        if sq.get("note"):
            L.append(f"  ({sq['note']})")
        L.append("")

    if r.get("guides"):
        L.append("GUIDES (may contain spoilers)")
        L += [f"  {g['label']}: {g['url']}" for g in r["guides"]]
    return "\n".join(L).rstrip()
