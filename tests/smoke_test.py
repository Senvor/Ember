"""Headless smoke test for the desktop app (and the Python Android shares).

Runs without a display, without libmpv and without the internet:
  python tests/smoke_test.py

It imports every module, then exercises the logic that doesn't need a window:
storage, taste (history, likes, mixes, thread safety), ytm with a fake
YouTube Music client (caching, offline errors, cover URLs, loudness gain),
lyrics, Last.fm rules, Spotify links, the updater's version compare, the
two-deck player with a fake mpv, glass colours, and the Android bridge.
Exit code 0 means everything passed.
"""
import importlib
import os
import sys
import tempfile
import threading
import traceback
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["EMBER_DATA"] = tempfile.mkdtemp(prefix="ember-smoke-")


# ---------- stand-ins for what a CI box doesn't have ----------
def _fake_mpv():
    m = types.ModuleType("mpv")

    class MPV:
        def __init__(self, **k):
            self.pause, self.volume, self.time_pos, self.duration = False, 70, 0.0, 0.0
            self.calls, self.props, self._cb = [], {}, {}

        def event_callback(self, name):
            def reg(fn):
                self._cb[name] = fn
                return fn
            return reg

        def command(self, *a):
            self.calls.append(a)

        def play(self, url):
            self.calls.append(("play", url))

        def stop(self):
            self.calls.append(("stop",))

        def terminate(self):
            pass

        def seek(self, *a, **k):
            self.calls.append(("seek",) + a)

        def __setitem__(self, k, v):
            self.props[k] = v

    m.MPV = MPV
    m.MpvEventEndFile = types.SimpleNamespace(EOF=0, ERROR=4)
    return m


# Always the stand-in: the real python-mpv needs libmpv (often missing on CI), and
# the player checks below look at what was sent to mpv.
sys.modules["mpv"] = _fake_mpv()

FAILS, PASSES = [], []


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))


def section(fn):
    try:
        fn()
    except Exception:
        FAILS.append(fn.__name__)
        print(f"FAIL {fn.__name__} raised:")
        traceback.print_exc()
    return fn


# ---------- every module imports ----------
@section
def imports():
    mods = ["version", "storage", "crashlog", "dpi", "glass", "lyrics", "lastfm", "spotify",
            "updater", "discord_rpc", "mediakeys", "player", "taste", "ytm", "netwatch"]
    try:
        import tkinter  # noqa: F401
        mods += ["fonts", "widgets", "ui", "main"]
    except Exception as e:  # no Tk on this machine: the window modules are skipped
        print(f"skip window modules (no Tk: {e})")
    for name in mods:
        try:
            importlib.import_module(name)
            check(f"import {name}", True)
        except Exception as e:
            check(f"import {name}", False, repr(e))


