"""Playback stress test of the desktop app with a fake mpv (no audio, no internet).

    python tests/playback_test.py          (Linux: xvfb-run -a python tests/playback_test.py)

Stream lookups take a random 30-400 ms on worker threads, so their answers come
back out of order, the way they do with YouTube. Checks:
- 10 nexts in 1 s: the old song stops at once, only the song landed on starts,
  nothing stale starts afterwards, and it does start (never silence)
- queue picks in a burst, prev/next mixed, a stale stream error never skips
- shuffle: current song first, every song once, prev/next walk the order, off
  restores the original order from the current song, edits survive
- repeat one / all / off at the end of the queue, pause and seek while loading,
  the play/pause icon following the player
Exit code 1 on any failure.
"""
import os
import random
import sys
import tempfile
import threading
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ["EMBER_DATA"] = tempfile.mkdtemp(prefix="ember-play-")
sys.argv = [os.path.join(ROOT, "main.py")]

LOG = []          # ("play", url) / ("stop",) / ("pause", bool) / ("seek", s), in order
LOCK = threading.Lock()


def log(*e):
    with LOCK:
        LOG.append(e)


m = types.ModuleType("mpv")


class MPV:
    def __init__(self, **k):
        self._pause, self.volume, self.time_pos, self.duration = False, 70, 0.0, 0.0
        self.url = None
        self._cb = {}

    def event_callback(self, name):
        def reg(fn):
            self._cb[name] = fn
            return fn
        return reg

    @property
    def pause(self):
        return self._pause

    @pause.setter
    def pause(self, v):
        self._pause = bool(v)
        log("pause", bool(v))

    def command(self, *a): pass

    def play(self, url):
        self.url, self.time_pos, self.duration = url, 0.0, 200.0
        log("play", url)

    def stop(self):
        self.url, self.time_pos, self.duration = None, 0.0, 0.0
        log("stop")

    def terminate(self): pass

    def seek(self, s, **k):
        self.time_pos = s
        log("seek", s)

    def __setitem__(self, k, v): pass


m.MPV = MPV
m.MpvEventEndFile = types.SimpleNamespace(EOF=0, ERROR=4)
sys.modules["mpv"] = m

import ytm      # noqa: E402
import updater  # noqa: E402
import netwatch  # noqa: E402
import lastfm   # noqa: E402
import taste    # noqa: E402


def track(i):
    return {"id": f"v{i:02d}", "title": f"Song {i}", "artist": "A", "duration": "3:20", "thumb": ""}


T = [track(i) for i in range(20)]
BAD = set()
ANSWER = threading.Event()   # cleared: stream lookups wait, so a test decides when they answer
ANSWER.set()


def slow_stream(self, vid, force=False, wanted=None):
    time.sleep(random.uniform(0.03, 0.4))
    ANSWER.wait(10)
    if vid in BAD:
        raise OSError("Video unavailable")
    return ("url:" + vid, {})


real_stream = ytm.YTM.stream_url
ytm.YTM.stream_url = slow_stream
ytm.YTM.has_stream = lambda self, vid: False
ytm.YTM.loudness = lambda self, vid: None
ytm.YTM.related = lambda self, vid, limit=15: []
ytm.YTM.trending_artists = lambda self, c="GB": []
ytm.YTM.creator_picks = lambda self: ("", "", [])
taste.Taste.daily_mix = lambda self, size=30: []
taste.Taste.new_finds = lambda self, size=25: []
taste.Taste.trending_india = lambda self, *a, **k: []
updater.check = lambda: None
netwatch.NetWatch.start = lambda self: None
lastfm.flush = lambda: None

import urllib.request  # noqa: E402


def no_net(*a, **k):
    raise OSError("the test has no internet")


urllib.request.urlopen = no_net
import ui  # noqa: E402

app = ui.App()
r = app.root
FAILS, PASSES = [], []


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""), flush=True)


def pump(sec):
    """Run the Tk loop for `sec` seconds (background results land through it)."""
    end = time.time() + sec
    while time.time() < end:
        r.update()
        time.sleep(0.005)


def plays_since(k):
    with LOCK:
        return [e[1] for e in LOG[k:] if e[0] == "play"]


