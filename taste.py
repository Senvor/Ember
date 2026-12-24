"""Learns what you like from what you play, and builds Daily Mix and New Finds.

Everything is stored locally in history.json. No account or sign-in needed.
Both mixes are built once a day and cached, so they stay the same all day.
"""
import datetime
import functools
import random
import re
import threading
import time

import storage

HALF_LIFE = 14 * 86400  # a play counts half as much after two weeks
SKIP_SECONDS = 30        # leaving a song this early counts as a skip
WARM = 5                 # songs you've liked or played before mixes are built from your taste

# ---------- what a song "is": one key for every upload of it ----------
_VARIANTS = {
    "live": r"\blive\b|\bconcert\b|\bunplugged\b",
    "remix": r"\bremix\b|\brmx\b|\bmashup\b|\bbootleg\b",
    "lyric": r"\blyrics?\b|\blyrical\b",
    "sped": r"sped[ -]?up|\bnightcore\b|\bspeed up\b",
    "slowed": r"\bslowed\b|\breverb\b|\b8d\b|\blofi\b|\blo-fi\b",
    "cover": r"\bcover\b|\bkaraoke\b|\binstrumental\b|\bacoustic\b",
}
_NOISE = re.compile(r"\((?:[^)]*?)\)|\[(?:[^\]]*?)\]|\bofficial\b.*$|\bfeat\.?\b.*$|\bft\.?\b.*$"
                    r"|\bprod\.?\b.*$|\bvideo\b|\baudio\b|\bhd\b|\b4k\b|[|\-\u2013\u2014:].*$", re.I)
_NON_MUSIC = re.compile(r"\bpodcast\b|\bepisode\b|\bep\.? ?\d|\binterview\b|\bfull album\b|\bjukebox\b"
                        r"|\bnon[- ]?stop\b|\bcompilation\b|\bmegamix\b|\bmix 20\d\d\b"
                        r"|\b\d+ ?(?:hour|hr)s?\b|\bloop(?:ed)?\b|\btop \d+\b|\bbest of\b|\bplaylist\b"
                        r"|\breaction\b|\btutorial\b|\bmeditation\b|\bsleep music\b|\bwhite noise\b", re.I)


def variants(title):
    """Which kinds of alternate upload a title is: {"live", "remix", ...} (empty for the song itself)."""
    t = (title or "").lower()
    return {k for k, rx in _VARIANTS.items() if re.search(rx, t)}


def song_key(t):
    """The same song under any upload: title without brackets, "official video",
    "feat. ..." or a " - ..." tail, plus the first artist; lower case, letters only."""
    title = _NOISE.sub(" ", t.get("title") or "")
    title = re.sub(r"[^\w]+", " ", title.lower()).strip() or (t.get("title") or "").lower()
    artist = re.split(r",|&|\bx\b|\bfeat", (t.get("artist") or "").lower())[0].strip()
    return f"{title}|{artist}"


def seconds(d):
    try:
        sec = 0
        for part in str(d or "").split(":"):
            sec = sec * 60 + int(part)
        return sec
    except ValueError:
        return 0


