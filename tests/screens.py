"""Screenshots of every main view of the desktop app, on any OS (used by CI).

    python tests/screens.py OUTDIR [WxH ...]

Each size and theme runs in a fresh process: no internet, no libmpv. A fake
library is seeded, every network call is faked, the views are walked and saved
as PNGs, and the app's own actions (likes, menus, theme switch, dialogs, side
panel, grid view...) are exercised on the way. Any error Ember logs fails the
run (exit code 1), so CI catches what a screenshot can't show.
On Linux run it under Xvfb (xvfb-run -a).
"""
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
import traceback
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENES = ["home", "search", "search-playlists", "library", "library-grid", "playlist", "liked",
          "queue", "lyrics", "nowplaying", "settings", "help", "actions"]


def main():
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "screens")
    sizes = sys.argv[2:] or ["1000x620", "1600x1000"]
    os.makedirs(out, exist_ok=True)
    runs = [(s, "dark") for s in sizes] + [(sizes[0], "glass")]
    if len(sizes) > 1:
        runs.append((sizes[-1], "glass"))
    bad = 0
    for size, th in runs:
        print(f"== {size} {th}", flush=True)
        rc = subprocess.call([sys.executable, os.path.abspath(__file__), "--one", out, size, th],
                             cwd=ROOT, timeout=300)
        bad += rc != 0
    print("all screens done" if not bad else f"{bad} run(s) failed")
    sys.exit(1 if bad else 0)