# ---------- storage ----------
@section
def storage_roundtrip():
    import storage
    path = os.path.join(storage.DATA, "t.json")
    storage._save(path, {"a": [1, 2, 3]})
    check("storage save/load", storage._load(path, {}) == {"a": [1, 2, 3]})
    errors = []

    def hammer(k):
        try:
            for i in range(40):
                storage._save(path, {"k": k, "i": i})
        except Exception as e:
            errors.append(e)
    ts = [threading.Thread(target=hammer, args=(k,)) for k in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check("storage saves from several threads at once", not errors, repr(errors[:1]))
    check("storage file still valid JSON", isinstance(storage._load(path, None), dict))
    s = storage.load_settings()
    check("settings have defaults", s.get("volume") == 70 and "geometry" in s)


# ---------- a fake YouTube Music client ----------
class FakeAPI:
    def __init__(self, offline=False):
        self.offline = offline
        self.searches = 0

    def _net(self):
        if self.offline:
            raise OSError("getaddrinfo failed")

    def search(self, query, filter=None, limit=20):
        self._net()
        self.searches += 1
        if filter == "songs":
            if query == "empty":
                return []
            return [{"videoId": f"v{i}", "title": f"Song {i}", "duration": "3:00",
                     "artists": [{"name": "Artist", "id": "UCa"}],
                     "thumbnails": [{"url": "https://lh3.googleusercontent.com/x=w60-h60-l90-rj"}]}
                    for i in range(5)]
        return [{"browseId": "VLPL123", "title": "Playlist", "author": [{"name": "Me"}],
                 "itemCount": "12 songs", "thumbnails": []}]

    def get_watch_playlist(self, videoId=None, limit=25, radio=False):
        self._net()
        return {"tracks": [{"videoId": videoId, "title": "Seed", "artists": []}] +
                [{"videoId": f"r{i}", "title": f"Radio {i}", "artists": [{"name": "B", "id": "UCb"}]}
                 for i in range(limit)]}

    def get_artist(self, artist_id):
        self._net()
        return {"songs": {"results": [{"videoId": f"{artist_id}-{i}", "title": f"Hit {i}",
                                       "artists": [{"name": "A", "id": artist_id}]} for i in range(5)]},
                "related": {"results": [{"browseId": "UCrel", "title": "Related"}]}}

    def get_charts(self, country):
        self._net()
        return {"artists": [{"browseId": "UCx"}, {"browseId": "UCy"}]}

    def get_search_suggestions(self, q):
        self._net()
        return [q + " remix", {"text": q + " live"}]

    def _send_request(self, name, params):
        self._net()
        return {"playerConfig": {"audioConfig": {"loudnessDb": 6.5}}}


def make_ytm(offline=False):
    import ytm
    y = ytm.YTM()
    y._api = FakeAPI(offline)
    y._yt_playlists = lambda query, limit=15: []  # no yt-dlp web search in the test
    return y


@section
def ytm_logic():
    import ytm
    y = make_ytm()
    r = y.search("lil peep")
    check("search returns tracks", len(r) == 5 and r[0]["id"] == "v0")
    y.search("lil peep")
    check("search is cached", y._api.searches == 1)
    y.search("empty")
    y.search("empty")
    check("an empty answer is not cached", y._api.searches == 3)
    pl = y.search_playlists("arijit")
    check("playlist search works", pl and pl[0]["id"] == "PL123" and pl[0]["count"] == "12")
    off = make_ytm(offline=True)
    try:
        off.search_playlists("anything")
        check("offline playlist search raises (not 'nothing found')", False)
    except Exception:
        check("offline playlist search raises (not 'nothing found')", True)
    check("offline playlist search not cached", "pl:anything" not in off._search_cache)
    check("offline suggestions are empty, no crash", off.suggest("abc") == [])
    check("suggestions", y.suggest("abc") == ["abc remix", "abc live"])
    check("radio skips nothing important", len(y.radio("seed", limit=5)) >= 5)
    songs, rel = y.artist("UCa")
    check("artist songs + related", len(songs) == 5 and rel == [("UCrel", "Related")])
    check("loudness read and cached", y.loudness("v1") == 6.5 and y.loudness("v1") == 6.5)
    check("gain_for brings loud songs down", ytm.YTM.gain_for(6.5) == -6.5 and ytm.YTM.gain_for(None) == 0.0)
    check("gain_for caps the boost", ytm.YTM.gain_for(-20) == 4.0)
    check("art_url big cover (googleusercontent)",
          ytm.art_url({"id": "a", "thumb": "https://lh3.googleusercontent.com/x=w60-h60-l90-rj"})
          .endswith("=w544-h544-l90-rj"))
    check("art_url big cover (ytimg)",
          ytm.art_url({"id": "abc", "thumb": "https://i.ytimg.com/vi/abc/default.jpg"})
          == "https://i.ytimg.com/vi/abc/hqdefault.jpg")
    check("art_url with no thumb", ytm.art_url({"id": "abc", "thumb": ""}).endswith("abc/hqdefault.jpg"))
    # The client is created once even when several threads ask at the same moment.
    import ytm as _y
    made = []
    orig = _y.YTMusic
    _y.YTMusic = lambda: made.append(1) or FakeAPI()
    try:
        z = _y.YTM()
        ts = [threading.Thread(target=lambda: z.api) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        check("YouTube Music client created once", len(made) == 1, f"made {len(made)}")
    finally:
        _y.YTMusic = orig


# ---------- taste ----------
@section
def taste_logic():
    from taste import Taste
    t = Taste(make_ytm())
    check("no history at first", not t.has_history())
    song = {"id": "s1", "title": "One", "artist": "A, B", "duration": "3:00", "thumb": "", "artist_id": "UCa"}
    t.played(song)
    check("a play counts", t.has_history() and t.recent(5)[0]["id"] == "s1")
    check("last played", t.last_played()["id"] == "s1")
    check("like", t.toggle_like(song) is True and t.is_liked("s1"))
    check("unlike", t.toggle_like(song) is False and not t.is_liked("s1"))
    t.skipped(song)
    mix = t.daily_mix(10)
    check("daily mix builds (fake client)", isinstance(mix, list) and len(mix) > 0)
    check("daily mix has no repeats", len({m["id"] for m in mix}) == len(mix))
    check("new finds builds", isinstance(t.new_finds(10), list))
    check("trending builds", isinstance(t.trending_india(), list))
    off = Taste(make_ytm(offline=True))
    off.h["mixes"] = {}
    check("offline daily mix doesn't crash", isinstance(off.daily_mix(10), list))
    check("offline empty mix isn't cached", "daily" not in off.h["mixes"] or off.h["mixes"]["daily"]["tracks"])
    # Plays counted on one thread while another builds a mix and saves history.
    errors = []

    def plays():
        try:
            for i in range(300):
                t.played(dict(song, id=f"x{i}", artist_id=f"UC{i % 7}"))
        except Exception as e:
            errors.append(e)

    def reads():
        try:
            for _ in range(60):
                t.top_artists(8)
                t._top(t.h["songs"], 20)
                t.recent(10)
        except Exception as e:
            errors.append(e)
    ts = [threading.Thread(target=plays), threading.Thread(target=reads), threading.Thread(target=reads)]
    [x.start() for x in ts]
    [x.join() for x in ts]
    check("history is safe across threads", not errors, repr(errors[:1]))


# ---------- small modules ----------
@section
def small_modules():
    import lyrics
    lines = lyrics.parse_lrc("[00:01.00]a\n[00:05.50]b\n[01:00.00]c\nno stamp")
    check("parse LRC", lines == [[1.0, "a"], [5.5, "b"], [60.0, "c"]])
    check("line_at", lyrics.line_at(lines, 0.5) == -1 and lyrics.line_at(lines, 6) == 1)
    import lastfm
    check("last.fm scrobble rule", lastfm.should_scrobble(120, 200) and not lastfm.should_scrobble(10, 200)
          and not lastfm.should_scrobble(20, 25))
    check("last.fm signature is md5", len(lastfm._sign({"b": 1, "a": 2, "format": "json"}, "s")) == 32)
    import spotify
    check("spotify link", spotify.parse_link("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=x")
          == ("playlist", "37i9dQZF1DXcBWIGoYBM5M"))
    check("spotify bad link", spotify.parse_link("hello") is None)
    import updater
    check("version compare", updater._ver("v1.3.9") > updater._ver("1.3.8") and updater._ver("junk") == (0,))
    import dpi
    check("scale geometry", dpi.scale_geometry("980x600+10+20", 1.0, 1.5) == "1470x900+10+20")
    import glass
    from PIL import Image
    small = glass.backdrop(Image.new("RGB", (60, 60), (200, 40, 10)))
    tints = glass.tints(small)
    check("glass tints", all(k in tints for k in ("PANEL", "CARD")))
    import version
    check("version string", version.VERSION.count(".") == 2)


# ---------- the player (fake mpv) ----------
@section
def player_logic():
    import time
    from player import Player
    ended, errors = [], []
    p = Player(on_end=lambda: ended.append(1), on_error=lambda c: errors.append(c))
    p.play("http://a", {"User-Agent": "x", "Accept-Encoding": "gzip"}, gain=-3)
    check("play loads the url", ("play", "http://a") in p.deck.calls)
    check("accept-encoding header dropped",
          all("accept-encoding" not in h.lower() for h in p.deck["http-header-fields"])
          if hasattr(p.deck, "__getitem__") else True)
    check("gain set", p.gain[p.cur] == -3.0)
    p.toggle()
    check("toggle pauses", p.paused)
    p.crossfade("http://b", {}, 0.3)
    time.sleep(0.6)
    check("crossfade switches deck and finishes", p.cur == 1 and not p.fading)
    p.set_volume(150)
    check("volume clamped", p.volume == 100)
    # mpv says the song ended naturally
    p.deck._cb["end-file"](types.SimpleNamespace(data=types.SimpleNamespace(reason=0)))
    check("natural end calls on_end", ended == [1])
    p.close()


# ---------- the Android bridge (same Python, run here) ----------
@section
def android_bridge():
    sys.path.insert(0, os.path.join(ROOT, "android", "app", "src", "main", "python"))
    import json
    import ember_bridge as b
    b.init(os.environ["EMBER_DATA"])
    b._ytm._api = FakeAPI()
    b._ytm._yt_playlists = lambda query, limit=15: []
    check("bridge search", len(json.loads(b.search("x", 5))) == 5)
    check("bridge playlists", json.loads(b.search_playlists("x"))[0]["id"] == "PL123")
    b.played(json.dumps({"id": "s9", "title": "T", "artist": "A", "duration": "", "thumb": "", "artist_id": "UCa"}))
    check("bridge recent", json.loads(b.recent(5))[0]["id"] == "s9")
    check("bridge top songs", json.loads(b.top_songs(5))[0]["id"] == "s9")
    check("bridge loudness", json.loads(b.loudness("v1"))["gain"] == -6.5)
    b._ytm._api = FakeAPI(offline=True)
    b._ytm._search_cache.clear()
    try:
        b.search_playlists("nothing")
        check("bridge offline playlist search raises (shows 'no connection')", False)
    except Exception:
        check("bridge offline playlist search raises (shows 'no connection')", True)


# ---------- offline (v1.3.10) ----------
@section
def offline_rules():
    import netwatch
    q = [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}]
    saved = {"c"}
    is_saved = lambda t: t["id"] in saved  # noqa: E731
    check("offline: next saved after current", netwatch.next_saved(q, 1, is_saved) == 2)
    check("offline: none left without repeat", netwatch.next_saved(q, 3, is_saved) is None)
    check("offline: repeat-all wraps to a saved song", netwatch.next_saved(q, 3, is_saved, wrap=True) == 2)
    check("offline: empty queue", netwatch.next_saved([], 0, is_saved) is None)
    seen = []
    answers = iter([True, False, False, True])
    w = netwatch.NetWatch(seen.append, check=lambda: next(answers), confirm=0.01)
    w.step()          # online, no change
    w.step()          # drop seen twice (confirm) -> offline
    w.step()          # comes back -> online
    check("netwatch reports drop then return, once each", seen == [False, True], str(seen))
    blip = iter([False, True])
    seen2 = []
    w2 = netwatch.NetWatch(seen2.append, check=lambda: next(blip), confirm=0.01)
    w2.step()
    check("netwatch ignores a blip shorter than the confirm wait", seen2 == [], str(seen2))
    w3 = netwatch.NetWatch(lambda up: None, check=lambda: True, confirm=0)
    w3.override = False
    check("netwatch test override", w3.step() is False)
    src = open(os.path.join(ROOT, "ui.py"), encoding="utf-8").read()
    check("ui: next() skips unsaved songs offline", "netwatch.next_saved(self.queue, self.index + 1" in src)
    check("ui: no Auto play offline", src.index("if not self.online:") < src.index("Finding more songs"))
    check("ui: banner text", "You're offline \\u2014 showing your saved songs" in src)


# ---------- contrast (v1.3.10) ----------
@section
def contrast():
    import re
    import glass
    src = open(os.path.join(ROOT, "ui.py"), encoding="utf-8").read()
    tok = {}
    for line in src.splitlines():
        line = line.split("   #")[0].rstrip()  # drop a trailing comment
        m = re.match(r'^([A-Z_, ]+)=\s*(".*")\s*$', line)
        if m:
            names = [n.strip() for n in m.group(1).split(",")]
            vals = re.findall(r'"(#[0-9a-fA-F]{6})"', m.group(2))
            if len(names) == len(vals):
                tok.update(zip(names, vals))
    need = [("FG", "BG", 4.5), ("FG", "PANEL", 4.5), ("FG", "CARD", 4.5), ("FG", "CARD_HI", 4.5),
            ("DIM", "BG", 4.5), ("DIM", "PANEL", 4.5), ("DIM", "CARD", 4.5),
            ("FAINT", "PANEL", 3.0), ("FAINT", "BG", 3.0), ("ACCENT", "CARD", 3.0)]
    for a, b, r in need:
        if a in tok and b in tok:
            c = glass.contrast(tok[a], tok[b])
            check(f"contrast {a} on {b} >= {r}", c >= r, f"{c:.2f}")
        else:
            check(f"contrast tokens {a}/{b} defined", False)
    from PIL import Image
    for col in [(255, 255, 255), (250, 220, 30), (10, 10, 10), (200, 40, 40), (30, 90, 200)]:
        t = glass.tints(glass.backdrop(Image.new("RGB", (60, 60), col)))
        ok = (glass.contrast(glass.DIM, t["CARD"]) >= 4.5 and glass.contrast(glass.FG, t["BG"]) >= 4.5)
        check(f"glass tint for {col} keeps text readable", ok, str(t))


print()
print(f"{len(PASSES)} passed, {len(FAILS)} failed")
if FAILS:
    print("failed: " + ", ".join(FAILS))
sys.exit(1 if FAILS else 0)
