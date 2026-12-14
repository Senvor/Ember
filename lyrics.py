"""Song lyrics: synced (karaoke) lines from LRCLIB first, then the plain lyrics
YouTube Music shows. Results are cached on disk so a song's lyrics are only
looked up once, and still show without internet afterwards.

get(track, ytm) returns a dict:
    {"synced": True/False, "lines": [[seconds, "text"], ...],
     "plain": "all the text", "source": "LRCLIB" / "YouTube Music" / ""}
"""
import json
import os
import re
import urllib.parse
import urllib.request

import storage

LRCLIB = "https://lrclib.net/api"
_UA = "Ember (https://github.com/Senvor/Ember)"
_DIR = os.path.join(storage.DATA, "lyrics")
_LRC = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
_NOISE = re.compile(r"\s*[\(\[](?:official|lyric|lyrics|audio|video|visualizer|music video|"
                    r"full song|hd|4k|remaster(?:ed)?|explicit)[^\)\]]*[\)\]]", re.I)


def _seconds(duration):
    """"3:45" or 225 -> 225."""
    if isinstance(duration, (int, float)):
        return int(duration)
    total = 0
    for part in str(duration or "").split(":"):
        if not part.strip().isdigit():
            return 0
        total = total * 60 + int(part)
    return total


def clean_title(title):
    t = _NOISE.sub("", title or "")
    t = re.split(r"\s+[\(\[]?(?:feat\.?|ft\.?|featuring)\s", t, flags=re.I)[0]
    t = t.split(" | ")[0]
    return t.strip(" -") or (title or "")


def first_artist(artist):
    return re.split(r",| & | x | feat\.? ", artist or "", flags=re.I)[0].strip()


def parse_lrc(text):
    """LRC text -> [[seconds, line], ...] sorted by time."""
    out = []
    for raw in (text or "").splitlines():
        stamps = _LRC.findall(raw)
        if not stamps:
            continue
        words = _LRC.sub("", raw).strip()
        for m, s in stamps:
            out.append([round(int(m) * 60 + float(s), 2), words])
    out.sort(key=lambda x: x[0])
    return out


def _get_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _from_hit(hit):
    synced = parse_lrc(hit.get("syncedLyrics") or "")
    plain = hit.get("plainLyrics") or ""
    if synced:
        return {"synced": True, "lines": synced,
                "plain": plain or "\n".join(t for _, t in synced), "source": "LRCLIB"}
    if plain.strip():
        return {"synced": False, "lines": [[0, l] for l in plain.splitlines()],
                "plain": plain, "source": "LRCLIB"}
    return None


def lrclib(title, artist, duration=0):
    """Best LRCLIB match, preferring synced lyrics close to the song's length."""
    name, who = clean_title(title), first_artist(artist)
    secs = _seconds(duration)
    q = {"track_name": name, "artist_name": who}
    if secs:
        try:
            hit = _get_json(f"{LRCLIB}/get?" + urllib.parse.urlencode(dict(q, duration=secs)))
            got = _from_hit(hit)
            if got and got["synced"]:
                return got
        except Exception:
            pass
    best, plain = None, None
    for query in (q, {"q": f"{who} {name}"}):
        try:
            hits = _get_json(f"{LRCLIB}/search?" + urllib.parse.urlencode(query)) or []
        except Exception:
            continue
        if secs:
            hits = [h for h in hits if abs((h.get("duration") or 0) - secs) <= 8] or hits[:0]
        for h in hits:
            got = _from_hit(h)
            if got and got["synced"]:
                return got
            if got and not plain:
                plain = got
        if best or plain:
            break
    return best or plain


def youtube(ytm, video_id):
    """YouTube Music's own lyrics: synced when it has timings, else plain text."""
    if not ytm or not video_id:
        return None
    try:
        with ytm._lock:
            wp = ytm.api.get_watch_playlist(videoId=video_id, limit=1)
        browse = wp.get("lyrics")
        if not browse:
            return None
        with ytm._lock:
            try:
                res = ytm.api.get_lyrics(browse, timestamps=True)
            except TypeError:  # older ytmusicapi
                res = ytm.api.get_lyrics(browse)
    except Exception:
        return None
    if not res:
        return None
    body = res.get("lyrics")
    if isinstance(body, list) and body:  # timed lines
        lines = []
        for ln in body:
            text = getattr(ln, "text", None) if not isinstance(ln, dict) else ln.get("text")
            start = getattr(ln, "start_time", None) if not isinstance(ln, dict) else ln.get("start_time")
            if text is not None and start is not None:
                lines.append([round(start / 1000.0, 2), text])
        if lines:
            return {"synced": True, "lines": lines,
                    "plain": "\n".join(t for _, t in lines), "source": "YouTube Music"}
        return None
    if isinstance(body, str) and body.strip():
        return {"synced": False, "lines": [[0, l] for l in body.splitlines()],
                "plain": body, "source": "YouTube Music"}
    return None


def _cache_path(video_id):
    return os.path.join(_DIR, re.sub(r"[^A-Za-z0-9_-]", "_", video_id) + ".json")


def cached(video_id):
    try:
        with open(_cache_path(video_id), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def get(track, ytm=None):
    """Lyrics for a track dict (id, title, artist, duration). Never raises."""
    vid = track.get("id") or ""
    hit = cached(vid) if vid else None
    if hit is not None:
        return hit
    res = None
    try:
        res = lrclib(track.get("title", ""), track.get("artist", ""), track.get("duration", ""))
    except Exception:
        res = None
    if not res or not res.get("synced"):
        yt = youtube(ytm, vid)
        if yt and (yt.get("synced") or not res):
            res = yt
    res = res or {"synced": False, "lines": [], "plain": "", "source": ""}
    if vid and res["lines"]:  # don't cache a miss: maybe no internet right now
        try:
            os.makedirs(_DIR, exist_ok=True)
            storage._save(_cache_path(vid), res)
        except OSError:
            pass
    return res


def line_at(lines, seconds):
    """Index of the line being sung at `seconds` (-1 before the first)."""
    lo, hi, ans = 0, len(lines) - 1, -1
    while lo <= hi:
        mid = (lo + hi) // 2
        if lines[mid][0] <= seconds:
            ans, lo = mid, mid + 1
        else:
            hi = mid - 1
    return ans