def mark():
    with LOCK:
        return len(LOG)


def settle():
    """Until no request is loading (max 3 s)."""
    t0 = time.time()
    while (app._loading or app._play_job) and time.time() - t0 < 3:
        pump(0.02)
    pump(0.1)


def start(q, i=0):
    app.shuffle = False
    app._orig = None
    app.repeat = "off"
    app.queue = list(q)
    app.play_index(i)
    settle()


def playing_url():
    return app.player.deck.url


try:
    pump(0.5)
    random.seed(7)

    # ---- 10 nexts in 1 s ----
    start(T[:15])
    k = mark()
    for _ in range(10):
        app.next()
        pump(0.1)
    with LOCK:
        first = LOG[k] if len(LOG) > k else None
    check("rapid skips: the old song stops at the first press", first == ("stop",), str(first))
    settle()
    pump(0.6)
    want = "url:" + app.current["id"]
    p = plays_since(k)
    check("rapid skips: lands on song 10", app.index == 10, str(app.index))
    check("rapid skips: the song landed on plays", playing_url() == want, f"{playing_url()} != {want}")
    check("rapid skips: no stale song started after the last press", p[-1:] == [want] and p.count(want) == 1, str(p))
    check("rapid skips: far fewer lookups started than presses (debounced)", len(p) <= 3, str(p))

    # ---- queue picks in a burst, mixed with prev ----
    # The first pick starts loading at once. Its answer is held until the last pick is
    # made, so on any PC it comes too late and has to be dropped.
    ANSWER.clear()
    k = mark()
    for i in (3, 7, 1, 12):
        app.play_index(i)
        pump(0.05)
    app.prev()
    ANSWER.set()
    settle()
    pump(0.6)
    want = "url:" + T[11]["id"]
    check("burst of picks + prev: the last one plays", app.index == 11 and playing_url() == want,
          f"{app.index} {playing_url()}")
    check("burst of picks: only the last one ever started", plays_since(k) == [want], str(plays_since(k)))

    # ---- a stale "unavailable" error must not skip the song now playing ----
    BAD.add(T[2]["id"])
    start(T[:15], 0)
    app.play_index(2)            # will fail later...
    pump(0.01)
    app._play_at = 0             # ...but we move on before it answers (no debounce)
    app.play_index(5)
    settle()
    pump(0.6)
    check("a stale stream error doesn't skip", app.index == 5 and playing_url() == "url:" + T[5]["id"],
          f"{app.index} {playing_url()}")
    BAD.clear()

    # ---- an end-of-file from the old song right after a skip is ignored ----
    start(T[:15], 4)
    app.next()
    app._track_ended()
    settle()
    check("late end-of-file after a skip doesn't skip twice", app.index == 5, str(app.index))

    # ---- shuffle ----
    start(T[:12], 3)
    cur = app.current
    orig = list(app.queue)
    app.toggle_shuffle()
    settle()
    check("shuffle on: the current song stays and comes first", app.queue[0] is cur and app.index == 0)
    check("shuffle on: same songs, each once", sorted(id(x) for x in app.queue) == sorted(id(x) for x in orig))
    check("shuffle on: the song keeps playing (no restart)", playing_url() == "url:" + cur["id"])
    order = list(app.queue)
    seen = [app.current["id"]]
    for _ in range(len(order) - 1):
        app._play_at = 0
        app.next()
        settle()
        seen.append(app.current["id"])
    check("shuffle: next walks the shuffled order", seen == [x["id"] for x in order])
    check("shuffle: no repeats until every song has played", len(set(seen)) == len(order))
    app._play_at = 0
    app.player.deck.time_pos = 0.0
    app.prev()
    settle()
    check("shuffle: previous follows the shuffled order", app.current is order[-2])
    check("shuffle: order made once (unchanged by next / previous)", app.queue == order)
    # edits while shuffled
    extra = track(90)
    app.enqueue([extra])
    nxt = track(91)
    app.play_next(nxt)
    gi = next(i for i, x in enumerate(app.queue) if x is not app.current and x is not extra and x is not nxt)
    gone = app.queue[gi]
    app.q_tree.selection_set(str(gi))
    app.remove()                 # the app's own remove (keeps the index right)
    here = app.current
    app.toggle_shuffle()
    settle()
    want_order = [x for x in orig if x is not gone]
    want_order.insert(want_order.index(here) + 1, nxt)
    want_order.append(extra)
    check("shuffle off: original order back, with the edits made meanwhile",
          [x["id"] for x in app.queue] == [x["id"] for x in want_order],
          str([x["id"] for x in app.queue]))
    check("shuffle off: carries on from the current song", app.queue[app.index] is here)
    # Shuffle a playlist turns shuffle on and starts inside it
    app.play_list(T[:8], 0, shuffle=True)
    settle()
    check("Shuffle on a list turns shuffle on, current first",
          app.shuffle and app.index == 0 and len(app.queue) == 8 and app._orig is not None)
    app.toggle_shuffle()
    check("shuffle off after Shuffle-a-list: the list's own order", [x["id"] for x in app.queue] ==
          [x["id"] for x in T[:8]])

    # ---- repeat ----
    start(T[:3], 2)
    app.repeat = "one"
    app._play_at = 0
    k = mark()
    app._track_ended()
    settle()
    check("repeat one: the same song again", app.index == 2 and plays_since(k) == ["url:" + T[2]["id"]])
    app.repeat = "all"
    app._play_at = 0
    app._track_ended()
    settle()
    check("repeat all: wraps to the first song", app.index == 0)
    start(T[:3], 2)
    app._play_at = 0
    app._track_ended()          # end of the queue, no related songs: stops
    pump(0.5)
    check("end of queue: stops, icon shows Play", app._ended and app.play_btn.icon == "play")
    k = mark()
    app.toggle()
    settle()
    check("end of queue: Play starts the last song again",
          plays_since(k) == ["url:" + T[2]["id"]] and app.play_btn.icon == "pause")

    # Auto play's songs arrive after another song was picked: the pick stays
    start(T[:3], 2)
    ytm.YTM.related = lambda self, vid, limit=15: time.sleep(0.6) or [track(95)]
    app.next()
    app._play_at = 0
    app.play_index(0)
    settle()
    pump(0.8)
    check("late Auto play never replaces the song you picked", app.index == 0 and len(app.queue) == 3,
          f"index {app.index}, queue {len(app.queue)}")
    ytm.YTM.related = lambda self, vid, limit=15: []
    # A skipped song's lookup is dropped instead of making the next one wait
    y = ytm.YTM()
    try:
        real_stream(y, "v00", False, lambda: False)
        check("a skipped song isn't looked up", False)
    except ytm.Cancelled:
        check("a skipped song isn't looked up", True)
    # The queue and volume are kept without a clean exit
    app.vol_var.set(33)
    app._keep_session()
    import storage
    kept = storage._load(storage.SETTINGS, {})
    check("queue and volume are saved while running",
          kept.get("volume") == 33 and len(kept.get("queue", [])) == 3)

    # ---- the system's media controls ----
    start(T[:4], 0)
    app._media_key("play")
    check("media controls: Play while playing changes nothing", not app.player.paused)
    app._media_key("pause")
    check("media controls: Pause pauses", app.player.paused)
    app._media_key("pause")
    check("media controls: Pause while paused changes nothing", app.player.paused)
    app._media_key("seek", 42.0)
    check("media controls: seek", app.player.position() == 42.0)
    app._media_key("play")
    check("media controls: Play resumes", not app.player.paused)

    # ---- sleep timer ----
    start(T[:4], 0)
    app.set_sleep("end")
    app.player.deck.time_pos = 195.0
    pump(0.7)
    check("sleep at the end of the song: nothing is lined up after it", app._queued is None)
    app._play_at = 0
    k = mark()
    app._track_ended()
    pump(0.6)
    check("sleep at the end of the song: stops there", app.index == 0 and not plays_since(k)
          and app._ended and app.play_btn.icon == "play" and not app.sleep)
    start(T[:4], 1)
    app.set_sleep(15)
    pump(0.7)
    check("sleep timer: plays on until its time", not app.player.paused and app.npf_sleep.on)
    app.sleep = time.time() - 1
    pump(1.2)
    check("sleep timer: pauses when the time is up", app.player.paused and app.index == 1
          and not app.sleep and not app.npf_sleep.on)

    # ---- a song that can't be loaded ----
    skips = []
    real_skipped, app.taste.skipped = app.taste.skipped, lambda t: skips.append(t["id"])
    shown = []
    real_media, app.media = app.media, types.SimpleNamespace(
        show=lambda t, pos, dur, paused: shown.append((t["id"], paused)), clear=lambda: shown.append(None))

    def refuse(msg):
        def lookup(self, vid, force=False, wanted=None):
            raise OSError(msg)
        return lookup
    start(T[:3], 0)
    ytm.YTM.stream_url = refuse("Something broke")
    app.play_index(1)
    settle()
    pump(0.7)
    check("a song that didn't load: the button shows Play", app.play_btn.icon == "play" and not app._is_playing())
    check("a song that didn't load: the system's controls stop too", shown[-1] == ("v01", True), str(shown[-3:]))
    ytm.YTM.stream_url = slow_stream
    k = mark()
    app.toggle()
    settle()
    check("a song that didn't load: Play tries it again", plays_since(k) == ["url:v01"], str(plays_since(k)))
    skips.clear()
    app._play_at = 0
    app._retried = False
    app._play_failed(1)
    settle()
    check("a refused stream tried again isn't a skip", not skips and app.current["id"] == "v01", str(skips))

    # ---- the queue changes while a song loads ----
    start(T[:6], 0)
    k = mark()
    app.play_index(2)
    app.play_index(3)           # a burst: the lookup waits a moment
    app.toggle_shuffle()
    want = app.current["id"]
    settle()
    check("shuffle right after a skip: the song shown is the one that plays",
          plays_since(k)[-1:] == ["url:" + want] and want == "v03", f"{want} {plays_since(k)}")
    app.toggle_shuffle()
    start(T[:4], 2)
    app.q_tree.selection_set("2")
    app.remove()
    app.repeat = "one"
    app._play_at = 0
    k = mark()
    app._track_ended()
    settle()
    check("repeat one, song removed from Up next: goes on to the next", plays_since(k) == ["url:v03"], str(plays_since(k)))
    app.repeat = "off"

    # ---- mpv moved on just as you pressed next ----
    start(T[:5], 0)
    app.play_index(1)
    app._advanced()             # late news about the song before
    settle()
    check("next right at the end of a song: skips one song, not two", app.index == 1, str(app.index))

    # ---- pause while Auto play looks for songs ----
    fresh = [{"id": f"fresh{i}", "title": f"Fresh {i}", "artist": f"New {i}", "duration": "3:20", "thumb": ""}
             for i in range(3)]
    for how in ("nothing", "Pause", "the sleep timer"):
        start(T[:1], 0)
        app.player.deck.stop()
        app._play_at = 0
        ytm.YTM.related = lambda self, vid, limit=15: (time.sleep(0.05), fresh)[1]
        k = mark()
        app._track_ended()
        if how == "Pause":
            app.toggle()
        elif how != "nothing":
            app.sleep = time.time() - 1
        pump(1.2)
        if how == "nothing":
            check("Auto play carries on by itself", plays_since(k) == ["url:fresh0"], str(plays_since(k)))
            continue
        check(f"{how} while Auto play looks for songs: stays quiet", not plays_since(k) and app.play_btn.icon == "play",
              str(plays_since(k)))
    ytm.YTM.related = lambda self, vid, limit=15: []

    # ---- offline ----
    here = os.path.abspath(__file__)
    for x in (0, 3):
        app.saved[T[x]["id"]] = {"track": T[x], "file": here}
    start(T[:4], 3)
    app.online = False
    app.player.deck.time_pos = 1.0
    app.next()
    pump(0.6)
    check("offline, no saved song after this one: it keeps playing", app._is_playing()
          and app.play_btn.icon == "pause" and app.current["id"] == "v03")
    app.prev()
    settle()
    check("offline: previous goes back to the last saved song", app.current["id"] == "v00", app.current["id"])
    app.online = True
    app.saved.clear()

    # ---- crossfade counts as playing to the end ----
    done = []
    real_completed, app.taste.completed = app.taste.completed, lambda t: done.append(t["id"])
    app.settings["crossfade"] = 4
    start(T[:3], 0)
    app.ytm._stream_cache["v01"] = (("url:v01", {}), time.time() + 999)
    app._transition_check(198.0, 200.0)
    settle()
    check("crossfade: the song before counts as finished", done == ["v00"] and app.index == 1, str(done))
    app.settings["crossfade"] = 0
    app.ytm._stream_cache.pop("v01", None)
    app.player._stop_others()
    app.taste.completed, app.taste.skipped, app.media = real_completed, real_skipped, real_media

    # ---- before the first song ----
    shown = []
    cur, app.current, app.index, app.media = app.current, None, -1, types.SimpleNamespace(
        show=lambda t, pos, dur, paused: shown.append((t["id"], paused)), clear=lambda: shown.append(None))
    app.queue = T[4:6]
    app._presence()
    check("media keys work before the first song: it's shown, paused", shown == [("v04", True)], str(shown))
    app.media, app.current, app.index = real_media, cur, 0

    # ---- a playlist renamed or given up while it downloads ----
    gate, got = threading.Event(), []

    def download(self, vid, folder, progress=None):
        got.append(vid)
        gate.wait(10)
        return here
    real_dl, ytm.YTM.download = ytm.YTM.download, download
    app.playlists = {"Old": T[:3]}
    app.download_playlist("Old")
    pump(0.2)
    app._ask = lambda *a, **k: "New"
    app.rename_playlist("Old")
    check("rename while downloading: the download goes with it", "New" in app.pl_jobs and "Old" not in app.pl_jobs,
          str(list(app.pl_jobs)))
    app.remove_playlist_download("New", ask=False)
    gate.set()
    pump(0.6)
    check("download removed while it runs: no more songs are fetched", len(got) == 1 and not app.pl_jobs, str(got))
    ytm.YTM.download = real_dl
    app.saved.clear()
    app.playlists = {}

    # ---- lyrics open at the line being sung, without waiting for the next tick ----
    import lyrics
    real_get, lyrics.get = lyrics.get, lambda t, y=None: {
        "lines": [[i * 4.0, f"Line {i}"] for i in range(30)], "synced": True, "source": "test"}
    start(T[:2], 0)
    app.player.deck.time_pos = 41.0
    app._lyrics_wanted = lambda: False      # the tick leaves the lyrics alone
    app._fetch_lyrics()
    pump(0.4)
    check("lyrics open at the line being sung", app._lyr_line == 10
          and [str(x) for x in app.lyr_text.tag_ranges("cur")] == ["11.0", "11.7"],
          f"{app._lyr_line} {app.lyr_text.tag_ranges('cur')}")
    del app._lyrics_wanted
    lyrics.get = real_get

    # ---- pause and seek while loading ----
    start(T[:5], 0)
    app.play_index(1)
    app.toggle()                # pause before the stream is found
    check("pause while loading: icon shows Play at once", app.play_btn.icon == "play")
    app.seek_var.set(50)
    app._seek_release()
    settle()
    pump(0.3)
    check("pause while loading: the song starts paused", app.player.paused)
    check("seek while loading: starts from there", abs((app.player.position() or 0) - 100) < 1,
          str(app.player.position()))
    app.toggle()
    check("resume after load: plays, icon Pause", not app.player.paused and app.play_btn.icon == "pause")
    # icon follows the player when something else pauses it (media key, mpv)
    app.player.deck.pause = True
    pump(0.7)
    check("icon follows the player", app.play_btn.icon == "play")
    app.player.deck.pause = False
    pump(0.7)
    check("icon follows the player back", app.play_btn.icon == "pause")
except Exception:
    import traceback
    traceback.print_exc()
    FAILS.append("raised")
finally:
    try:
        app.quit()
    except Exception:
        pass

print()
print(f"{len(PASSES)} passed, {len(FAILS)} failed")
sys.exit(1 if FAILS else 0)
