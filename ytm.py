"""YouTube Music access: search, related songs, and stream URLs.

ytmusicapi handles search/metadata. yt-dlp only resolves the direct audio URL.
Everything here is blocking, so call it from a worker thread (see ui.run_bg).
"""
import os
import sys
import shutil
import time
import threading
from collections import OrderedDict

from ytmusicapi import YTMusic
import yt_dlp

_STREAM_TTL = 5 * 60 * 60  # googlevideo URLs live ~6h; refresh a bit earlier
_SEARCH_CAP = 300    # search / playlist-search answers kept in memory
_SUGGEST_CAP = 500   # typing suggestions kept in memory
_STREAM_CAP = 200    # stream links kept in memory (expired ones are dropped too)
_LOUD_CAP = 3000     # loudness values kept on disk


class LRU(OrderedDict):
    """A dict that keeps only its `cap` most recently used entries.

    Safe to share between threads: every read and write takes its lock, so a
    worker adding an entry can't break another one reading or trimming."""

    def __init__(self, cap):
        super().__init__()
        self.cap = cap
        self.lock = threading.RLock()

    def __getitem__(self, key):
        with self.lock:
            value = super().__getitem__(key)
            self.move_to_end(key)
            return value

    def get(self, key, default=None):
        with self.lock:
            if key not in self:
                return default
            return self[key]

    def __setitem__(self, key, value):
        with self.lock:
            super().__setitem__(key, value)
            self.move_to_end(key)
            while len(self) > self.cap:
                self.popitem(last=False)

    def pop(self, key, *default):
        with self.lock:
            return super().pop(key, *default)

    def clear(self):
        with self.lock:
            super().clear()

    def drop_expired(self, now=None):
        """For caches whose values are (value, expires_at): drop the dead ones."""
        now = time.time() if now is None else now
        with self.lock:
            for k in [k for k, v in super().items() if v[1] <= now]:
                super().pop(k, None)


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


def _with_js(opts):
    """Add js_runtimes only when one was found. New yt-dlp rejects None here,
    and leaving it out lets yt-dlp use its own default (e.g. on Android)."""
    rt = _js_runtimes()
    if rt:
        opts["js_runtimes"] = rt
    return opts


def art_url(track, size=544):
    """A cover of about `size` pixels for a track dict (its thumb is the smallest
    one, ~60 px). Same rules as Track.art() on Android."""
    import re
    t = (track or {}).get("thumb") or ""
    vid = (track or {}).get("id") or ""
    if "googleusercontent.com" in t or "ggpht.com" in t:
        big = re.sub(r"=w\d+-h\d+.*$", f"=w{size}-h{size}-l90-rj", t)
        return big if f"=w{size}" in big else f"{t}=w{size}-h{size}"
    if "ytimg.com" in t or not t:
        return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else t
    return t


class Cancelled(Exception):
    """The song was skipped while its stream lookup waited its turn."""


