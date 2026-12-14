"""Import a public Spotify playlist (or album) without any Spotify account or key.

Spotify's embed page (open.spotify.com/embed/...) carries the track list as
JSON, so we read that, then find each song on YouTube Music. The embed page
lists up to about 100 songs.
"""
import html
import json
import re
import urllib.request

_ID = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z]{2}/)?(?:embed/)?|spotify:)"
                 r"(playlist|album)[/:]([A-Za-z0-9]{10,40})")
_DATA = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def parse_link(link):
    """("playlist" | "album", id) from a link or URI, or None."""
    m = _ID.search((link or "").strip())
    return (m.group(1), m.group(2)) if m else None


def fetch(link):
    """{"name": ..., "tracks": [{"title", "artist", "duration_ms"}]} for a public link."""
    got = parse_link(link)
    if not got:
        raise ValueError("That doesn't look like a Spotify playlist or album link")
    kind, sid = got
    req = urllib.request.Request(f"https://open.spotify.com/embed/{kind}/{sid}",
                                 headers={"User-Agent": _UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=15) as r:
        page = r.read().decode("utf-8", "replace")
    m = _DATA.search(page)
    if not m:
        raise RuntimeError("Spotify didn't share this playlist. Is it public?")
    data = json.loads(m.group(1))
    ent = (((data.get("props") or {}).get("pageProps") or {}).get("state") or {}) \
        .get("data", {}).get("entity") or {}
    tracks = []
    for t in ent.get("trackList") or []:
        title = (t.get("title") or "").strip()
        if not title:
            continue
        artist = html.unescape(t.get("subtitle") or "").replace("\u00a0", " ").strip()
        tracks.append({"title": title, "artist": artist,
                       "duration_ms": int(t.get("duration") or 0)})
    if not tracks:
        raise RuntimeError("No songs found in that Spotify link")
    return {"name": ent.get("name") or ent.get("title") or "Spotify playlist",
            "tracks": tracks}


def _secs(d):
    parts = [p for p in str(d or "").split(":") if p.strip().isdigit()]
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def match(ytm, song):
    """The YouTube Music song for one Spotify track, or None.

    Searches "title artist" and prefers a hit whose length is within a few
    seconds and whose artist matches."""
    title, artist = song.get("title", ""), song.get("artist", "")
    first = re.split(r",| & ", artist)[0].strip()
    want = int(song.get("duration_ms") or 0) // 1000
    try:
        hits = ytm.search(f"{title} {first}", limit=10)[:8]
    except Exception:
        return None
    if not hits:
        return None
    nt, na = _norm(re.split(r" [\(\[-]", title)[0]), _norm(first)

    def score(h):
        s = 0.0
        d = _secs(h.get("duration"))
        if want and d:
            gap = abs(d - want)
            s += 3 if gap <= 3 else 2 if gap <= 7 else 0.5 if gap <= 15 else -2
        if na and na in _norm(h.get("artist")):
            s += 2
        if nt and nt in _norm(h.get("title")):
            s += 2
        return s
    best = max(hits, key=score)
    return best if score(best) >= 2 else None
