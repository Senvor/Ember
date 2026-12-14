"""YouTube Music access: search, related songs, and stream URLs.

ytmusicapi handles search/metadata. yt-dlp only resolves the direct audio URL.
Everything here is blocking, so call it from a worker thread (see ui.run_bg).
"""
import os
import sys
import shutil
import time
import threading

from ytmusicapi import YTMusic
import yt_dlp

_STREAM_TTL = 5 * 60 * 60  # googlevideo URLs live ~6h; refresh a bit earlier


def _js_runtimes():
    """YouTube now needs a JavaScript runtime to unlock audio URLs.

    Use Deno or Node if they're installed, otherwise the tiny QuickJS
    (qjs.exe) that ships inside Ember.exe.
    """
    rt = {}
    for name in ("deno", "node", "bun"):
        path = shutil.which(name)
        if path:
            rt[name] = {"path": path}
    dirs = [os.path.dirname(os.path.abspath(sys.argv[0]))]
    if hasattr(sys, "_MEIPASS"):
        dirs.insert(0, sys._MEIPASS)
    for d in dirs:
        for exe in ("qjs.exe", "qjs"):
            p = os.path.join(d, "bin", exe)
            if os.path.isfile(p):
                rt["quickjs"] = {"path": p}
                break
    return rt or None