class YTM:
    def __init__(self):
        self._api = None
        self._api_lock = threading.Lock()
        self._lock = threading.Lock()
        self._search_cache = LRU(_SEARCH_CAP)
        self._suggest_cache = LRU(_SUGGEST_CAP)
        self._stream_cache = LRU(_STREAM_CAP)  # videoId -> ((url, headers), expires_at)
        self._loud = None  # videoId -> dB, loaded from disk on first use
        self._loud_lock = threading.Lock()
        self._ydl_lock = threading.Lock()
        self._ydl = yt_dlp.YoutubeDL(_with_js({
            "format": "bestaudio[acodec=opus]/bestaudio[ext=m4a]/bestaudio",
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
        }))

    @property
    def api(self):
        # Created lazily so the window shows instantly on a slow PC. Several
        # worker threads can ask at once, so only one of them builds it.
        if self._api is None:
            with self._api_lock:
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
        hit = self._search_cache.get(key)
        if hit is not None:
            return hit
        with self._lock:
            res = self.api.search(query, filter="songs", limit=limit)
        tracks = [self._track(r) for r in res if r.get("videoId")]
        if tracks:  # never remember an empty answer: it may just have been a bad moment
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

    def _yt_playlists(self, query, limit=15):
        """Public playlists from regular YouTube search. YouTube ranks these by
        popularity, so big label/fan playlists (T-Series, Zee Music...) come first."""
        from urllib.parse import quote_plus
        url = ("https://www.youtube.com/results?search_query=" + quote_plus(query)
               + "&sp=EgIQAw%253D%253D")  # filter: playlists
        opts = {"quiet": True, "no_warnings": True, "extract_flat": True,
                "skip_download": True, "playlistend": limit}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False) or {}
        except Exception:
            return []
        out = []
        for e in info.get("entries") or []:
            pid = e.get("id") or ""
            if not pid.startswith(("PL", "OLAK", "RDCLAK")):
                continue  # skip auto-mixes and anything that isn't a real playlist
            thumbs = e.get("thumbnails") or []
            out.append({
                "id": pid,
                "title": e.get("title") or "Untitled playlist",
                "author": e.get("channel") or e.get("uploader") or "YouTube",
                "count": str(e.get("playlist_count") or ""),
                "thumb": thumbs[-1]["url"] if thumbs else "",
            })
        return out

    def search_playlists(self, query, limit=20):
        """Playlists that match the query: the most popular public playlists people
        have made first, then YouTube Music's own, then more listener playlists."""
        key = "pl:" + query.strip().lower()
        hit = self._search_cache.get(key)
        if hit is not None:
            return hit

        errors = []

        def grab(flt):
            try:
                with self._lock:
                    res = self.api.search(query, filter=flt, limit=limit)
            except Exception as e:
                errors.append(e)
                return []
            return [p for p in map(self._plist, res) if p["id"]]

        popular = self._yt_playlists(query, 15)
        featured = grab("featured_playlists")
        community = grab("community_playlists")
        if not (popular or featured or community):  # some regions only answer this
            community = grab("playlists")

        out, seen = [], set()
        for p in popular[:10] + featured + popular[10:] + community:
            if p["id"] not in seen:
                seen.add(p["id"])
                out.append(p)
        if not out and errors:
            # Every source failed (usually no internet): say so instead of
            # showing "nothing found", and don't remember the empty answer.
            raise errors[-1]
        if out:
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
        cache = self.__dict__.get("_suggest_cache")
        if cache is None:
            cache = self.__dict__.setdefault("_suggest_cache", LRU(_SUGGEST_CAP))
        hit = cache.get(key)
        if hit is not None:
            return hit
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
        def resolve(e):
            try:
                if e.get("id"):
                    v = self.api.get_song(e["id"]).get("videoDetails", {})
                    thumbs = (v.get("thumbnail") or {}).get("thumbnails") or []
                    secs = int(v.get("lengthSeconds") or 0)
                    return {"id": v.get("videoId") or e["id"], "title": v.get("title") or "Unknown",
                            "artist": v.get("author") or "Unknown",
                            "duration": f"{secs // 60}:{secs % 60:02d}" if secs else "",
                            "thumb": thumbs[0]["url"] if thumbs else "", "artist_id": v.get("channelId", "")}
                if e.get("q"):
                    hit = self.search(e["q"], limit=5)
                    return hit[0] if hit else None
            except Exception:
                return None
            return None
        # One lookup per entry: done a few at a time (44 one after another took ages),
        # and map() keeps them in the order picks.json lists them.
        from concurrent.futures import ThreadPoolExecutor
        entries = [e for e in data.get("songs", []) if isinstance(e, dict)]
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(entries)))) as pool:
            found = list(pool.map(resolve, entries))
        tracks, seen = [], set()
        for t in found:
            if t and t["id"] not in seen:
                seen.add(t["id"])
                tracks.append(t)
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

    # ---------- loudness ----------
    def loudness(self, video_id):
        """How loud YouTube measured this song, in dB against its own target
        (positive = louder than most). None when YouTube didn't say.

        Read from the player info YouTube Music sends (playerConfig.audioConfig,
        or the audio formats' loudnessDb). Remembered on disk, so a song is
        only asked about once and saved songs keep it offline."""
        import json as _json
        import storage
        path = os.path.join(storage.DATA, "loudness.json")
        lock = self.__dict__.get("_loud_lock")
        if lock is None:
            lock = self.__dict__.setdefault("_loud_lock", threading.Lock())
        with lock:
            # Several workers can ask at once: only one reads the file, and
            # nobody sees the dict while another thread is changing it.
            cache = self.__dict__.get("_loud")
            if cache is None:
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        cache = _json.load(f)
                    if not isinstance(cache, dict):
                        cache = {}
                except (OSError, ValueError):
                    cache = {}
                self._loud = cache
            if video_id in cache:
                return cache[video_id]
        stamp = int(time.time() // 86400) - 1  # days since 1970, as ytmusicapi sends
        params = {"playbackContext": {"contentPlaybackContext":
                                      {"signatureTimestamp": stamp}},
                  "video_id": video_id}
        try:
            # No lock: this runs beside the stream lookup and must not wait on a search.
            resp = self.api._send_request("player", params)
        except Exception:
            return None
        db = ((resp.get("playerConfig") or {}).get("audioConfig") or {}).get("loudnessDb")
        if db is None:
            for f in (resp.get("streamingData") or {}).get("adaptiveFormats") or []:
                if "audio" in (f.get("mimeType") or "") and f.get("loudnessDb") is not None:
                    db = f["loudnessDb"]
                    break
        if db is None:
            return None
        db = round(float(db), 2)
        with lock:
            cache[video_id] = db
            if len(cache) > _LOUD_CAP:  # keep the file small: drop the oldest third
                for k in list(cache)[:_LOUD_CAP // 3]:
                    cache.pop(k, None)
            snapshot = dict(cache)  # saved outside the lock, so a slow disk never blocks
        try:
            storage._save(path, snapshot)
        except (OSError, ValueError, RuntimeError):
            pass
        return db

    @staticmethod
    def gain_for(db, cap_up=4.0, cap_down=12.0):
        """The gain (dB) that brings a song to YouTube's target loudness:
        loud songs come down, quiet ones up a little (never enough to clip hard)."""
        if db is None:
            return 0.0
        return max(-cap_down, min(cap_up, -float(db)))

    def has_stream(self, video_id):
        hit = self._stream_cache.get(video_id)
        if hit and hit[1] <= time.time():
            self._stream_cache.pop(video_id, None)  # expired: YouTube won't take it
            return False
        return bool(hit)

    def stream_url(self, video_id, force=False, wanted=None):
        # One at a time: yt-dlp isn't thread safe, and if a prefetch is already
        # getting this song we just wait for it and reuse the result.
        with self._ydl_lock:
            if wanted and not wanted():  # skipped meanwhile: don't hold up the next song
                raise Cancelled(video_id)
            hit = self._stream_cache.get(video_id)
            if hit and not force and hit[1] > time.time():
                return hit[0]
            info = self._ydl.extract_info(
                f"https://music.youtube.com/watch?v={video_id}", download=False)
        # mpv must send the same headers yt-dlp used, or YouTube answers 403
            hit = (info["url"], info.get("http_headers") or {})
            self._stream_cache.drop_expired()
            self._stream_cache[video_id] = (hit, time.time() + _STREAM_TTL)
            return hit

    def download(self, video_id, folder, progress=None):
        """Save a song's audio to folder and return the file path.

        Takes the audio exactly as YouTube sends it (Opus in webm, or m4a), so no
        ffmpeg is needed and nothing is re-encoded.
        """
        def hook(d):
            if progress and d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                if total:
                    progress(d.get("downloaded_bytes", 0) / total)
        opts = {
            "format": "bestaudio[acodec=opus]/bestaudio[ext=m4a]/bestaudio",
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "outtmpl": os.path.join(folder, "%(title).80B [%(id)s].%(ext)s"),
            "windowsfilenames": True,
            "progress_hooks": [hook],
        }
        with yt_dlp.YoutubeDL(_with_js(opts)) as ydl:
            info = ydl.extract_info(
                f"https://music.youtube.com/watch?v={video_id}", download=True)
            path = info.get("requested_downloads", [{}])[0].get("filepath") \
                or ydl.prepare_filename(info)
        if not os.path.isfile(path):
            raise RuntimeError("Download finished but the file is missing")
        return path
