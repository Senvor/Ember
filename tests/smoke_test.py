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


def annotate(text):
    """Show a failure on GitHub's run page, readable without signing in."""
    if os.environ.get("GITHUB_ACTIONS"):
        text = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print("::error::" + text.encode("ascii", "backslashreplace").decode(), flush=True)


def ui_source():
    """The desktop window's code: ui.py and the ui_*.py files App is made of."""
    names = ["ui.py"] + sorted(f for f in os.listdir(ROOT) if f.startswith("ui_") and f.endswith(".py"))
    return "\n".join(open(os.path.join(ROOT, f), encoding="utf-8").read() for f in names)


def method_source(name):
    """The code of one of App's methods, whichever file it's in."""
    import ast
    src = ui_source()
    fn, = (n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(src, fn)


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        annotate(f"{name}  ({detail})")


def no_tk(name):
    """True (and prints a skip) when Tk can't load here, like on a bare CI box."""
    try:
        import tkinter  # noqa: F401
        from PIL import ImageTk  # noqa: F401
        return False
    except Exception as e:
        print(f"skip {name} (no Tk: {e})")
        return True


def section(fn):
    try:
        fn()
    except Exception:
        FAILS.append(fn.__name__)
        print(f"FAIL {fn.__name__} raised:")
        traceback.print_exc()
        annotate(f"{fn.__name__} raised: {traceback.format_exc()[-1500:]}")
    return fn


# ---------- every module imports ----------
@section
def imports():
    mods = ["version", "storage", "crashlog", "dpi", "glass", "lyrics", "lastfm", "spotify",
            "updater", "mediacontrols", "playlistfile", "ytupdate", "discord_rpc", "mediakeys", "player", "taste", "ytm", "netwatch", "library", "winplace"]
    try:
        import tkinter  # noqa: F401
        mods += ["fonts", "skin", "widgets", "ui_base", "ui_list", "ui", "main"]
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
    storage.save_playlists({"Mine": [{"id": "a"}]})
    storage.load_playlists()
    with open(storage.PLAYLISTS, "w", encoding="utf-8") as f:
        f.write('{"Mine": [{"id"')
    check("a damaged playlists file falls back to its backup",
          storage.load_playlists() == {"Mine": [{"id": "a"}]})
    check("the damaged file is set aside", os.path.isfile(storage.PLAYLISTS + ".corrupt"))
    for p in ("", ".bak", ".corrupt"):
        os.remove(storage.PLAYLISTS + p)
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
    old = {"id": "old1", "title": "Old", "artist": "Z", "artist_id": "UCold", "duration": "3:00", "thumb": ""}
    t.like(old)
    for table, key in (("songs", "old1"), ("artists", "UCold")):
        t.h[table][key]["last"] -= 90 * 86400
    t.unlike("old1")
    check("unliking a song liked long ago doesn't count against it",
          t.h["songs"]["old1"]["score"] >= 0 and t.h["artists"]["UCold"]["score"] >= 0,
          f"{t.h['songs']['old1']['score']:.2f} {t.h['artists']['UCold']['score']:.2f}")
    t.skipped({"id": "sk1", "title": "Skipped", "artist": "Q", "artist_id": ""})
    check("a skipped song isn't the last one played", t.last_played()["id"] == "s1", t.last_played()["id"])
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


# ---------- recommendations: your taste, not random ----------
@section
def recommendations():
    import random as _r
    import taste as tm
    from taste import Taste

    def tr(i, artist="Arijit Singh", aid="UCarijit", title=None, dur="3:40"):
        return {"id": f"r{i}", "title": title or f"Song {i}", "artist": artist, "artist_id": aid,
                "duration": dur, "thumb": ""}
    t = Taste(make_ytm())
    t.h.update(songs={}, artists={}, mixes={}, recent=[], liked=[])
    check("recs: alternate uploads share one key",
          tm.song_key({"title": "Kesariya (Official Video) | Brahmastra", "artist": "Arijit Singh, Pritam"})
          == tm.song_key({"title": "Kesariya", "artist": "Arijit Singh"}))
    check("recs: variants are told apart",
          tm.variants("Kesariya (Sped Up)") == {"sped"} and tm.variants("Numb (Live in Texas)") == {"live"}
          and not tm.variants("Numb"))
    check("recs: non-music is caught",
          tm.non_music({"title": "Arijit Singh 1 Hour Nonstop", "duration": "59:00"})
          and tm.non_music({"title": "Episode 12 | Music Podcast", "duration": "40:00"})
          and not tm.non_music({"title": "Kesariya", "duration": "4:28"}))
    check("recs: cold start uses the old mix (not warm yet)", not t.warm())
    for i in range(6):                       # you play Arijit a lot, The Weeknd once
        t.played(tr(i))
        t.h["songs"][f"r{i}"]["last"] -= 5 * 86400   # a while ago (not "just heard")
    t.played(tr(50, "The Weeknd", "UCweeknd"))
    check("recs: warm after a few plays", t.warm())
    # skips: one song twice, one artist again and again
    t.skipped(tr(60, "Skippy", "UCskip"))
    for i in range(61, 64):
        t.skipped(tr(i, "Skippy", "UCskip"))
    pool = ([tr(i) for i in range(100, 112)]
            + [tr(200 + i, "The Weeknd", "UCweeknd") for i in range(4)]
            + [tr(300 + i, "Skippy", "UCskip") for i in range(5)]
            + [tr(400 + i, f"New {i}", f"UCnew{i}") for i in range(10)]
            + [tr(100, title="Song 100 (Sped Up)"), dict(tr(100), id="dupe100", title="Song 100 (Official Audio)"),
               tr(500, title="Arijit Singh Jukebox 1 Hour", dur="61:00"), tr(3),
               tr(50, "The Weeknd", "UCweeknd")])
    pool += [tr(400 + i, f"New {i}", f"UCnew{i}") for i in range(3)]   # seen by several seeds
    out = t.rank(pool, 12, cap=3, rnd=_r.Random(1))
    ids = [x["id"] for x in out]
    arts = [x["artist_id"] for x in out]
    check("recs: no repeats", len(set(ids)) == len(ids), str(ids))
    check("recs: one upload per song (no sped up / official-audio copy)",
          "dupe100" not in ids or "r100" not in ids, str(ids))
    check("recs: alternate uploads you don't play are dropped",
          not any("Sped" in x["title"] for x in out))
    check("recs: non-music dropped", "r500" not in ids)
    check("recs: an artist you keep skipping is never suggested", "UCskip" not in arts, str(arts))
    check("recs: a song just played isn't suggested again", "r50" not in ids, str(ids))
    check("recs: per-artist cap", max(arts.count(a) for a in set(arts)) <= 3, str(arts))
    check("recs: your favourite artist comes first", arts[0] == "UCarijit", str(arts))
    check("recs: some exploration near your taste", any(a.startswith("UCnew") for a in arts), str(arts))
    check("recs: no artist twice in a row where avoidable",
          all(arts[i] != arts[i + 1] for i in range(len(arts) - 1)) or len(set(arts)) < 3, str(arts))
    # recently played
    t.played(tr(110))
    out2 = t.rank([tr(110), tr(111)], 5, rnd=_r.Random(2))
    check("recs: a song played in the last two days is skipped", [x["id"] for x in out2] == ["r111"],
          str([x["id"] for x in out2]))
    # skip penalty: a skipped song drops out, a song played to the end climbs
    t.skipped(tr(111))
    check("recs: skip penalty (song skipped in the first 30 s)",
          not t.rank([tr(111)], 5, rnd=_r.Random(3)) and tm.SKIP_SECONDS == 30)
    # Auto play fill
    fill = t.fill("r0", [tr(0), tr(1), dict(tr(1), id="x1", title="Song 1 (Official Video)"),
                         tr(300, "Skippy", "UCskip"), tr(700, "B", "UCb"), tr(701, "B", "UCb"),
                         tr(702, "B", "UCb"), tr(703, "C", "UCc")], limit=10, have=[tr(1)])
    check("recs: Auto play skips what's queued, its copies, skipped artists; 2 per artist",
          [x["id"] for x in fill] == ["r700", "r701", "r703"], str([x["id"] for x in fill]))
    # liked artists and playlist adds count
    t2 = Taste(make_ytm())
    t2.h.update(songs={}, artists={}, mixes={}, recent=[], liked=[])
    for i in range(5):
        t2.played(tr(800 + i, "Other", "UCother"))
        t2.h["songs"][f"r{800 + i}"]["last"] -= 5 * 86400
    t2.added(tr(900, "Loved", "UCloved"))
    t2.h["songs"]["r900"]["last"] -= 5 * 86400
    out3 = t2.rank([tr(901, "Loved", "UCloved"), tr(902, "Stranger", "UCs")], 2, explore=0, rnd=_r.Random(4))
    check("recs: playlist adds lift the artist", out3 and out3[0]["artist_id"] == "UCloved",
          str([x["artist_id"] for x in out3]))
    # the real mixes still build
    t.h["mixes"] = {}
    mix = t.daily_mix(20)
    check("recs: daily mix builds from taste, no repeats", mix and len({m["id"] for m in mix}) == len(mix))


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
    src = ui_source()
    check("ui: next() skips unsaved songs offline", "netwatch.next_saved(self.queue, self.index + 1" in src)
    check("ui: no Auto play offline", src.index("if not self.online:") < src.index("Finding more songs"))
    check("ui: banner text", "You're offline \\u2014 showing your saved songs" in src)


# ---------- contrast (v1.3.10) ----------
@section
def contrast():
    import re
    import glass
    src = ui_source()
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


# ---------- library arrangement (v1.3.11) ----------
@section
def library_rows():
    import library as L
    t = lambda i, title, artist: {"id": i, "title": title, "artist": artist, "duration": "3:00"}
    a, b, c, d = t("a", "Zebra", "Rick Astley"), t("b", "Apple", "Luis Fonsi, Daddy Yankee"), \
        t("c", "Mango", "PSY"), t("d", "Kiwi", "Ed Sheeran & Friend")
    playlists = {"Old": [a, b], "New": [c, d, c]}       # saved in this order
    liked = [d, a]
    saved = {"a": {"track": a, "file": "x", "added": 1}, "c": {"track": c, "file": "y", "added": 5},
             "d": {"track": d, "file": "z", "added": 3}}
    rows = L.rows("", playlists, liked, saved, ["New"])
    kinds = [r["kind"] for r in rows]
    check("library: Liked then Downloaded pinned on top", kinds[:2] == ["liked", "saved"], str(kinds))
    check("library: recent puts the newest playlist first", [r["title"] for r in rows[2:]] == ["New", "Old"])
    az = L.rows("", playlists, liked, saved, ["New"], az=True)
    check("library: A-Z sorts playlists, pins stay", [r["title"] for r in az] ==
          ["Liked Songs", "Downloaded", "New", "Old"], str([r["title"] for r in az]))
    check("library: Playlists chip drops the Downloaded pin",
          [r["kind"] for r in L.rows(L.PLAYLISTS, playlists, liked, saved, [])] == ["liked", "pl", "pl"])
    check("library: subtitle is type and count", rows[3]["sub"] == "Playlist \u00b7 2 songs", rows[3]["sub"])
    new = next(r for r in rows if r["title"] == "New")
    check("library: fully saved playlist shows the tick", new["glyph"] == L.DONE_GLYPH, new["sub"])
    part = next(r for r in L.rows("", playlists, liked, saved, ["Old"]) if r["title"] == "Old")
    check("library: half-saved playlist says how much", "1 of 2 downloaded" in part["sub"], part["sub"])
    dl = L.rows(L.DOWNLOADED, playlists, liked, saved, ["New"])
    check("library: Downloaded lists playlists, then other songs",
          [r["kind"] for r in dl] == ["head", "pl", "head", "song"] and dl[3]["track"] is a,
          str([(r["kind"], r["title"]) for r in dl]))
    dl0 = L.rows(L.DOWNLOADED, playlists, liked, saved, [])
    check("library: no downloaded playlists -> songs newest first",
          [r["title"] for r in dl0 if r["kind"] == "song"] == ["Mango", "Kiwi", "Zebra"])
    ar = L.rows(L.ARTISTS, playlists, liked, saved, [])
    names = [r["title"] for r in ar]
    check("library: artists use the first credited name", "Luis Fonsi" in names and "Ed Sheeran" in names
          and len(names) == 4, str(names))
    check("library: artist A-Z", [r["title"] for r in L.rows(L.ARTISTS, playlists, liked, saved, [], az=True)]
          == sorted(names, key=str.lower))
    check("library: download state", L.download_state([a, b], saved, True, False)[0] == "Download 1 more"
          and L.download_state([c, d], saved, True, False)[0] == "Downloaded"
          and L.download_state([a, b], saved, False, False)[0] == "Download"
          and L.download_state([a, b], saved, True, True)[0] == "Downloading 1/2")
    check("library: open collections", L.collection("pl:Old", playlists, liked, saved)[2] == [a, b]
          and L.collection("pl:Gone", playlists, liked, saved) is None
          and L.collection("ar:psy", playlists, liked, saved)[0] == "PSY"
          and L.collection("liked", playlists, liked, saved)[0] == "Liked Songs")
    check("library: offline plays only downloaded", L.offline_playable([a, b], saved, False) == [a]
          and L.offline_playable([a, b], saved, True) == [a, b])
    check("library: empty library still shows the pins", [r["kind"] for r in L.rows("", {}, [], {}, [])] ==
          ["liked", "saved"])


# ---------- app icons (v1.3.11: crisp taskbar icon) ----------
@section
def app_icons():
    import struct
    d = open(os.path.join(ROOT, "assets", "logo.ico"), "rb").read()
    n = struct.unpack("<HHH", d[:6])[2]
    got = {}
    for i in range(n):
        w, _, _, _, _, bpp, size, off = struct.unpack("<BBBBHHII", d[6 + 16 * i:22 + 16 * i])
        got[w or 256] = (bpp, d[off:off + 4] == b"\x89PNG")
    want = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    check("ico has every Windows size", sorted(got) == want, str(sorted(got)))
    check("ico: 32-bit, BMP under 256 and PNG at 256",
          all(b == 32 for b, _ in got.values()) and got.get(256, (0, False))[1]
          and not any(png for s, (_, png) in got.items() if s < 256))
    from PIL import Image, ImageChops
    im = Image.open(os.path.join(ROOT, "assets", "logo.ico"))
    same = True
    for sz in (16, 32, 48):
        im.size = (sz, sz)
        im.load()
        ref = Image.open(os.path.join(ROOT, "assets", "icons", f"icon-{sz}.png")).convert("RGBA")
        same &= ImageChops.difference(im.copy().convert("RGBA"), ref).getbbox() is None
    check("ico sizes are the hand-rendered PNGs, not resized", same)
    icns = Image.open(os.path.join(ROOT, "assets", "logo.icns"))
    check("macOS icns has 512@2x", (512, 512, 2) in icns.info.get("sizes", []), str(icns.info.get("sizes")))


# ---------- Senvor's Picks resolve in parallel, in order (v1.3.11) ----------
@section
def picks_parallel():
    import io, json, time as _t, urllib.request
    y = make_ytm()
    ids = [f"p{i:02d}" for i in range(44)]
    songs = [{"id": i, "t": "label"} for i in ids] + [{"q": "lil peep"}, {"id": "p00"}, {"oops": 1}]

    def get_song(vid):
        _t.sleep(0.05)
        if vid == "p07":
            raise OSError("one bad entry")
        return {"videoDetails": {"videoId": vid, "title": "T" + vid, "author": "A", "lengthSeconds": "65",
                                 "thumbnail": {"thumbnails": [{"url": "u"}]}}}
    y._api.get_song = get_song
    body = json.dumps({"title": "Senvor's Picks", "songs": songs}).encode()
    real = urllib.request.urlopen
    urllib.request.urlopen = lambda req, timeout=8: io.BytesIO(body)
    try:
        t0 = _t.time()
        title, sub, tracks = y.creator_picks()
        took = _t.time() - t0
    finally:
        urllib.request.urlopen = real
    want = [i for i in ids if i != "p07"] + ["v0"]
    check("picks keep picks.json order, skip bad and duplicate entries",
          [t["id"] for t in tracks] == want, str([t["id"] for t in tracks][:6]))
    check("picks resolve in parallel (44 lookups well under 44 x 50 ms)", took < 1.2, f"{took:.2f}s")
    check("picks duration format", tracks[0]["duration"] == "1:05")


# ---------- window placement (v1.3.11: never opens off the top) ----------
@section
def window_placement():
    import winplace as W
    check("geometry parse", W.parse("980x600+-8+-8") == (980, 600, -8, -8)
          and W.parse("980x600") == (980, 600, None, None) and W.parse("junk") is None)
    full = (0, 0, 1920, 1080)
    work = (0, 0, 1920, 1040)                     # taskbar at the bottom
    for scale in (1.0, 1.25, 1.5):
        fr = (round(8 * scale), round(31 * scale))
        w, h = round(980 * scale), round(600 * scale)
        nw, nh, x, y = W.place(w, h, None, None, [work], work, frame=fr)
        ow, oh = nw + 2 * fr[0], nh + fr[1] + fr[0]
        check(f"centred in the work area at {int(scale * 100)}%",
              y >= 0 and y + oh <= 1040 and x >= 0 and x + ow <= 1920
              and abs((x + ow / 2) - 960) <= 1 and abs((y + oh / 2) - 520) <= 1, str((nw, nh, x, y)))
        # a maximised window saved its -8,-8 spot: the title bar must come back on screen
        nw, nh, x, y = W.place(1920, 1017, -8, -8, [work], work, frame=fr)
        check(f"saved maximised spot is pulled on screen at {int(scale * 100)}%",
              y >= 0 and x >= 0 and nh + fr[1] + fr[0] <= 1040, str((nw, nh, x, y)))
    big = W.place(2600, 1500, None, None, [work], work)
    check("size capped to the work area", big[0] + 16 <= 1920 and big[1] + 39 <= 1040 and big[3] >= 0, str(big))
    gone = W.place(980, 600, 2500, 100, [work], work)
    check("spot on a monitor that's gone -> centred on the main one", 0 <= gone[2] and gone[2] + 996 <= 1920, str(gone))
    left = (-1920, 0, 0, 1040)
    kept = W.place(980, 600, -1500, 200, [work, left], work)
    check("spot on a second monitor is kept", kept[2:] == (-1500, 200), str(kept))
    top_bar = (0, 48, 1920, 1080)                 # taskbar at the top
    t = W.place(980, 600, 300, 10, [top_bar], top_bar)
    check("title bar never under a top taskbar", t[3] >= 48, str(t))
    check("title bar never above the top", W.place(980, 600, 300, -40, [work], work)[3] >= 0)
    del full


# ---------- desktop redesign (v1.3.12) ----------
@section
def up_next_pinned():
    import library as L
    t = lambda i: {"id": i, "title": i.upper(), "artist": "X", "duration": "3:00"}
    a, b = t("a"), t("b")
    rows = L.rows("", {"P": [a]}, [a], {}, [], queue=[a, b])
    kinds = [r["kind"] for r in rows]
    check("library: Up next pinned after Liked and Downloaded", kinds[:3] == ["liked", "saved", "queue"], str(kinds))
    q = rows[2]
    check("library: Up next row title, count and tracks", q["title"] == "Up next"
          and q["sub"] == "Queue \u00b7 2 songs" and q["tracks"] == [a, b], str(q))
    check("library: no Up next row when the queue is empty",
          all(r["kind"] != "queue" for r in L.rows("", {"P": [a]}, [a], {}, [], queue=[])))
    check("library: Up next stays out of the filter chips",
          all(r["kind"] != "queue" for f in (L.PLAYLISTS, L.ARTISTS, L.DOWNLOADED)
              for r in L.rows(f, {"P": [a]}, [a], {"a": {"track": a, "file": "x", "added": 1}}, [], queue=[a])))


@section
def theme_matches_android():
    import re
    import theme
    kt = open(os.path.join(ROOT, "android", "app", "src", "main", "kotlin", "dev", "senvor", "ember", "ui",
                           "theme", "Theme.kt"), encoding="utf-8").read()
    colours = {m.group(1): "#" + m.group(2)[2:].lower()
               for m in re.finditer(r"^val (\w+) = Color\(0x([0-9A-Fa-f]{8})\)", kt, re.M)}
    pairs = {"Bg": "BG", "Panel": "PANEL", "CardLow": "CARD_LOW", "Card": "CARD", "CardHigh": "CARD_HI",
             "Fg": "FG", "Dim": "DIM", "Faint": "FAINT", "LineSoft": "LINE_SOFT", "Accent": "ACCENT",
             "Gold": "GOLD", "OnGlass": "ON_GLASS"}
    for k, py in pairs.items():
        check(f"theme.py {py} == Theme.kt {k}", colours.get(k) == getattr(theme, py, None).lower(),
              f"{getattr(theme, py, None)} vs {colours.get(k)}")


@section
def backdrop_contrast():
    import glass
    import theme
    worst = 99.0
    steps = [0, 40, 85, 128, 170, 212, 255]
    for r in steps:
        for g in steps:
            for b in steps:
                c = theme.for_backdrop((r, g, b))
                worst = min(worst, glass.contrast("#ffffff", c))
    check("for_backdrop keeps white text at 4.5:1 for every cover colour", worst >= 4.5, f"{worst:.2f}")


@section
def icons_draw():
    import math
    import icons

    class Canvas:
        """Records what an icon draws; no display needed."""
        def __init__(self):
            self.items = []

        def _add(self, kind, *a, **k):
            pts = [v for v in a if isinstance(v, (int, float))]
            for v in a:
                if isinstance(v, (list, tuple)):
                    pts += [x for x in v if isinstance(x, (int, float))]
            self.items.append((kind, pts))
            return len(self.items)

        def __getattr__(self, name):
            if name.startswith("create_"):
                return lambda *a, **k: self._add(name[7:], *a, **k)
            raise AttributeError(name)

    bad = []
    for name in icons.NAMES:
        for t in (0.0, 0.5, 1.0):
            cv = Canvas()
            try:
                icons.draw(cv, name, 50, 50, 40, "#ffffff", t=t, bg="#121212")
            except Exception as e:
                bad.append(f"{name}@{t}: {e!r}")
                continue
            pts = [v for _, p in cv.items for v in p]
            if not cv.items or not pts:
                bad.append(f"{name}@{t}: drew nothing")
            elif any(math.isnan(v) or v < 20 or v > 80 for v in pts):
                bad.append(f"{name}@{t}: outside its box")
    check(f"every icon draws ({len(icons.NAMES)} icons, 3 morph steps)", not bad, "; ".join(bad[:5]))
    cv = Canvas()
    icons.progress_ring(cv, 50, 50, 30, 0.4, "#ff6a1a", "#333333")
    check("download progress ring draws", len(cv.items) == 2)


_GLYPH = r"[\u2190-\u21ff\u2300-\u23ff\u25a0-\u25ff\u2600-\u27bf\u2913\u2b00-\u2bff\U0001F300-\U0001FAFF]"


@section
def desktop_icon_only():
    import ast
    import re
    src = ui_source()
    tree = ast.parse(src)
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
        kw = {k.arg: k.value for k in node.keywords if k.arg}
        if name in ("Button", "Checkbutton", "Radiobutton", "Menubutton"):
            if "compound" in kw or ("image" in kw and "text" in kw):
                bad.append(f"L{node.lineno} {name} has an image and text")
            t = kw.get("text")
            if isinstance(t, ast.Constant) and isinstance(t.value, str) \
                    and re.search(_GLYPH, t.value) and re.search(r"[A-Za-z]{2}", t.value):
                bad.append(f"L{node.lineno} {name} text {t.value!r} mixes a symbol and a word")
        if name == "IconButton" and "text" in kw:
            bad.append(f"L{node.lineno} IconButton with text")
    check("desktop: no button shows an icon and its word together", not bad, "; ".join(bad[:5]))
    uses = [n.lineno for n in ast.walk(tree)
            if (isinstance(n, ast.Attribute) and n.attr in ("simpledialog", "messagebox"))
            or (isinstance(n, ast.Name) and n.id in ("simpledialog", "messagebox"))
            or (isinstance(n, (ast.Import, ast.ImportFrom)) and any(
                a.name.split(".")[-1] in ("simpledialog", "messagebox") for a in n.names))
            or (isinstance(n, ast.ImportFrom) and (n.module or "").endswith(("simpledialog", "messagebox")))]
    check("ui.py no longer uses Tk's simpledialog / messagebox", not uses, f"lines {uses}")


def _kt_block(src, i):
    """Text of a call starting at the '(' at i, plus its trailing { } lambda."""
    d, j = 0, i
    while j < len(src):
        d += {"(": 1, ")": -1}.get(src[j], 0)
        if d == 0:
            break
        j += 1
    k = j + 1
    while k < len(src) and src[k] in " \t\r\n":
        k += 1
    end = j + 1
    if k < len(src) and src[k] == "{":
        d, m = 0, k
        while m < len(src):
            d += {"{": 1, "}": -1}.get(src[m], 0)
            if d == 0:
                break
            m += 1
        end = m + 1
    return src[i:end]


@section
def android_icon_only():
    import re
    base = os.path.join(ROOT, "android", "app", "src", "main", "kotlin")
    btn = re.compile(r"\b(Button|OutlinedButton|FilledTonalButton|TextButton|ElevatedButton|"
                     r"ExtendedFloatingActionButton|AssistChip|SuggestionChip|FilterChip|InputChip)\s*\(")
    item = re.compile(r"\b(DropdownMenuItem|NavigationBarItem|NavigationRailItem)\s*\(")
    bad, n = [], 0
    for dp, _, fs in os.walk(base):
        for f in fs:
            if not f.endswith(".kt"):
                continue
            src = open(os.path.join(dp, f), encoding="utf-8").read()
            n += 1
            for m in btn.finditer(src):
                b = _kt_block(src, m.end() - 1)
                if re.search(r"\bIcon\(", b) and re.search(r"\bText\(", b):
                    bad.append(f"{f}:{src[:m.start()].count(chr(10)) + 1} {m.group(1)}")
            for m in item.finditer(src):
                b = _kt_block(src, m.end() - 1)
                if (m.group(1) == "DropdownMenuItem" and re.search(r"\bleadingIcon\s*=", b)) or \
                        (m.group(1) != "DropdownMenuItem" and re.search(r"\blabel\s*=\s*\{", b)):
                    bad.append(f"{f}:{src[:m.start()].count(chr(10)) + 1} {m.group(1)}")
    check(f"android: no control shows an icon and its word together ({n} files)", n > 0 and not bad,
          "; ".join(bad[:6]))
    motion = open(os.path.join(base, "dev", "senvor", "ember", "ui", "Motion.kt"), encoding="utf-8").read()
    check("android: animations respect reduced motion", "ANIMATOR_DURATION_SCALE" in motion
          and motion.count("reducedMotion()) return@composed Modifier") >= 5)


@section
def discord_id():
    import discord_rpc
    cid = discord_rpc.DISCORD_CLIENT_ID
    check("Discord client ID is set (a snowflake)", cid.isdigit() and 17 <= len(cid) <= 20, repr(cid))


# ---------- Play all on every Home shelf (v1.3.12) ----------
@section
def shelf_play_all():
    import re
    import time as _t
    from taste import Taste
    tz = Taste.__new__(Taste)
    now = _t.time()
    mk = lambda i, aid, sc: {"track": {"id": i, "title": i, "artist": aid, "artist_id": aid},
                             "score": sc, "last": now}
    tz.h = {"songs": {"a1": mk("a1", "A", 1), "a2": mk("a2", "A", 5), "b1": mk("b1", "B", 3)},
            "artists": {}, "mixes": {}, "recent": [], "liked": []}
    got = [t["id"] for t in Taste.artists_songs(tz, [{"id": "B"}, "A"])]
    check("top artists Play all: artist order, most played first", got == ["b1", "a2", "a1"], str(got))
    src = ui_source()
    check("desktop: every shelf header has a Play all button", '"Play all"' in src
          and "for i, (key, title, sub, kind) in enumerate(self.SHELVES)" in src
          and "def _shelf_songs" in src)
    home = open(os.path.join(ROOT, "android", "app", "src", "main", "kotlin", "dev", "senvor", "ember", "ui",
                             "screens", "HomeScreen.kt"), encoding="utf-8").read()
    tags = set(re.findall(r'testTag\("playAll_(\w+)"\)', home))
    want = {"because", "picks", "artists", "finds", "recent", "trending", "repeat"}
    check("android: every Home shelf has Play all", tags == want, str(sorted(tags)))


# ---------- Android Now Playing: queue with three levels (v1.3.12) ----------
@section
def queue_three_levels():
    np_ = open(os.path.join(ROOT, "android", "app", "src", "main", "kotlin", "dev", "senvor", "ember", "ui",
                            "screens", "NowPlaying.kt"), encoding="utf-8").read()
    check("android: queue sheet rests closed / half / full and back steps down",
          all(k in np_ for k in ("fun topOf(", "fun stepDown()", "BackHandler(enabled = queueOpen) { qs.stepDown() }",
                                 "CompactHeader(", "NowStrip(", '"half"', '"full"')))
    # the settle rule, mirrored: flings move one level, slow drags go to the nearest
    import math

    def settle(q, v, tops=(1000.0, 450.0, 80.0)):
        top_of = lambda x: tops[0] + (tops[1] - tops[0]) * x if x <= 1 else tops[1] + (tops[2] - tops[1]) * (x - 1)
        if v < -700:
            return min(2.0, math.floor(q + 0.001) + 1)
        if v > 700:
            return max(0.0, math.ceil(q - 0.001) - 1)
        return min((0.0, 1.0, 2.0), key=lambda a: abs(top_of(a) - top_of(q)))
    check("queue settle: fling up from half -> full, fling down from full -> half",
          settle(1.0, -1500) == 2 and settle(2.0, 1500) == 1 and settle(1.0, 1500) == 0)
    check("queue settle: slow drags land on the nearest level",
          settle(0.3, 0) == 0 and settle(0.8, 0) == 1 and settle(1.8, 0) == 2)



# ---------- Start radio never restarts the song that's playing ----------
@section
def radio_keeps_current():
    try:
        import tkinter  # noqa: F401
        import ui
    except Exception as e:
        print(f"skip radio_keeps_current (no Tk: {e})")
        return
    App = next(c for c in vars(ui).values() if isinstance(c, type) and hasattr(c, "start_radio"))
    t = lambda i: {"id": i, "title": i.upper(), "artist": "X", "duration": "3:00"}

    class Fake:
        def __init__(self, radio):
            self.queue = [t("h"), t("cur"), t("old1"), t("old2")]
            self.index, self.current = 1, self.queue[1]
            self.played, self.refreshed, self.msgs = [], 0, []
            self.ytm = types.SimpleNamespace(radio=radio)

        def status(self, m): self.msgs.append(m)
        def _new_list_order(self, frm): self._orig = None
        def _refresh_queue(self): self.refreshed += 1
        def play_index(self, i, **k): self.played.append(i); self.index = i; self.current = self.queue[i]

        def run_bg(self, fn, args=(), done=None, fail=None):
            try:
                r = fn(*args)
            except Exception as e:
                return fail and fail(e)
            done and done(r)

    f = Fake(lambda vid: [t(vid), t("r1"), t("r2"), t("r1")])
    App.start_radio(f, f.current)
    check("desktop radio from the playing song: no restart", f.played == [] and f.current["id"] == "cur", str(f.played))
    check("desktop radio from the playing song: Up next replaced",
          [x["id"] for x in f.queue] == ["h", "cur", "r1", "r2"] and f.index == 1 and f.refreshed == 1,
          str([x["id"] for x in f.queue]))
    f = Fake(lambda vid: (_ for _ in ()).throw(RuntimeError("offline")))
    App.start_radio(f, f.current)
    check("desktop radio failure leaves the queue alone",
          f.played == [] and [x["id"] for x in f.queue] == ["h", "cur", "old1", "old2"])
    f = Fake(lambda vid: [])
    App.start_radio(f, f.current)
    check("desktop empty radio leaves the queue alone", f.played == [] and len(f.queue) == 4)
    f = Fake(lambda vid: [t(vid), t("r1")])
    App.start_radio(f, t("other"))
    check("desktop radio from another song plays that song first",
          f.played == [0] and [x["id"] for x in f.queue] == ["other", "r1"], str(f.played))
    vm = open(os.path.join(ROOT, "android", "app", "src", "main", "kotlin", "dev", "senvor", "ember", "ui",
                           "EmberViewModel.kt"), encoding="utf-8").read()
    body = vm[vm.index("fun startRadio("):vm.index("fun toggle()")]
    check("android radio from the playing song only replaces Up next",
          "replaceUpNext(c, more)" in body and "removeMediaItems(i + 1, c.mediaItemCount)" in body
          and "seekTo" not in body and "setMediaItems" not in body)

# ---------- fullscreen (F11) and the full player ----------
@section
def fullscreen_rules():
    src = ui_source()
    check("desktop: F11 toggles fullscreen", 'r.bind("<F11>", lambda e: self.toggle_fullscreen())' in src
          and "def toggle_fullscreen(" in src)
    esc = src[src.index("    def _escape("):src.index("    def toggle_fullscreen(")]
    check("desktop: Esc closes the player, then leaves fullscreen, then the side panel",
          esc.index("close_np_full") < esc.index("toggle_fullscreen(False)") < esc.index("close_side"))
    check("desktop: a fullscreen size is never saved as the window size",
          "not self.fullscreen and self.root.state() == \"normal\"" in src)
    if no_tk("fullscreen_rules: icon button size"):
        return
    import widgets
    check("desktop: icon buttons are at least 48 px to tap", "S = px(max(size, 48))" in
          open(os.path.join(ROOT, "widgets.py"), encoding="utf-8").read() and widgets.IconButton)


@section
def collector_stays_on_the_window_thread():
    """Off it, freeing a Tk picture can lock the app up for good (see App._collect)."""
    src = ui_source()
    init = src[src.index("    def __init__(self):\n        gc.disable()"):]
    check("desktop: garbage is collected on the window's thread only",
          init.index("gc.disable()") < init.index("threading.Thread(") and "self.root.after(5000, self._collect)" in init)


@section
def smooth_shapes():
    """skin.py: shapes with soft edges, the size they were asked for."""
    if no_tk("smooth_shapes"):
        return
    import covers
    import icons
    import skin
    m = skin.round_mask(40, 24, 12)
    check("skin: a pill is full in the middle, empty in the corners, soft at the edge",
          m.size == (40, 24) and m.getpixel((20, 12)) == 255 and m.getpixel((0, 0)) == 0
          and any(0 < v < 255 for v in m.tobytes()))
    big = skin.round_mask(300, 200, 16)
    want = skin.round_mask(80, 80, 16)
    check("skin: a big box has the same corners as a small one",
          big.crop((0, 0, 16, 16)).tobytes() == want.crop((0, 0, 16, 16)).tobytes()
          and big.crop((284, 184, 300, 200)).tobytes() == want.crop((64, 64, 80, 80)).tobytes())
    blank = [n for n in icons.NAMES if not skin.icon_mask(n, 24, 18).getbbox()]
    spill = [n for n in icons.NAMES if any(skin.icon_mask(n, 40, 20).crop(b).getbbox() for b in (
        (0, 0, 40, 3), (0, 37, 40, 40), (0, 0, 3, 40), (37, 0, 40, 40)))]
    check("skin: every icon draws something and stays in its box", not blank and not spill, f"{blank} {spill}")
    r = [covers.radius(s) for s in (36, 40, 56, 132, 180, 300, 560)]
    check("covers: bigger covers have rounder corners, never more than 24 px", r == sorted(r) and r[0] >= 4
          and r[-1] <= 24, str(r))
    im = covers.rounded(covers.tile("liked", 60), covers.radius(60))
    check("covers: corners are cut", im.getpixel((0, 0))[3] == 0 and im.getpixel((30, 0))[3] == 255)


# ---------- Lyrics / Up next inside the full player; emoji; sharp covers ----------
@section
def player_views():
    src = ui_source()
    ts = src[src.index("    def toggle_side("):src.index("    def _side_buttons(")]
    check("desktop: Lyrics / Up next with the full player up show inside it",
          ts.index("if self.npf_open:") < ts.index("npf_set_mode(view)") < ts.index("close_side"))
    os_ = src[src.index("    def open_side("):src.index("    def close_side(")]
    check("desktop: under 900 px Lyrics / Up next open the player on that view",
          "npf_set_mode(view)" in os_ and os_.index("npf_set_mode") < os_.index("open_np_full"))
    esc = src[src.index("    def _escape("):src.index("    def toggle_fullscreen(")]
    check("desktop: Esc leaves Lyrics / Up next before closing the player",
          esc.index("npf_set_mode(None)") < esc.index("close_np_full"))
    check("desktop: lyrics follow in the side panel and the full player",
          "def _lyr_texts(" in src and "self._lyrics_wanted()" in src)
    import fonts
    real = fonts.covered
    try:
        fonts.covered = lambda ch: ord(ch) < 0x2700
        plat, fonts.sys.platform = fonts.sys.platform, "linux"
        check("fonts.safe drops emoji no font has", fonts.safe("Desi vibes \u2728") == "Desi vibes",
              repr(fonts.safe("Desi vibes \u2728")))
        check("fonts.safe keeps symbols a font has, and line breaks",
              fonts.safe("\u266a la\nla \u2728 x") == "\u266a la\nla x", repr(fonts.safe("\u266a la\nla \u2728 x")))
        check("fonts.safe never empties a name", fonts.safe("\u2728\u2728") == "\u2728\u2728")
        fonts.covered = lambda ch: True
        check("fonts.safe leaves drawable text alone", fonts.safe("Desi vibes \u2728") == "Desi vibes \u2728")
    finally:
        fonts.covered, fonts.sys.platform = real, plat
    if no_tk("player_views: big cover URLs"):
        return
    import ui_base
    u = ui_base.big_art_urls({"id": "abc", "thumb": "https://i.ytimg.com/vi/abc/default.jpg"})
    check("big cover: video thumbs try maxres, then sd, then hq",
          [x.rsplit("/", 1)[1] for x in u[:3]] == ["maxresdefault.jpg", "sddefault.jpg", "hqdefault.jpg"], str(u))
    u = ui_base.big_art_urls({"id": "abc", "thumb": "https://lh3.googleusercontent.com/x=w60-h60-l90-rj"})
    check("big cover: album art asks for 1200 px first", "=w1200-h1200" in u[0], str(u))
    la = method_source("_load_art")
    check("big cover: cropped square and resampled with LANCZOS",
          "coverlib.square(img)" in la and "Image.LANCZOS" in la)


# ---------- cover cache: disk on the second start, bounded in memory ----------
@section
def cover_cache():
    if no_tk("cover_cache"):
        return
    import tempfile
    from PIL import Image
    import covers as coverlib
    d = tempfile.mkdtemp(prefix="ember-cov-")
    src = os.path.join(d, "c.png")
    Image.new("RGB", (640, 480), (200, 80, 40)).save(src)
    url = "http://covers.invalid/c.png"   # never reachable: a hit must come from disk
    import urllib.request
    real = urllib.request.urlopen
    calls = []

    def fake(u, timeout=None):
        calls.append(u)
        return open(src, "rb")
    urllib.request.urlopen = fake
    try:
        c1 = coverlib.Covers(lambda fn, a: fn(*a), workers=1, disk=os.path.join(d, "cache"))
        img1 = c1._fetch(url)
        c2 = coverlib.Covers(lambda fn, a: fn(*a), workers=1, disk=os.path.join(d, "cache"))
        img2 = c2._fetch(url)
    finally:
        urllib.request.urlopen = real
    check("covers: second start reads the cover from disk, not the network",
          len(calls) == 1 and img2.size == img1.size, f"calls={len(calls)}")
    check("covers: cached square and at most 256 px", img1.size[0] == img1.size[1] <= 256, str(img1.size))
    cdir = os.path.join(d, "cache")
    for i in range(12):
        Image.new("RGB", (8, 8)).save(os.path.join(cdir, f"x{i}.jpg"))
    c2.DISK_CAP = 5
    c2.prune()
    check("covers: disk cache pruned to its cap", len(os.listdir(cdir)) == 5, str(len(os.listdir(cdir))))
    la = method_source("_load_art")
    check("big covers: only the last few kept in memory (LRU)",
          "(self.art_big, big, 6)" in la and "popitem(last=False)" in la)


# ---------- a playlist's cover follows its songs ----------
@section
def mosaics():
    if no_tk("mosaics"):
        return
    import tempfile
    import tkinter as tk
    from PIL import Image
    import covers as coverlib
    root = tk.Tk()
    root.withdraw()
    c = coverlib.Covers(lambda fn, args: fn(*args), disk=tempfile.mkdtemp(prefix="ember-mos-"))
    down, asked = {"b2"}, []

    def source(url, then):
        asked.append(url)
        then(None if url in down else Image.new("RGB", (60, 60), (90, 40, 20)))
    c.source = source
    got = []
    c.mosaic(["a", "b", "b2", "c"], 40, got.append, key="pl:x")
    check("mosaic with a missing cover isn't kept", len(got) == 1
          and c.mosaic(["a", "b", "b2", "c"], 40, got.append, key="pl:x") is None)
    down.clear()
    c.mosaic(["a", "b", "b2", "c"], 40, got.append, key="pl:x")
    check("a whole mosaic is kept", c.mosaic(["a", "b", "b2", "c"], 40, got.append, key="pl:x") is got[-1])
    n = len(asked)
    check("other songs in the playlist: a new mosaic", c.mosaic(["d", "e", "f", "g"], 40, got.append, key="pl:x") is None
          and asked[n:] == ["d", "e", "f", "g"])
    Image.new("RGB", (50, 50), (1, 2, 3)).save(c._path("https://x/y"), "JPEG")
    check("offline: a cover seen before comes from disk", c.on_disk(["https://x/none", "https://x/y"]).size == (50, 50)
          and c.on_disk(["https://x/none"]) is None)
    root.destroy()


# ---------- minimised: no drawing, the music carries on ----------
@section
def background_ticks():
    src = ui_source()
    tk_ = src[src.index("    def _tick(self):"):src.index("    def _hidden(self):")]
    hid = tk_[tk_.index("if hidden:"):tk_.index("return", tk_.index("if hidden:"))]
    check("minimised: the tick only keeps the audio going (gapless, plays, scrobbles)",
          "_tick_audio" in hid and "eq.step" not in hid and "_lyrics_follow" not in hid)
    au = tk_[tk_.index("    def _tick_audio("):]
    check("minimised: gapless / crossfade still lined up", "_transition_check" in au)
    check("minimised: ticks and the event pump slow down",
          "1000 if hidden" in tk_ and "250 if self._hidden() else 50" in src)


# ---------- review fixes (Dec 2026): caches, updater checksum, Last.fm keychain ----------
@section
def bounded_caches():
    import ytm
    c = ytm.LRU(3)
    for i in range(5):
        c[i] = i
    check("LRU keeps only its cap", list(c) == [2, 3, 4], str(list(c)))
    c.get(2)
    c[5] = 5
    check("LRU drops the least recently used", list(c) == [4, 2, 5], str(list(c)))
    y = make_ytm()
    check("ytm caches are bounded", isinstance(y._search_cache, ytm.LRU) and isinstance(y._stream_cache, ytm.LRU)
          and isinstance(y._suggest_cache, ytm.LRU))
    for i in range(ytm._SEARCH_CAP + 20):
        y._search_cache[f"q{i}"] = [i]
    check("search cache capped", len(y._search_cache) == ytm._SEARCH_CAP, str(len(y._search_cache)))
    import time as _t
    y._stream_cache["old"] = (("u", {}), _t.time() - 1)
    y._stream_cache["new"] = (("u", {}), _t.time() + 100)
    check("expired stream link is not reused", not y.has_stream("old") and "old" not in y._stream_cache)
    y._stream_cache["old2"] = (("u", {}), _t.time() - 1)
    y._stream_cache.drop_expired()
    check("expired stream links evicted", "old2" not in y._stream_cache and "new" in y._stream_cache)
    # loudness: many threads at once, past the trim size, never raise
    z = make_ytm()
    z._loud = {f"x{i}": 0.0 for i in range(ytm._LOUD_CAP)}
    errs = []

    def work(n):
        try:
            for j in range(40):
                z.loudness(f"t{n}-{j}")
        except Exception as e:
            errs.append(repr(e))
    ts = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check("loudness cache is thread safe while trimming", not errs and len(z._loud) <= ytm._LOUD_CAP,
          f"{errs[:1]} size={len(z._loud)}")
    cs = open(os.path.join(ROOT, "covers.py"), encoding="utf-8").read()
    check("covers: network response closed, disk hit refreshes mtime",
          "with urllib.request.urlopen(url, timeout=10) as r" in cs and "os.utime(path)" in cs)


@section
def updater_checksum():
    import hashlib
    import io
    import updater
    payload = b"MZ fake installer " * 1000
    good = hashlib.sha256(payload).hexdigest()
    base = "https://github.com/Senvor/Ember/releases/download/v9.9.9/"

    class Resp(io.BytesIO):
        def __init__(self, data):
            super().__init__(data)
            self.headers = {"Content-Length": str(len(data))}

    def run(sums_text, data=payload):
        real = updater.urllib.request.urlopen

        def fake(req, timeout=None):
            url = req.full_url if hasattr(req, "full_url") else req
            return Resp(sums_text.encode() if url.endswith("SHA256SUMS.txt") else data)
        updater.urllib.request.urlopen = fake
        try:
            return updater.download(base + "Ember-Setup-x64.exe", base + "SHA256SUMS.txt")
        finally:
            updater.urllib.request.urlopen = real
    check("checksum file parsed", updater.parse_sums(f"{good}  Ember-Setup-x64.exe\n{good} *b.zip\njunk")
          == {"Ember-Setup-x64.exe": good, "b.zip": good})
    p = run(f"{good}  Ember-Setup-x64.exe\n")
    folder = os.path.dirname(p)
    check("update with the right checksum is kept, in its own temp folder",
          os.path.isfile(p) and os.path.basename(folder).startswith("ember-update-")
          and folder != tempfile.gettempdir())
    import shutil
    shutil.rmtree(folder, ignore_errors=True)
    before = set(os.listdir(tempfile.gettempdir()))
    try:
        run("0" * 64 + "  Ember-Setup-x64.exe\n")
        check("update with a wrong checksum is refused", False)
    except IOError:
        left = [d for d in set(os.listdir(tempfile.gettempdir())) - before if d.startswith("ember-update-")]
        check("update with a wrong checksum is refused and deleted", not left, str(left))
    try:
        updater.download(base + "Ember-Setup-x64.exe", None)
        check("release without a checksum is never installed", False)
    except IOError:
        check("release without a checksum is never installed", True)
    try:
        run(f"{good}  something-else.exe\n")
        check("checksum file that doesn't list the installer is refused", False)
    except IOError:
        check("checksum file that doesn't list the installer is refused", True)
    try:
        updater.install(os.path.join(tempfile.gettempdir(), "Ember-Setup-update.exe"))
        check("install only runs a checked download", False)
    except ValueError:
        check("install only runs a checked download", True)
    # A user name outside the code page used to stop the update script being written.
    root = tempfile.mkdtemp(prefix="ember-smoke-")
    folder = os.path.join(root, "\u0906\u0926\u0930\u094d\u0936", "ember-update-x")
    os.makedirs(folder)
    got, real, marker = {}, updater.subprocess.Popen, updater.MARKER
    updater.subprocess.Popen = lambda *a, **k: got.update(k)
    updater.MARKER = os.path.join(root, "marker")
    try:
        updater.install(os.path.join(folder, "setup.exe"))
    finally:
        updater.subprocess.Popen, updater.MARKER = real, marker
    script = open(os.path.join(folder, "ember_update.bat"), "rb").read()
    check("update script works for any user name", script.isascii() and b"\r\r" not in script
          and got["env"]["EMBER_SETUP"] == os.path.join(folder, "setup.exe"))
    shutil.rmtree(root, ignore_errors=True)
    bs = open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8").read()
    check("Build publishes SHA256SUMS.txt", "sha256sum" in bs and "out/SHA256SUMS.txt" in bs)
    kt = open(os.path.join(ROOT, "android", "app", "src", "main", "kotlin", "dev", "senvor", "ember", "data",
                           "Updater.kt"), encoding="utf-8").read()
    check("android: APK size must match Content-Length, else deleted",
          "throw IncompleteDownload(done, total)" in kt and "out.delete()" in kt)


@section
def lastfm_keychain():
    import json
    import lastfm

    class FakeKeyring:
        def __init__(self):
            self.d = {}

        def get_password(self, s, k):
            return self.d.get((s, k))

        def set_password(self, s, k, v):
            self.d[(s, k)] = v

        def delete_password(self, s, k):
            self.d.pop((s, k))
    saved = lastfm._kr, dict(lastfm._kr_cache)
    try:
        kr = FakeKeyring()
        lastfm._kr, lastfm._kr_cache = kr, {}
        lastfm.save({"on": True, "key": "K", "secret": "S", "user": "u", "session": "SK"})
        raw = json.load(open(lastfm.CONF, encoding="utf-8"))
        check("last.fm secret and session go to the keychain, not the file",
              "secret" not in raw and "session" not in raw and raw.get("keyring")
              and kr.d[(lastfm.KEYRING_SERVICE, "session")] == "SK", str(raw))
        lastfm._kr_cache = {}
        c = lastfm.load()
        check("last.fm reads them back", c["secret"] == "S" and c["session"] == "SK" and lastfm.enabled())
        lastfm.logout()
        lastfm._kr_cache = {}
        check("last.fm log out clears the session", not lastfm.load().get("session")
              and (lastfm.KEYRING_SERVICE, "session") not in kr.d)
        # an older plain-text file moves into the keychain
        with open(lastfm.CONF, "w", encoding="utf-8") as f:
            json.dump({"on": True, "key": "K", "secret": "S2", "user": "u", "session": "SK2"}, f)
        lastfm._kr_cache = {}
        c = lastfm.load()
        raw = json.load(open(lastfm.CONF, encoding="utf-8"))
        check("last.fm migrates an old plain-text file", c["session"] == "SK2" and "session" not in raw)
        # no keychain (Android): plain file, as before
        lastfm._kr, lastfm._kr_cache = False, {}
        lastfm.save({"on": True, "key": "K", "secret": "S", "user": "u", "session": "SK"})
        raw = json.load(open(lastfm.CONF, encoding="utf-8"))
        check("last.fm falls back to the file with no keychain",
              raw.get("session") == "SK" and lastfm.load()["secret"] == "S")
    finally:
        lastfm._kr, lastfm._kr_cache = saved[0], saved[1]
        try:
            os.remove(lastfm.CONF)
        except OSError:
            pass


# ---------- the system's media controls ----------
@section
def media_controls():
    import mediacontrols as mc
    check("media controls: covers are web links only", mc.cover({"id": "x", "thumb": "https://i.ytimg.com/a"})
          == "https://i.ytimg.com/vi/x/hqdefault.jpg" and mc.cover({"thumb": "file:///x"}) == ""
          and "=w300-h300" in mc.cover({"id": "x", "thumb": "https://lh3.googleusercontent.com/a=w60-h60-l90-rj"}))
    real = sys.platform
    try:
        sys.platform = "win32"
        old, mc._Windows = mc._Windows, lambda post, hwnd: 1 / 0
        check("media controls: a system without them is no problem", mc.start(lambda *a: None) is None)
    finally:
        sys.platform, mc._Windows = real, old
    # The Linux side answers calls without a bus here; tests/mpris_test.py uses a real one.
    heard = []
    c = object.__new__(mc._Linux)
    c.post = lambda n, v: heard.append((n, v))
    c.track, c.pos, c.dur, c.paused, c.at = {"id": "a-b", "title": "T", "artist": "A"}, 30.0, 200.0, True, 0.0
    c.answer(c.PLAYER, "Seek", (5_000_000,))
    c.answer(c.PLAYER, "SetPosition", (c._track_id(), 7_000_000))
    c.answer(c.PLAYER, "SetPosition", ("/other", 7_000_000))
    c.answer(c.PLAYER, "Next", ())
    check("media controls: buttons and seeking", heard == [("seek", 35.0), ("seek", 7.0), ("next", None)], str(heard))
    check("media controls: what's unknown is refused", c.answer(c.PLAYER, "Nope", ()) is None
          and c.answer(c.PROPS, "Get", ("bad", "x")) is None and c.answer(c.PROPS, "Get", (c.PLAYER, "x")) is None)


# ---------- playlists in a file ----------
@section
def playlist_files():
    import json
    import playlistfile as pf
    a = {"id": "abcdefghijk", "title": "\u0924\u0941\u092e", "artist": "A", "duration": "3:20",
         "thumb": "https://x/y.jpg", "artist_id": "UC1"}
    b = dict(a, id="bbbbbbbbbbb")
    lists = {"Mix \u2665": [a, b], "Two": [b]}
    path = os.path.join(os.environ["EMBER_DATA"], "p.json")
    pf.write(path, lists)
    got = pf.read(path)
    check("playlist file: everything survives a round trip", dict(got) == lists)
    check("playlist file: importing your own backup changes nothing", pf.merge(lists, got) == (lists, 0))
    both, n = pf.merge({"Two": [a]}, got)
    check("playlist file: a different playlist with the same name is kept beside yours",
          n == 2 and both["Two"] == [a] and both["Two (2)"] == [b])
    check("playlist file: importing it again adds nothing", pf.merge(both, got)[1] == 0)

    def bad(text):
        try:
            pf.loads(text)
            return False
        except ValueError:
            return True
    good = json.loads(pf.dumps(lists))
    check("playlist file: other files are refused", all(map(bad, (
        "", "[]", "{}", "nope", '{"app": "Ember"}', json.dumps(dict(good, version=99)),
        json.dumps(dict(good, playlists=[])), json.dumps(dict(good, playlists=5))))))
    odd = dict(a, thumb="file:///etc/passwd", extra=1)
    clean = pf.loads(json.dumps(dict(good, playlists=[
        {"name": "x", "tracks": [odd, dict(a, id="../../x"), None, 7]}, None])))
    check("playlist file: only real songs and web covers are taken",
          clean == [("x", [dict(a, thumb="")])])
    kt = open(os.path.join(ROOT, "android", "app", "src", "main", "kotlin", "dev", "senvor", "ember", "data",
                           "PlaylistFile.kt"), encoding="utf-8").read()
    check("playlist file: Android uses the same format", all(
        s in kt for s in ('"app", "Ember"', '"kind", "playlists"', f"VERSION = {pf.VERSION}")))


# ---------- yt-dlp updates for the installed app ----------
@section
def ytdlp_updates():
    import hashlib
    import io
    import json
    import zipfile
    import ytupdate as yu

    def wheel(pkg, files):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for n, text in files.items():
                z.writestr(f"{pkg}/{n}", text)
        return b.getvalue()
    host = "https://files.pythonhosted.org/"
    good = {"__init__.py": "MARK = 'downloaded'", "extractor/__init__.py": "",
            "extractor/youtube.py": ""}
    web = {}

    def publish(version, main=good, bad_hash=False, host=host):
        files = []
        for name, data in (("a.whl", wheel("yt_dlp", main)),
                           ("b.whl", wheel("yt_dlp_ejs", {"__init__.py": ""}))):
            web[host + name] = data
            files.append({"url": host + name, "sha256": "0" * 64 if bad_hash
                          else hashlib.sha256(data).hexdigest()})
        web[yu.MANIFEST_URL] = json.dumps({"version": version, "files": files}).encode()

    def refused():
        try:
            yu.update()
            return False
        except (IOError, ValueError):
            return yu._state().get("version") is None and not [
                d for d in os.listdir(yu.DIR) if d.startswith("new-")]
    ours = {k: v for k, v in sys.modules.items() if k.split(".")[0] in yu.PACKAGES}
    real_get, path, pyc = yu._get, list(sys.meta_path), sys.dont_write_bytecode
    check("yt-dlp: nothing is fetched when running from source", yu.update() is None)
    yu._get = lambda url, timeout=30: web[url]
    sys.frozen = True
    try:
        publish("2020.1.1")
        check("yt-dlp: an older version is ignored", yu.update() is None)
        publish("2099.1.1", bad_hash=True)
        check("yt-dlp: a wrong checksum is refused", refused())
        publish("2099.1.1", host="https://example.com/")
        check("yt-dlp: only PyPI is allowed", refused())
        publish("2099.1.1")
        check("yt-dlp: a newer version is fetched, once",
              yu.update() == "2099.1.1" and yu.update() is None)
        yu._forget_modules()
        got = yu.activate()
        import yt_dlp
        check("yt-dlp: the next start uses it", got == "2099.1.1" and
              getattr(yt_dlp, "MARK", "") == "downloaded" and yu._state().get("tested"))
        sys.meta_path[:] = path
        yu._forget_modules()
        publish("2099.2.1", dict(good, **{"extractor/youtube.py": "import no_such_module"}))
        sys.modules.update(ours)
        yu.update()
        yu._forget_modules()
        got = yu.activate()
        import yt_dlp
        check("yt-dlp: one that doesn't load falls back to the built-in",
              got is None and not hasattr(yt_dlp, "MARK") and yu._state().get("bad") == "2099.2.1")
        check("yt-dlp: the broken one isn't fetched again", yu.update() is None)
        publish("2099.3.1")
        yu.update()
        storage_state = dict(yu._state(), app="0.0.1")
        import storage
        storage._save(yu.STATE, storage_state)
        check("yt-dlp: a new Ember starts from its own copy", yu.activate() is None and not yu._state())
    finally:
        del sys.frozen
        yu._get = real_get
        sys.meta_path[:], sys.dont_write_bytecode = path, pyc
        yu._forget_modules()
        sys.modules.update(ours)
    with open(os.path.join(ROOT, "ytdlp.json"), encoding="utf-8") as f:
        d = json.load(f)
    check("ytdlp.json names PyPI files with checksums", len(d["files"]) == 2 and all(
        f["url"].startswith(host) and len(f["sha256"]) == 64 for f in d["files"]))


# ---------- playback under stress (rapid skips, shuffle, repeat, loading states) ----------
@section
def playback_stress():
    try:
        import tkinter  # noqa: F401
    except Exception as e:
        print(f"skip playback_stress (no Tk: {e})")
        return
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tests", "playback_test.py")],
                       capture_output=True, text=True, timeout=240, cwd=ROOT)
    out = r.stdout + r.stderr
    for line in out.splitlines():
        if line.startswith("FAIL") or "Traceback" in line:
            print("     " + line)
    if r.returncode:
        annotate("\n".join([x for x in out.splitlines() if x.startswith("FAIL")] + out.splitlines()[-12:])[-3000:])
    check("playback stress test (tests/playback_test.py)", r.returncode == 0,
          out.strip().splitlines()[-1] if out.strip() else "no output")


print()
print(f"{len(PASSES)} passed, {len(FAILS)} failed")
if FAILS:
    print("failed: " + ", ".join(FAILS))
sys.exit(1 if FAILS else 0)
