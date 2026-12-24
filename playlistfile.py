"""Playlists in a file, to back them up or move them between a PC and a phone.

One JSON file holds any number of playlists. The Android app reads and writes the
same format (data/PlaylistFile.kt). Songs are kept as YouTube Music ids with their
title, artist, length and cover link; no audio is in the file.
"""
import json
import re

VERSION = 1
MAX_BYTES = 30 * 1024 * 1024
FIELDS = ("id", "title", "artist", "duration", "thumb", "artist_id")
_ID = re.compile(r"[A-Za-z0-9_-]{6,20}")


def dumps(playlists):
    """{name: [track]} -> the text of the file."""
    return json.dumps({"app": "Ember", "kind": "playlists", "version": VERSION, "playlists": [
        {"name": name, "tracks": [{k: t.get(k) or "" for k in FIELDS} for t in tracks]}
        for name, tracks in playlists.items()]}, ensure_ascii=False, indent=1)


def _track(t):
    """A clean track dict, or None. The file may come from anyone, so only what a song
    needs is kept, and a cover only when it is a web link."""
    if not isinstance(t, dict) or not _ID.fullmatch(str(t.get("id") or "")):
        return None
    out = {k: str(t.get(k) or "")[:500] for k in FIELDS}
    if not out["thumb"].startswith("https://"):
        out["thumb"] = ""
    out["title"] = out["title"] or "Unknown"
    out["artist"] = out["artist"] or "Unknown"
    return out


def loads(text):
    """The text of a file -> [(name, [track])]. Raises ValueError when it isn't one."""
    try:
        data = json.loads(text)
        if data["app"] != "Ember" or data["kind"] != "playlists":
            raise ValueError
        items = data["playlists"]
        newer = int(data["version"]) > VERSION
    except (ValueError, KeyError, TypeError):
        raise ValueError("That isn't an Ember playlists file") from None
    if newer:
        raise ValueError("This file is from a newer Ember. Update Ember first")
    out = []
    for p in items if isinstance(items, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get("tracks"), list):
            continue
        tracks = [t for t in map(_track, p["tracks"]) if t]
        if tracks:
            out.append((str(p.get("name") or "").strip()[:200] or "Playlist", tracks))
    if not out:
        raise ValueError("There are no playlists in that file")
    return out


def merge(have, new):
    """`have` plus the new playlists, as (playlists, how many were added). Nothing you
    have is changed: one you already have is skipped, and a different one with the
    same name comes in as "Name (2)"."""
    out, added = dict(have), 0

    def ids(tracks):
        return [t.get("id") for t in tracks]
    for name, tracks in new:
        n, k = name, 2
        while n in out and ids(out[n]) != ids(tracks):
            n, k = f"{name} ({k})", k + 1
        if n not in out:
            out[n] = tracks
            added += 1
    return out, added


def write(path, playlists):
    text = dumps(playlists)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read(path):
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("That file is too big to be an Ember playlists file")
    try:
        return loads(raw.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise ValueError("That isn't an Ember playlists file") from None