def non_music(t):
    """Podcasts, compilations, hour-long loops and other things that aren't a song."""
    title = t.get("title") or ""
    if _NON_MUSIC.search(title):
        return True
    sec = seconds(t.get("duration"))
    return sec > 15 * 60 or 0 < sec < 45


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
            # when in the day you play them (6 four-hour slots): a cheap time-of-day hint
            a = self.h["artists"][t["artist_id"]]
            hours = a.setdefault("hours", [0] * 6)
            hours[time.localtime().tm_hour // 4] += 1
        recent = [r for r in self.h.get("recent", []) if r.get("id") != track["id"]]
        self.h["recent"] = ([track] + recent)[:50]
        self._save()

    @_locked
    def skipped(self, t):
        """Skipped in the first 30 seconds: probably not your thing. The song and,
        a little, its artist are pushed down (a song you never played is remembered
        too, so it isn't suggested again soon)."""
        track = self._small(t)
        e = self.h["songs"].get(t["id"])
        if e:
            self._bump(self.h["songs"], t["id"], -0.7)
        else:
            self.h["songs"][t["id"]] = dict(score=-0.7, last=time.time(), track=track)
        self.h["songs"][t["id"]]["skips"] = self.h["songs"][t["id"]].get("skips", 0) + 1
        if t.get("artist_id"):
            a = self.h["artists"].get(t["artist_id"])
            if a:
                self._bump(self.h["artists"], t["artist_id"], -0.3)
            else:
                self.h["artists"][t["artist_id"]] = dict(score=-0.3, last=time.time(),
                                                         name=(t.get("artist") or "").split(",")[0])
        self._save()

    @_locked
    def completed(self, t):
        """Played to the end: a little more than a play (repeat listens add up)."""
        if t.get("id") in self.h["songs"]:
            self._bump(self.h["songs"], t["id"], 0.5)
            self.h["songs"][t["id"]]["done"] = self.h["songs"][t["id"]].get("done", 0) + 1
        if t.get("artist_id") and t["artist_id"] in self.h["artists"]:
            self._bump(self.h["artists"], t["artist_id"], 0.2)
        self._save()

    @_locked
    def added(self, t):
        """Added to a playlist: you want it again, almost like a heart."""
        self._bump(self.h["songs"], t["id"], 2.0, track=self._small(t))
        if t.get("artist_id"):
            self._bump(self.h["artists"], t["artist_id"], 0.8, name=(t.get("artist") or "").split(",")[0])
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
        """Takes the heart's boost back off again: what's left of it, so unliking an
        old favourite doesn't count as disliking it."""
        now = time.time()

        def drop(table, key, boost):
            if key in table:
                                # decay and subtract at the same moment, or float drift leaves it at -0.00
                e = table[key]
                left = self._decayed(e, now)
                e["score"] = left - min(boost, max(0.0, left))
                e["last"] = now
        hit = next((t for t in self.h.get("liked", []) if t.get("id") == tid), None)
        if not hit:
            return False
        self.h["liked"] = [t for t in self.h["liked"] if t.get("id") != tid]
        drop(self.h["songs"], tid, self.LIKE_SONG)
        drop(self.h["artists"], hit.get("artist_id"), self.LIKE_ARTIST)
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
        """The song you played most recently, or None. ("last" also moves when a song
        is skipped, so it's only the fallback for an old history.json.)"""
        if self.h.get("recent"):
            return self.h["recent"][0]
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
            mine = sorted((s for s in list(self.h["songs"].values())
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

    # ---------- ranking: songs you'll love, not random ones ----------
    @_locked
    def warm(self):
        """Enough plays and likes to go on (otherwise mixes start from the charts)."""
        now = time.time()
        n = sum(1 for v in self.h["songs"].values() if self._decayed(v, now) > 0.2)
        return n + len(self.h.get("liked", [])) >= WARM

    @_locked
    def _profile(self):
        now = time.time()
        songs = {k: self._decayed(v, now) for k, v in self.h["songs"].items()}
        keys = {}
        for k, v in self.h["songs"].items():
            tr = v.get("track") or {}
            if tr.get("title"):
                kk = song_key(tr)
                keys[kk] = min(keys.get(kk, 9e9), songs[k]) if songs[k] < 0 else max(keys.get(kk, 0), songs[k])
        arts = {k: self._decayed(v, now) for k, v in self.h["artists"].items()}
        names = {}
        for k, v in self.h["artists"].items():
            n = (v.get("name") or "").lower()
            if n:
                names[n] = arts[k]
        slot = time.localtime().tm_hour // 4
        hour = {}
        for k, v in self.h["artists"].items():
            hs = v.get("hours")
            if hs and sum(hs) >= 3:
                hour[k] = hs[slot] / float(sum(hs))
        liked_art = {t.get("artist_id") for t in self.h.get("liked", []) if t.get("artist_id")}
        # alternate uploads you do play (sped up, live...) stay in
        mine = set()
        for v in self.h["songs"].values():
            if self._decayed(v, now) > 0.5:
                mine |= variants((v.get("track") or {}).get("title"))
        recent = {k for k, v in self.h["songs"].items() if v.get("score", 0) > 0 and now - v["last"] < 2 * 86400}
        return dict(songs=songs, keys=keys, arts=arts, names=names, hour=hour, liked_art=liked_art,
                    mine=mine, recent=recent)

    def _artist_of(self, t, prof):
        aid = t.get("artist_id")
        if aid and aid in prof["arts"]:
            return prof["arts"][aid]
        first = re.split(r",|&|\bfeat", (t.get("artist") or "").lower())[0].strip()
        return prof["names"].get(first, 0.0)

    def _ok(self, t, prof, avoid_recent=True):
        """Why a candidate is never suggested: not a song, an alternate upload you
        don't play, skipped (or its artist skipped again and again), or just heard."""
        if not t.get("id") or non_music(t):
            return False
        if variants(t.get("title")) - prof["mine"]:
            return False
        if prof["songs"].get(t["id"], 0) < 0 or prof["keys"].get(song_key(t), 0) < 0:
            return False
        if self._artist_of(t, prof) < -0.5:
            return False
        if avoid_recent and t["id"] in prof["recent"]:
            return False
        return True

    def rank(self, pool, size, cap=3, explore=0.12, rnd=None, avoid_recent=True, skip=()):
        """The best `size` songs of a candidate pool for you.

        Score: how much you like the artist (plays, likes, playlist adds, decayed by
        recency; skips push it below zero), how much you like the song itself, how
        many of your seeds led to it (radio of your top songs, your top artists), and
        a little for artists you play at this time of day. Filtered: see _ok, plus
        duplicates and other uploads of the same song. At most `cap` songs per artist,
        no artist twice in a row, and ~12% of the places for artists you haven't
        played yet that your favourites' radios lead to (still near your taste)."""
        rnd = rnd or random.Random()
        prof = self._profile()
        count, first = {}, {}
        for t in pool:
            if t and t.get("id"):
                count[t["id"]] = count.get(t["id"], 0) + 1
                first.setdefault(t["id"], t)
        seen_keys = {song_key(t) for t in skip if isinstance(t, dict)}
        skip_ids = {t if isinstance(t, str) else t.get("id") for t in skip}
        scored = []
        for tid, t in first.items():
            if tid in skip_ids or not self._ok(t, prof, avoid_recent):
                continue
            a = self._artist_of(t, prof)
            sc = (1.6 * min(a, 6.0) + 0.8 * min(prof["songs"].get(tid, 0.0), 5.0)
                  + 0.9 * (count[tid] - 1) + (1.0 if t.get("artist_id") in prof["liked_art"] else 0.0)
                  + 1.5 * prof["hour"].get(t.get("artist_id"), 0.0) + rnd.uniform(0, 0.6))
            scored.append((sc, a, t))
        scored.sort(key=lambda x: -x[0])
        n_explore = int(round(size * explore))
        known = [x for x in scored if x[1] > 0.2]
        fresh = [x for x in scored if x[1] <= 0.2]
        if len(known) < size - n_explore:          # not enough of your own: fill from the rest
            n_explore = max(n_explore, size - len(known))
        out, per, keys = [], {}, set(seen_keys)

        def take(cands, limit=size):
            for sc, a, t in cands:
                if len(out) >= size or limit <= 0:
                    return
                art = t.get("artist_id") or (t.get("artist") or "").lower()
                k = song_key(t)
                if k in keys or per.get(art, 0) >= cap or t in out:
                    continue
                keys.add(k)
                per[art] = per.get(art, 0) + 1
                out.append(t)
                limit -= 1
        take(known, size - n_explore)
        take(fresh, n_explore)
        take(known, size)                          # whatever room is left
        take(fresh, size)                          # then more new artists, still capped
        if len(out) < size and cap:
            # a thin pool (few seeds answered): better a fuller mix than a short one
            cap *= 2
            take(known + fresh, size)
        # spread artists out: no artist twice in a row where it can be helped
        res = []
        while out:
            last = (res[-1].get("artist_id") or res[-1].get("artist")) if res else None
            j = next((i for i, t in enumerate(out) if (t.get("artist_id") or t.get("artist")) != last), 0)
            res.append(out.pop(j))
        return res

    def fill(self, seed_id, cands, limit=10, have=()):
        """Auto play / radio top-up: YouTube's next songs, minus what you skip,
        alternate uploads, non-music and what's already queued; YouTube's order kept
        (it follows the song you're on), at most 2 per artist."""
        prof = self._profile()
        keys = {song_key(t) for t in have if isinstance(t, dict)}
        ids = {t if isinstance(t, str) else t.get("id") for t in have} | {seed_id}
        out, per = [], {}
        for t in cands:
            if not t.get("id") or t["id"] in ids or not self._ok(t, prof, avoid_recent=False):
                continue
            k, art = song_key(t), t.get("artist_id") or t.get("artist")
            if k in keys or per.get(art, 0) >= 2:
                continue
            keys.add(k)
            ids.add(t["id"])
            per[art] = per.get(art, 0) + 1
            out.append(t)
            if len(out) >= limit:
                break
        return out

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
        if not self.warm():
            return self._store("daily", self._daily_simple(rnd, size))
        # Candidates: the radios of your top songs and your top artists' songs
        # (a song several of them lead to scores higher), plus a few favourites.
        pool = []
        seeds = self._top(self.h["songs"], 8)
        for sid, _ in rnd.sample(seeds, min(4, len(seeds))):
            try:
                pool += self.ytm.radio(sid, limit=25)[1:]
            except Exception:
                pass
        for aid, _ in self._top(self.h["artists"], 4):
            try:
                pool += self.ytm.artist(aid)[0][:8]
            except Exception:
                pass
        favs = [v["track"] for _, v in self._top(self.h["songs"], 20)]
        pool += rnd.sample(favs, min(5, len(favs)))
        liked = self.liked()[:40]
        pool += rnd.sample(liked, min(4, len(liked)))
        return self._store("daily", self.rank(pool, size, cap=3, rnd=rnd))

    def _daily_simple(self, rnd, size):
        """A few plays only: the old way (radio of what you played, shuffled)."""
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
        pool += self.liked()[:4]
        rnd.shuffle(pool)
        return self._dedupe([t for t in pool if not non_music(t)])[:size]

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
        if not self.warm():
            return self._store("new", self._dedupe(pool)[:size])
        # new artists only, so "explore" is the whole point here: rank by how many
        # of your favourites lead to them, 2 songs per artist at most
        return self._store("new", self.rank(pool, size, cap=2, explore=1.0, rnd=rnd))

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