class YTM:
    def __init__(self):
        self._api = None
        self._lock = threading.Lock()
        self._search_cache = {}
        self._stream_cache = {}  # videoId -> (url, expires_at)
        self._ydl_lock = threading.Lock()
        self._ydl = yt_dlp.YoutubeDL({
            "format": "bestaudio[ext=m4a]/bestaudio[acodec=opus]/bestaudio",
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
            "js_runtimes": _js_runtimes(),
        })

    @property
    def api(self):
        # Created lazily so the window shows instantly on a slow PC.
        if self._api is None:
            self._api = YTMusic()
        return self._api

    @staticmethod
    def _track(item):
        """Normalise a ytmusicapi result into a small dict."""
        people = item.get("artists") or []
        artists = ", ".join(a["name"] for a in people if a.get("name"))
        artist_id = next((a["id"] for a in people if a.get("id")), "")
        thumbs = item.get("thumbnails") or (item.get("thumbnail") or [])
        thumb = thumbs[0]["url"] if thumbs else ""  # smallest one, cheap to load
        return {
            "id": item.get("videoId"),
            "title": item.get("title") or "Unknown",
            "artist": artists or "Unknown",
            "duration": item.get("duration") or item.get("length") or "",
            "thumb": thumb,
            "artist_id": artist_id,
        }

    def search(self, query, limit=25):
        key = query.strip().lower()
        if key in self._search_cache:
            return self._search_cache[key]
        with self._lock:
            res = self.api.search(query, filter="songs", limit=limit)
        tracks = [self._track(r) for r in res if r.get("videoId")]
        self._search_cache[key] = tracks
        return tracks

    @staticmethod
    def _plist(item):
        """Normalise a playlist search hit into a small dict."""
        thumbs = item.get("thumbnails") or []
        pid = item.get("browseId") or item.get("playlistId") or ""
        if pid.startswith("VL"):
            pid = pid[2:]
        author = item.get("author")
        if isinstance(author, list):
            author = ", ".join(a.get("name", "") for a in author if a.get("name"))
        elif isinstance(author, dict):
            author = author.get("name", "")
        count = str(item.get("itemCount") or item.get("count") or "")
        return {
            "id": pid,
            "title": item.get("title") or "Untitled playlist",
            "author": author or "YouTube Music",
            "count": "".join(ch for ch in count if ch.isdigit()),
            "thumb": thumbs[-1]["url"] if thumbs else "",
        }

    def search_playlists(self, query, limit=20):
        """Playlists on YouTube Music that match the query: featured ones first,
        then playlists made by listeners."""
        key = "pl:" + query.strip().lower()
        if key in self._search_cache:
            return self._search_cache[key]
        out, seen = [], set()
        for flt in ("featured_playlists", "community_playlists"):
            try:
                with self._lock:
                    res = self.api.search(query, filter=flt, limit=limit)
            except Exception:
                continue
            for r in res:
                p = self._plist(r)
                if p["id"] and p["id"] not in seen:
                    seen.add(p["id"])
                    out.append(p)
        if not out:  # some regions only answer the plain filter
            with self._lock:
                res = self.api.search(query, filter="playlists", limit=limit)
            out = [p for p in map(self._plist, res) if p["id"]]
        self._search_cache[key] = out
        return out

    def playlist(self, playlist_id, limit=300):
        """Every playable song in a YouTube Music playlist."""
        with self._lock:
            p = self.api.get_playlist(playlist_id, limit=limit)
        tracks = [self._track(t) for t in p.get("tracks") or []
                  if t.get("videoId") and t.get("isAvailable", True) is not False]
        author = p.get("author")
        if isinstance(author, dict):
            author = author.get("name", "")
        elif isinstance(author, list):
            author = ", ".join(a.get("name", "") for a in author if a.get("name"))
        return {"id": playlist_id, "title": p.get("title") or "Playlist",
                "author": author or "YouTube Music", "tracks": tracks}

    def suggest(self, query, limit=8):
        """What YouTube Music suggests while someone is still typing."""
        key = query.strip().lower()
        if not key:
            return []
        cache = self.__dict__.setdefault("_suggest_cache", {})
        if key in cache:
            return cache[key]
        try:
            # No lock: suggestions must never wait behind a slow search.
            res = self.api.get_search_suggestions(query)
        except Exception:
            return []
        out = []
        for r in res or []:
            text = r if isinstance(r, str) else (r.get("text") if isinstance(r, dict) else None)
            if text and text not in out:
                out.append(text)
        out = out[:limit]
        cache[key] = out
        return out

    PICKS_URL = "https://raw.githubusercontent.com/Senvor/Ember/main/picks.json"

    def creator_picks(self):
        """Senvor's hand-picked shelf, read live from picks.json in the repo.

        Each entry is {"id": videoId} or {"q": "artist title"}. Returns
        (title, subtitle, tracks). Edit picks.json on main and every copy of
        Ember sees the new list next time it opens, no release needed.
        """
        import json as _json, urllib.request
        cached = self.__dict__.get("_picks")
        if cached and time.time() - cached[0] < 1800:
            return cached[1]
        req = urllib.request.Request(self.PICKS_URL, headers={"User-Agent": "Ember"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = _json.loads(r.read().decode("utf-8"))
        tracks = []
        for e in data.get("songs", []):
            try:
                if e.get("id"):
                    v = self.api.get_song(e["id"]).get("videoDetails", {})
                    thumbs = (v.get("thumbnail") or {}).get("thumbnails") or []
                    secs = int(v.get("lengthSeconds") or 0)
                    tracks.append({"id": v.get("videoId") or e["id"], "title": v.get("title") or "Unknown",
                                   "artist": v.get("author") or "Unknown",
                                   "duration": f"{secs // 60}:{secs % 60:02d}" if secs else "",
                                   "thumb": thumbs[0]["url"] if thumbs else "", "artist_id": v.get("channelId", "")})
                elif e.get("q"):
                    hit = self.search(e["q"], limit=5)
                    if hit:
                        tracks.append(hit[0])
            except Exception:
                continue
        out = (data.get("title") or "Creator's Picks", data.get("subtitle") or "", tracks)
        if tracks:
            self._picks = (time.time(), out)
        return out

    def related(self, video_id, limit=15):
        """Songs YouTube Music would play next after video_id."""
        with self._lock:
            wp = self.api.get_watch_playlist(videoId=video_id, limit=limit + 1)
        out = [self._track(t) for t in wp.get("tracks", []) if t.get("videoId")]
        return [t for t in out if t["id"] != video_id][:limit]

    def radio(self, video_id, limit=25):
        """A YouTube Music radio started from one song."""
        with self._lock:
            wp = self.api.get_watch_playlist(videoId=video_id, radio=True, limit=limit)
        return [self._track(t) for t in wp.get("tracks", []) if t.get("videoId")]

    def artist(self, artist_id):
        """An artist's top songs and the artists YouTube Music links to them."""
        with self._lock:
            a = self.api.get_artist(artist_id)
        songs = [self._track(s) for s in (a.get("songs") or {}).get("results", [])
                 if s.get("videoId")]
        for t in songs:  # featured songs can list someone else first
            t["artist_id"] = artist_id
        related = [(r["browseId"], r.get("title", "")) for r in
                   (a.get("related") or {}).get("results", []) if r.get("browseId")]
        return songs, related

    def trending_artists(self, country="GB"):
        with self._lock:
            charts = self.api.get_charts(country)
        arts = charts.get("artists") or []
        if isinstance(arts, dict):
            arts = arts.get("items", [])
        return [a["browseId"] for a in arts if (a.get("browseId") or "").startswith("UC")]

    def has_stream(self, video_id):
        hit = self._stream_cache.get(video_id)
        return bool(hit and hit[1] > time.time())

    def stream_url(self, video_id, force=False):
        # One at a time: yt-dlp isn't thread safe, and if a prefetch is already
        # getting this song we just wait for it and reuse the result.
        with self._ydl_lock:
            hit = self._stream_cache.get(video_id)
            if hit and not force and hit[1] > time.time():
                return hit[0]
            info = self._ydl.extract_info(
                f"https://music.youtube.com/watch?v={video_id}", download=False)
        # mpv must send the same headers yt-dlp used, or YouTube answers 403
            hit = (info["url"], info.get("http_headers") or {})
            self._stream_cache[video_id] = (hit, time.time() + _STREAM_TTL)
            return hit

    def download(self, video_id, folder, progress=None):
        """Save a song's audio to folder and return the file path.

        Takes the audio exactly as YouTube sends it (m4a or webm), so no
        ffmpeg is needed and nothing is re-encoded.
        """
        def hook(d):
            if progress and d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                if total:
                    progress(d.get("downloaded_bytes", 0) / total)
        opts = {
            "format": "bestaudio[ext=m4a]/bestaudio[acodec=opus]/bestaudio",
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "outtmpl": os.path.join(folder, "%(title).80B [%(id)s].%(ext)s"),
            "windowsfilenames": True,
            "progress_hooks": [hook],
            "js_runtimes": _js_runtimes(),
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(
                f"https://music.youtube.com/watch?v={video_id}", download=True)
            path = info.get("requested_downloads", [{}])[0].get("filepath") \
                or ydl.prepare_filename(info)
        if not os.path.isfile(path):
            raise RuntimeError("Download finished but the file is missing")
        return path