def one(out, size, th):
    W, H = (int(v) for v in size.split("x"))
    sys.path.insert(0, ROOT)
    os.chdir(ROOT)
    data = tempfile.mkdtemp(prefix="ember-shot-")
    os.environ["EMBER_DATA"] = data
    sys.argv = [os.path.join(ROOT, "main.py")]

    m = types.ModuleType("mpv")

    class MPV:
        def __init__(self, **k):
            self.pause, self.volume, self.time_pos, self.duration = False, 70, 0.0, 0.0
            self._cb = {}

        def event_callback(self, name):
            def reg(fn):
                self._cb[name] = fn
                return fn
            return reg

        def command(self, *a): pass
        def play(self, url): pass
        def stop(self): pass
        def terminate(self): pass
        def seek(self, *a, **k): pass
        def __setitem__(self, k, v): pass
    m.MPV = MPV
    m.MpvEventEndFile = types.SimpleNamespace(EOF=0, ERROR=4)
    sys.modules["mpv"] = m

    from PIL import Image, ImageDraw
    cov = os.path.join(data, "covers")
    os.makedirs(cov)
    cols = [(220, 70, 40), (40, 120, 220), (120, 200, 80), (200, 60, 160), (240, 190, 40),
            (60, 190, 190), (150, 90, 220), (230, 120, 60), (90, 90, 90), (30, 160, 110)]

    def cover(i):
        p = os.path.join(cov, f"c{i}.png")
        if not os.path.exists(p):
            c = cols[i % len(cols)]
            im = Image.new("RGB", (300, 300), c)
            d = ImageDraw.Draw(im)
            d.ellipse((60, 60, 240, 240), fill=tuple(max(0, v - 60) for v in c))
            d.rectangle((0, 250, 300, 300), fill=tuple(min(255, v + 50) for v in c))
            im.save(p)
        from pathlib import Path
        return Path(p).as_uri()

    names = ["Star Shopping", "Awful Things", "Beamer Boy", "Save That Shit", "Hellboy", "Crybaby",
             "Benz Truck (\u0433\u0435\u043b\u0438\u043a)", "The Way I See Things", "Gym Class",
             "Witchblades", "Kumbh Mela Night Drive (Extended Version) feat. Someone With A Long Name",
             "Kesariya", "Tum Hi Ho", "Blinding Lights", "As It Was", "Lose Yourself", "Numb",
             "Murder In My Mind", "Sahiba", "Excuses"]
    artists = ["Lil Peep", "Lil Peep, Lil Tracy", "Arijit Singh", "The Weeknd", "Harry Styles",
               "Eminem", "Linkin Park", "Kordhell", "Aditya Rikhari", "AP Dhillon"]

    def track(i, pre="t"):
        return {"id": f"{pre}{i}", "title": names[i % len(names)], "artist": artists[i % len(artists)],
                "duration": f"{2 + i % 3}:{(i * 7) % 60:02d}", "thumb": cover(i), "artist_id": f"UC{i % 10}"}

    T = [track(i) for i in range(40)]
    now = time.time()
    hist = {"songs": {t["id"]: {"track": t, "score": 5 - i * 0.1, "last": now - i * 60} for i, t in enumerate(T[:20])},
            "artists": {f"UC{i}": {"name": artists[i].split(",")[0], "score": 4 - i * 0.2, "last": now}
                        for i in range(8)},
            "mixes": {}, "recent": T[:12], "liked": [T[1], T[3], T[5], T[7]]}
    pls = {"Late night drive": T[2:14], "Gym": T[10:22], "Desi vibes \u2728": T[11:13] + T[18:20],
           "Imported from Spotify with a very long playlist name": T[0:30]}
    saved = {}
    for t in T[:6]:
        f = os.path.join(data, t["id"] + ".m4a")
        open(f, "wb").close()
        saved[t["id"]] = {"track": t, "file": f, "added": now}
    json.dump(hist, open(os.path.join(data, "history.json"), "w"))
    json.dump(pls, open(os.path.join(data, "playlists.json"), "w"))
    json.dump(saved, open(os.path.join(data, "saved.json"), "w"))
    json.dump({"geometry": f"{W}x{H}+20+20", "theme": th, "glass": th == "glass", "queue": T[2:14],
               "scale": 1.0, "offline_playlists": ["Gym"], "volume": 70},
              open(os.path.join(data, "settings.json"), "w"))

    import ytm
    import taste
    import updater
    import netwatch
    import lastfm
    import lyrics
    ytm.YTM.search = lambda self, q, limit=25: [track(i, "s") for i in range(18)]
    ytm.YTM.search_playlists = lambda self, q, limit=20: [
        {"id": f"PL{i}", "title": f"{q.title()} Mix {i}", "author": "YouTube Music", "count": str(20 + i),
         "thumb": cover(i)} for i in range(8)]
    ytm.YTM.suggest = lambda self, q, limit=8: [q + " remix", q + " slowed"]
    ytm.YTM.creator_picks = lambda self: ("Senvor's Picks", "hand-picked", T[20:36])
    ytm.YTM.playlist = lambda self, pid, limit=300: {"id": pid, "title": "Chill Songs Mix", "author": "YouTube Music",
                                                     "tracks": T[:15]}
    ytm.YTM.related = lambda self, vid, limit=15: T[25:35]
    ytm.YTM.radio = lambda self, vid, limit=25: [T[0]] + T[26:38]

    def nostream(self, vid, force=False):
        raise OSError("offline test")
    ytm.YTM.stream_url = nostream
    ytm.YTM.loudness = lambda self, vid: None

    def fake_download(self, vid, folder, progress=None):
        p = os.path.join(folder, vid + ".m4a")
        open(p, "wb").close()
        return p
    ytm.YTM.download = fake_download
    ytm.YTM.trending_artists = lambda self, c="GB": []
    ytm.YTM.artist = lambda self, aid: (T[30:38], [])
    taste.Taste.daily_mix = lambda self, size=30: T[5:30]
    taste.Taste.new_finds = lambda self, size=25: T[15:35]
    taste.Taste.trending_india = lambda self, *a, **k: T[22:34]
    lyrics.get = lambda t, y=None: {"lines": [[i * 4.0, f"Line {i} of the song"] for i in range(30)],
                                    "synced": True, "source": "test"}
    updater.check = lambda: None
    netwatch.NetWatch.start = lambda self: None
    lastfm.flush = lambda: None

    errors = []

    class Catch(logging.Handler):
        def emit(self, rec):
            if rec.levelno >= logging.ERROR:
                errors.append(self.format(rec))
                print("EMBER ERROR:", self.format(rec), file=sys.stderr, flush=True)
    h = Catch()
    h.setFormatter(logging.Formatter("%(message)s"))
    logging.getLogger("ember").addHandler(h)

    import ui
    app = ui.App()
    r = app.root
    r.geometry(f"{W}x{H}+20+20")
    tag = f"{sys.platform.replace('win32', 'windows').replace('darwin', 'macos')}-{th}-{W}x{H}"
    import fonts
    print(f"fonts: ui={fonts.UI!r} display={fonts.DISPLAY!r} mono={fonts.MONO!r} "
          f"screen={r.winfo_screenwidth()}x{r.winfo_screenheight()}", flush=True)
    if fonts.DISPLAY != "Space Grotesk":
        errors.append("Space Grotesk did not register")
        print("EMBER ERROR: Space Grotesk did not register", file=sys.stderr, flush=True)

    def grab(win, name):
        win.update()
        time.sleep(0.2)
        win.update()
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        p = os.path.join(out, f"{tag}-{name}.png")
        try:
            from PIL import ImageGrab
            if sys.platform.startswith("linux"):
                img = ImageGrab.grab(bbox=(x, y, x + w, y + h), xdisplay=os.environ.get("DISPLAY"))
            else:
                img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
            img.save(p)
        except Exception as e:
            print("ImageGrab failed, trying import:", e, flush=True)
            subprocess.run(["import", "-window", "root", "-crop", f"{w}x{h}+{x}+{y}", p], check=True)
        print("saved", p, flush=True)

    def rows_aligned(v):
        """Icon buttons that sit side by side in one parent must share a vertical centre."""
        from widgets import IconButton
        groups = {}

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, IconButton) and c.winfo_ismapped():
                    groups.setdefault(str(c.master), []).append(c)
                walk(c)
        walk(r)
        for parent, bs in groups.items():
            if len(bs) < 2:
                continue
            boxes = sorted((b.winfo_rootx(), b.winfo_rootx() + b.winfo_width(),
                            b.winfo_rooty() + b.winfo_height() / 2.0) for b in bs)
            if any(boxes[i + 1][0] < boxes[i][1] for i in range(len(boxes) - 1)):
                continue  # stacked, not a row
            cy = [c for _, _, c in boxes]
            if max(cy) - min(cy) > 1.0:
                errors.append(f"{v}: icon row {parent} not centred ({min(cy):.1f}..{max(cy):.1f})")
                print(f"EMBER ERROR: {v}: icon row {parent} centres {cy}", file=sys.stderr, flush=True)

    def actions():
        """Press the things a screenshot can't: every menu builds, toggles animate,
        dialogs open and close, themes switch back and forth."""
        app.toggle_like(app.current)
        app.toggle_like(app.current)
        app.toggle_shuffle()
        app.cycle_repeat()
        app.cycle_repeat()
        app.cycle_repeat()
        app.toggle_shuffle()
        for row in app.lib_rows:
            app._fill(app._menu(), app._row_actions(row)).destroy()
        app._fill(app._menu(), app._song_acts(T[3])).destroy()
        app._toggle_mute()
        app._toggle_mute()
        for name in ("glass", "dark", th):
            app.set_theme(name)
        app.open_mood("Chill")
        r.after(400, lambda: [w.destroy() for w in r.winfo_children()
                              if isinstance(w, ui.tk.Toplevel)])
        ok = app._confirm("Test", "Close me")
        assert ok is False
        app.show_tab("home")

    def go(v):
        if v == "home":
            app.show_tab("home")
        elif v == "search":
            app.show_tab("search")
            app.search_var.set("lil peep")
            app.set_search_mode("songs")
            app.search()
        elif v == "search-playlists":
            app.set_search_mode("playlists")
        elif v == "library":
            app.settings["lib_view"] = "list"
            app.show_tab("library")
        elif v == "library-grid":
            app.toggle_lib_view()
        elif v == "playlist":
            app.toggle_lib_view()
            app.show_tab("library")
            app.lib_open_key("pl:Late night drive")
        elif v == "liked":
            app.go_back()
            app.lib_open_key("liked")
        elif v == "queue":
            app.show_tab("home")
            app.open_side("queue")
        elif v == "lyrics":
            app.show_np_view("lyrics")
        elif v == "nowplaying":
            app.close_side()
            app.open_np_full()
        elif v == "settings":
            app.close_np_full()
            app.show_settings()
        elif v == "help":
            app._settings_win.destroy()
            app.show_help()
        elif v == "actions":
            app._help.destroy()
            actions()

    def run(i=0):
        if i == 0:
            app.queue = list(T[2:14])
            app.index = 0
            app._start_track(app.queue[0])
        if i >= len(SCENES):
            r.after(300, app.quit)
            return
        v = SCENES[i]
        try:
            go(v)
        except Exception:
            traceback.print_exc()
            errors.append(f"step {v} failed")

        def snap():
            try:
                if v == "settings":
                    grab(app._settings_win, v)
                elif v == "help":
                    grab(app._help, v)
                elif v != "actions":
                    rows_aligned(v)
                    grab(r, v)
            except Exception:
                traceback.print_exc()
                errors.append(f"screenshot {v} failed")
            r.after(100, lambda: run(i + 1))
        r.after(2000 if i == 0 else 1000, snap)

    r.after(800, run)
    app.run()
    if errors:
        print(f"{len(errors)} error(s) in {tag}", flush=True)
        sys.exit(1)
    print("ok", tag, flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--one":
        one(*sys.argv[2:5])
    else:
        main()
