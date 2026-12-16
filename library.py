"""How the Library tab is arranged (desktop). Pure data in, rows out, so the
smoke test can check it without a window.

Like Spotify / YouTube Music: pinned collections first (Liked Songs, Downloaded),
then your playlists; filter chips for Playlists, Artists and Downloaded; one sort
control (Recent or A-Z). Downloaded shows downloaded playlists in their own list,
then the songs you downloaded one by one.

A row is a dict: kind ("liked", "saved", "queue", "pl", "ar", "head", "song"), key, title,
sub (the "type · count" line), glyph and tracks.
"""

PLAYLISTS, ARTISTS, DOWNLOADED = "playlists", "artists", "downloaded"
FILTERS = ((PLAYLISTS, "Playlists"), (ARTISTS, "Artists"), (DOWNLOADED, "Downloaded"))

LIKED_GLYPH, SAVED_GLYPH, PL_GLYPH, AR_GLYPH, DONE_GLYPH = "\u2665", "\u2913", "\u266b", "\u25c9", "\u2713"
QUEUE_GLYPH = "\u2261"


def songs(n):
    return "1 song" if n == 1 else f"{n} songs"


def primary_artist(artist):
    """The first credited artist: "A, B & C" -> "A"."""
    a = artist or ""
    for sep in (", ", " & ", " x ", " feat. ", " ft. "):
        a = a.split(sep)[0]
    return a.strip()


def _unique(tracks):
    seen, out = set(), []
    for t in tracks:
        if t.get("id") and t["id"] not in seen:
            seen.add(t["id"])
            out.append(t)
    return out


def _saved_sorted(saved, az):
    """Saved songs, newest first (insertion order breaks ties for old entries) or A-Z."""
    items = list(saved.values())
    if az:
        return sorted((e["track"] for e in items), key=lambda t: t.get("title", "").lower())
    order = {id(e): i for i, e in enumerate(items)}
    items.sort(key=lambda e: (e.get("added", 0), order[id(e)]), reverse=True)
    return [e["track"] for e in items]


def sorted_playlists(playlists, az):
    """(name, tracks) pairs. Recent = last saved first (dicts keep insertion order)."""
    pairs = list(playlists.items())
    return sorted(pairs, key=lambda p: p[0].lower()) if az else pairs[::-1]


def artists(liked, saved, playlists, az):
    """[(name, tracks)] across liked, downloaded and playlist songs."""
    pool = list(liked) + _saved_sorted(saved, False)
    for _, tracks in sorted_playlists(playlists, False):
        pool += tracks
    groups = {}
    for t in pool:
        a = primary_artist(t.get("artist", ""))
        if not a:
            continue
        g = groups.setdefault(a.lower(), {"name": a, "tracks": {}})
        g["tracks"].setdefault(t.get("id"), t)
    out = [(g["name"], list(g["tracks"].values())) for g in groups.values()]
    return sorted(out, key=lambda p: p[0].lower()) if az else out


def download_state(tracks, saved, marked, running):
    """(label, have, total) for a playlist's download control."""
    ids = [t["id"] for t in _unique(tracks)]
    have = sum(1 for i in ids if i in saved)
    total = len(ids)
    if running:
        return f"Downloading {have}/{total}", have, total
    if marked and total and have >= total:
        return "Downloaded", have, total
    if marked:
        return f"Download {total - have} more", have, total
    return "Download", have, total


def collection(key, playlists, liked, saved, az=False):
    """(title, type, tracks) for an open collection, or None if it's gone."""
    if key == "liked":
        return "Liked Songs", "Playlist", _unique(liked)
    if key.startswith("pl:"):
        name = key[3:]
        if name not in playlists:
            return None
        return name, "Playlist", list(playlists[name])
    if key.startswith("ar:"):
        name = key[3:].lower()
        for n, tracks in artists(liked, saved, playlists, False):
            if n.lower() == name:
                return n, "Artist", tracks
        return None
    return None


def rows(filt, playlists, liked, saved, offline, running=(), az=False, queue=None):
    """The rows of the Library list for a filter ("" = everything). With `queue`
    (the Up next list), "Up next" is pinned after Downloaded, like on Android."""
    out = []
    marked = [n for n in offline if n in playlists]

    def pl_row(name, tracks):
        label, have, total = download_state(tracks, saved, name in marked, name in running)
        sub = f"Playlist \u00b7 {songs(len(tracks))}"
        if name in running:
            sub += f" \u00b7 downloading {have}/{total}"
        elif name in marked:
            if have < total:   # a full download shows as the \u2713 in front instead
                sub += f" \u00b7 {have} of {total} downloaded"
        glyph = DONE_GLYPH if name in marked and have >= total else PL_GLYPH
        return {"kind": "pl", "key": "pl:" + name, "title": name, "sub": sub, "glyph": glyph,
                "tracks": list(tracks)}

    if filt == ARTISTS:
        for name, tracks in artists(liked, saved, playlists, az):
            out.append({"kind": "ar", "key": "ar:" + name, "title": name,
                        "sub": f"Artist \u00b7 {songs(len(tracks))}", "glyph": AR_GLYPH,
                        "tracks": tracks})
        return out

    if filt == DOWNLOADED:
        lists = [(n, t) for n, t in sorted_playlists(playlists, az) if n in marked]
        in_lists = {t["id"] for _, tr in lists for t in tr}
        if lists:
            out.append({"kind": "head", "key": "head:pl", "title": "PLAYLISTS", "sub": "",
                        "glyph": "", "tracks": []})
            out += [pl_row(n, t) for n, t in lists]
        singles = [t for t in _saved_sorted(saved, az) if t["id"] not in in_lists]
        if singles:
            out.append({"kind": "head", "key": "head:songs",
                        "title": "OTHER SONGS" if lists else "SONGS", "sub": "", "glyph": "",
                        "tracks": []})
            for t in singles:
                out.append({"kind": "song", "key": "song:" + t["id"], "title": t.get("title", ""),
                            "sub": t.get("artist", ""), "glyph": "", "tracks": singles,
                            "track": t, "dur": t.get("duration", "")})
        return out

    # Everything / Playlists: pinned first, whatever the sort.
    out.append({"kind": "liked", "key": "liked", "title": "Liked Songs",
                "sub": f"Playlist \u00b7 {songs(len(_unique(liked)))}",
                "glyph": LIKED_GLYPH, "tracks": _unique(liked)})
    if filt != PLAYLISTS:
        n = len(saved)
        extra = f" \u00b7 {len(marked)} playlist{'' if len(marked) == 1 else 's'}" if marked else ""
        out.append({"kind": "saved", "key": "saved", "title": "Downloaded",
                    "sub": f"{songs(n)}{extra}", "glyph": SAVED_GLYPH,
                    "tracks": _saved_sorted(saved, az)})
        if queue:
            out.append({"kind": "queue", "key": "queue", "title": "Up next",
                        "sub": f"Queue \u00b7 {songs(len(queue))}", "glyph": QUEUE_GLYPH,
                        "tracks": list(queue)})
    out += [pl_row(n, t) for n, t in sorted_playlists(playlists, az)]
    return out


def offline_playable(tracks, saved, online):
    """Offline, only downloaded songs can play."""
    return list(tracks) if online else [t for t in tracks if t["id"] in saved]
