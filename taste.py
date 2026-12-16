"""Learns what you like from what you play, and builds Daily Mix and New Finds.

Everything is stored locally in history.json. No account or sign-in needed.
Both mixes are built once a day and cached, so they stay the same all day.
"""
import datetime
import functools
import random
import threading
import time

import storage

HALF_LIFE = 14 * 86400  # a play counts half as much after two weeks


def _today():
    return datetime.date.today().isoformat()


def _locked(fn):
    """history.json is read and written from several threads (desktop workers,
    Android coroutines). One lock per Taste keeps a save from iterating the dict
    while a play is being counted ("dictionary changed size during iteration")."""
    @functools.wraps(fn)
    def run(self, *a, **k):
        with self._lock:
            return fn(self, *a, **k)
    return run


class Taste:
    def __init__(self, ytm):
        self.ytm = ytm
        self._lock = threading.RLock()
        self.h = storage.load_history()
        self.h.setdefault("songs", {})    # id -> {track, score, last}
        self.h.setdefault("artists", {})  # id -> {name, score, last}
        self.h.setdefault("mixes", {})    # name -> {date, tracks}
        self.h.setdefault("recent", [])   # track dicts, newest first, no repeats
        self.h.setdefault("liked", [])    # track dicts you hearted, newest first

    @_locked
    def _save(self):
        try:
            storage.save_history(self.h)
        except OSError:
            pass

    @staticmethod
    def _decayed(entry, now):
        return entry["score"] * 0.5 ** ((now - entry["last"]) / HALF_LIFE)

    def _bump(self, table, key, amount, **fields):
        now = time.time()
        e = table.get(key)
        if e:
            e["score"] = self._decayed(e, now) + amount
            e["last"] = now
            e.update(fields)
        elif amount > 0:
            table[key] = dict(score=amount, last=now, **fields)

    # ---------- learning ----------
    @_locked
    def played(self, t):
        """Called when a song has played for a while: you probably like it."""
        track = {k: t.get(k, "") for k in ("id", "title", "artist", "duration", "thumb",
                                           "artist_id")}
        self._bump(self.h["songs"], t["id"], 1.0, track=track)
        if t.get("artist_id"):
            self._bump(self.h["artists"], t["artist_id"], 1.0,
                       name=t["artist"].split(",")[0])
        recent = [r for r in self.h.get("recent", []) if r.get("id") != track["id"]]
        self.h["recent"] = ([track] + recent)[:50]
        self._save()

    @_locked
    def skipped(self, t):
        """Skipped in the first few seconds: probably not your thing."""
        self._bump(self.h["songs"], t["id"], -0.7)
        if t.get("artist_id"):
            self._bump(self.h["artists"], t["artist_id"], -0.3)
        self._save()

    # ---------- likes ----------
    LIKE_SONG, LIKE_ARTIST = 3.0, 1.5

    @staticmethod
    def _small(t):
        return {k: t.get(k, "") for k in ("id", "title", "artist", "duration", "thumb",
                                          "artist_id")}

    @_locked
    def liked(self):
        """Your Liked Songs, newest first."""
        return list(self.h.get("liked", []))

    @_locked
    def is_liked(self, tid):
        return any(t.get("id") == tid for t in self.h.get("liked", []))

    @_locked
    def like(self, t):
        """A heart counts like a few plays: the song and its artist show up more in mixes."""
        if not t.get("id") or self.is_liked(t["id"]):
            return False
        track = self._small(t)
        self.h["liked"] = [track] + self.h.get("liked", [])
        self._bump(self.h["songs"], t["id"], self.LIKE_SONG, track=track)
        if t.get("artist_id"):
            self._bump(self.h["artists"], t["artist_id"], self.LIKE_ARTIST,
                       name=(t.get("artist") or "").split(",")[0])
        self._save()
        return True

    @_locked
    def unlike(self, tid):
        """Takes the heart's boost back off again."""
        hit = next((t for t in self.h.get("liked", []) if t.get("id") == tid), None)
        if not hit:
            return False
        self.h["liked"] = [t for t in self.h["liked"] if t.get("id") != tid]
        if tid in self.h["songs"]:
            self._bump(self.h["songs"], tid, -self.LIKE_SONG)
        aid = hit.get("artist_id")
        if aid and aid in self.h["artists"]:
            self._bump(self.h["artists"], aid, -self.LIKE_ARTIST)
        self._save()
        return True

    @_locked
    def toggle_like(self, t):
        """Returns True if the song is liked afterwards."""
        if self.is_liked(t.get("id")):
            self.unlike(t["id"])
            return False
        self.like(t)
        return True

    @_locked
    def _top(self, table, n):
        now = time.time()
        ranked = sorted(table.items(), key=lambda kv: self._decayed(kv[1], now),
                        reverse=True)
        return [(k, v) for k, v in ranked if self._decayed(v, now) > 0.2][:n]

    def has_history(self):
        return bool(self._top(self.h["songs"], 1)) or bool(self.h.get("liked"))

    # ---------- home sections ----------
    @_locked
    def recent(self, n=10):
        """The last songs you played, newest first, each one once."""
        return list(self.h.get("recent", []))[:n]

    @_locked
    def last_played(self):
        """The song you played most recently (highest "last"), or None."""
        songs = [v for v in self.h["songs"].values() if v.get("track", {}).get("id")]
        if not songs:
            return None
        return max(songs, key=lambda v: v["last"])["track"]

    @_locked
    def top_artists(self, n=8):
        """Your most played artists right now, with the cover of their most played song."""
        now = time.time()
        out = []
        for aid, v in self._top(self.h["artists"], n):
            mine = [s for s in self.h["songs"].values()
                    if s.get("track", {}).get("artist_id") == aid]
            best = max(mine, key=lambda s: self._decayed(s, now), default=None)
            out.append({"id": aid, "name": v.get("name") or "Unknown",
                        "thumb": best["track"].get("thumb", "") if best else ""})
        return out

    def artists_songs(self, artists, per=5):
        """Your most played songs by each artist, artist by artist in the order given:
        what "Play all" on the top artists shelf plays."""
        now = time.time()
        out, seen = [], set()
        for a in artists:
            aid = a.get("id") if isinstance(a, dict) else a
            mine = sorted((s for s in self.h["songs"].values()
                           if s.get("track", {}).get("artist_id") == aid),
                          key=lambda s: self._decayed(s, now), reverse=True)
            for s in mine[:per]:
                t = s["track"]
                if t.get("id") and t["id"] not in seen:
                    seen.add(t["id"])
                    out.append(t)
        return out

    def trending_india(self, artists=6, per_artist=3):
        """What's charting in India today: a few top songs from each trending artist.
        Built once a day and cached like the other mixes."""
        m = self.h["mixes"].get("trend_in")
        if m and m.get("date") == _today() and m.get("tracks"):
            return m["tracks"]
        rnd = random.Random(_today() + "trend_in")
        pool = []
        for aid in self.ytm.trending_artists("IN")[:artists]:
            try:
                pool += self.ytm.artist(aid)[0][:per_artist]
            except Exception:
                pass
        rnd.shuffle(pool)
        tracks = self._dedupe(pool)
        if tracks:  # don't cache an empty list (e.g. no internet)
            with self._lock:
                self.h["mixes"]["trend_in"] = {"date": _today(), "tracks": tracks}
                self._save()
        return tracks

    # ---------- mixes ----------
    @_locked
    def _cached(self, name):
        m = self.h["mixes"].get(name)
        if not m or m.get("date") != _today() or not m.get("tracks"):
            return None
        if m.get("starter") and m.get("region") != "GB":
            return None  # older starter mix from the India charts
        if m.get("starter") and self.has_history():
            return None  # you've played stuff since, make a real one
        return m["tracks"]

    @_locked
    def _store(self, name, tracks):
        if tracks:  # don't cache an empty mix (e.g. no internet)
            self.h["mixes"][name] = {"date": _today(), "tracks": tracks,
                                     "starter": not self.has_history(), "region": "GB"}
            self._save()
        return tracks

    @staticmethod
    def _dedupe(tracks, skip=()):
        seen, out = set(skip), []
        for t in tracks:
            if t["id"] and t["id"] not in seen:
                seen.add(t["id"])
                out.append(t)
        return out

    def daily_mix(self, size=30):
        """Songs like the ones you play most, plus a few of your favourites."""
        hit = self._cached("daily")
        if hit is not None:
            return hit
        rnd = random.Random(_today())
        if not self.has_history():
            return self._store("daily", self._trending(rnd, size))
        pool = []
        seeds = self._top(self.h["songs"], 6)
        for sid, _ in rnd.sample(seeds, min(3, len(seeds))):
            try:
                pool += self.ytm.radio(sid, limit=20)[1:]
            except Exception:
                pass
        for aid, _ in self._top(self.h["artists"], 3):
            try:
                pool += self.ytm.artist(aid)[0][:5]
            except Exception:
                pass
        favs = [v["track"] for _, v in self._top(self.h["songs"], 20)]
        pool += rnd.sample(favs, min(5, len(favs)))
        liked = self.liked()[:40]
        pool += rnd.sample(liked, min(4, len(liked)))
        rnd.shuffle(pool)
        return self._store("daily", self._dedupe(pool)[:size])

    def new_finds(self, size=25):
        """Artists close to your favourites that you haven't played yet."""
        hit = self._cached("new")
        if hit is not None:
            return hit
        rnd = random.Random(_today() + "new")
        if not self.has_history():
            return self._store("new", self._trending(rnd, size))
        known = set(self.h["artists"])
        names = {v.get("name", "") for v in self.h["artists"].values()}
        heard = set(self.h["songs"])
        fresh = []
        for aid, _ in self._top(self.h["artists"], 4):
            try:
                fresh += [r for r, _ in self.ytm.artist(aid)[1] if r not in known]
            except Exception:
                pass
        fresh = list(dict.fromkeys(fresh))
        rnd.shuffle(fresh)
        pool = []
        for aid in fresh[:8]:
            try:
                songs = [s for s in self.ytm.artist(aid)[0] if s["id"] not in heard
                         and not any(n and n in s["artist"] for n in names)]
                pool += songs[:3]
            except Exception:
                pass
        rnd.shuffle(pool)
        return self._store("new", self._dedupe(pool)[:size])

    def _trending(self, rnd, size):
        """No history yet: start from what's popular worldwide in English (UK charts; the US chart lists albums, not artists)."""
        pool = []
        try:
            ids = self.ytm.trending_artists("GB")[:8]
        except Exception:
            ids = []
        for aid in ids:
            try:
                pool += self.ytm.artist(aid)[0][:4]
            except Exception:
                pass
        rnd.shuffle(pool)
        return self._dedupe(pool)[:size]
