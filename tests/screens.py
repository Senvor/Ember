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
          "queue", "lyrics", "nowplaying", "nowplaying-long", "nowplaying-lyrics", "nowplaying-queue",
          "nowplaying-fullscreen", "nowplaying-lyrics-fullscreen", "nowplaying-queue-fullscreen", "fullscreen",
          "settings", "help", "actions"]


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
    import dpi
    tag = f"{sys.platform.replace('win32', 'windows').replace('darwin', 'macos')}-{th}-{W}x{H}"
    if dpi.SCALE != 1.0:
        tag += f"-{int(dpi.SCALE * 100)}pct"
    import fonts
    print(f"fonts: ui={fonts.UI!r} display={fonts.DISPLAY!r} mono={fonts.MONO!r} "
          f"screen={r.winfo_screenwidth()}x{r.winfo_screenheight()}", flush=True)
    if fonts.DISPLAY != "Space Grotesk":
        errors.append("Space Grotesk did not register")
        print("EMBER ERROR: Space Grotesk did not register", file=sys.stderr, flush=True)

    def window_picture(win, w, h):
        """Ember's own window, drawn by Windows into a bitmap: never what lies over it."""
        import ctypes
        from ctypes import wintypes as wt
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        for fn in (u.GetDC, g.CreateCompatibleDC, g.CreateCompatibleBitmap, g.SelectObject):
            fn.restype = ctypes.c_void_p
        hwnd = ctypes.c_void_p(win.winfo_id())
        dc = ctypes.c_void_p(u.GetDC(hwnd))
        mem = ctypes.c_void_p(g.CreateCompatibleDC(dc))
        bmp = ctypes.c_void_p(g.CreateCompatibleBitmap(dc, w, h))
        g.SelectObject(mem, bmp)
        ok = u.PrintWindow(hwnd, mem, 3)          # client area, with everything composited

        class Header(ctypes.Structure):
            _fields_ = [("size", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("planes", wt.WORD), ("bits", wt.WORD),
                        ("rest", wt.DWORD * 6)]
        head = Header(40, w, -h, 1, 32)
        buf = ctypes.create_string_buffer(w * h * 4)
        g.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(head), 0)
        g.DeleteObject(bmp)
        g.DeleteDC(mem)
        u.ReleaseDC(hwnd, dc)
        assert ok, "PrintWindow failed"
        return Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)

    def grab(win, name):
        win.update()
        time.sleep(0.2)
        win.update()
        x, y = win.winfo_rootx(), win.winfo_rooty()
        w, h = win.winfo_width(), win.winfo_height()
        p = os.path.join(out, f"{tag}-{name}.png")
        if sys.platform == "win32":
            window_picture(win, w, h).save(p)
            return print("saved", p, flush=True)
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

    def fullscreen(on):
        """F11. Xvfb has no window manager to honour -fullscreen, so the size the
        screen would give is set by hand there."""
        app.toggle_fullscreen(on)
        assert app.fullscreen is on
        r.update()
        if sys.platform.startswith("linux"):
            r.geometry(f"{r.winfo_screenwidth()}x{r.winfo_screenheight()}+0+0" if on else f"{W}x{H}+20+20")

    def lyrics_settle():
        """Wait for the lyrics to arrive and glide to the sung line (slow machines)."""
        t0 = time.time()
        while time.time() - t0 < 4 and (app._lyr_line < 0 or app.__dict__.get("_lyr_jobs")
                                        or app.__dict__.get("_lyr_cfg_jobs")):
            r.update()
            time.sleep(0.01)

    def npf_layout(v):
        """The full player is mirror-symmetric and nothing in it overlaps or spills."""
        r.update()
        if app.npf_mode == "lyrics":
            lyrics_settle()
        f = app.npf
        fx, fw, fy, fh = f.winfo_rootx(), f.winfo_width(), f.winfo_rooty(), f.winfo_height()
        mid = fx + fw / 2.0

        def cx(w):
            return w.winfo_rootx() + w.winfo_width() / 2.0

        def box(w):
            return w.winfo_rootx(), w.winfo_rooty(), w.winfo_rootx() + w.winfo_width(), \
                w.winfo_rooty() + w.winfo_height()
        bad = []
        for name in ("npf_art_row", "npf_title", "npf_artist", "npf_time", "npf_play", "npf_label",
                     "npf_views"):
            if abs(cx(getattr(app, name)) - mid) > 2:
                bad.append(f"{name} off centre by {cx(getattr(app, name)) - mid:.0f}px")
        if not app.npf_mode and abs(cx(app.npf_cover) - mid) > 2:
            bad.append("cover off centre")
        if app.npf_mode:
            pan = app.npf_panel
            if not pan.winfo_ismapped():
                bad.append(f"{app.npf_mode} view not shown in the player")
            elif app._npf_wide():
                # cover left, view right: same size, mirrored around the window's centre
                if not app.npf_cover.winfo_ismapped():
                    bad.append("cover hidden on a wide window")
                if abs((cx(app.npf_cover) - mid) + (cx(pan) - mid)) > 2:
                    bad.append(f"cover/view not mirrored: {cx(app.npf_cover) - mid:.0f} vs {cx(pan) - mid:.0f}")
                if abs(pan.winfo_height() - app.npf_cover.winfo_height()) > 2:
                    bad.append("view not as tall as the cover")
            elif app.npf_cover.winfo_ismapped():
                bad.append("narrow window shows the cover and the view")
            if app.npf_mode == "lyrics":
                tw = app.npf_lyr
                if "cur" not in tw.tag_names() or not tw.tag_ranges("cur"):
                    bad.append("no current lyric line highlighted")
                else:
                    bb = tw.bbox(tw.tag_ranges("cur")[0])
                    if bb is None:
                        bad.append("current lyric line scrolled out of view")
            vb = (app.npf_lyr_btn, app.npf_q_btn)
            if abs((cx(vb[0]) - mid) + (cx(vb[1]) - mid)) > 2:
                bad.append("Lyrics / Up next toggles not mirrored")
            if not (app.npf_lyr_btn.on if app.npf_mode == "lyrics" else app.npf_q_btn.on):
                bad.append("view toggle not lit")
        row = [app.npf_like, app.npf_shuffle, app.npf_prev, app.npf_play, app.npf_next, app.npf_repeat,
               app.npf_more]
        for a, b in zip(row[:3], row[::-1][:3]):
            if abs((cx(a) - mid) + (cx(b) - mid)) > 2:
                bad.append(f"controls not mirrored: {cx(a) - mid:.0f} vs {cx(b) - mid:.0f}")
        ys = [box(w) for w in (app.npf_art_row, app.npf_title, app.npf_artist, app.npf_time, app.npf_ctl,
                               app.npf_views)]
        for (a, b) in zip(ys, ys[1:]):
            if b[1] < a[3]:
                bad.append("full player parts overlap")
        if ys[0][1] < box(app.npf_head)[3] or ys[-1][3] > fy + fh:
            bad.append("full player block spills out of its frame")
        if box(app.npf_title)[0] < fx or box(app.npf_title)[2] > fx + fw:
            bad.append("title wider than the window")
        if app.npf_title.winfo_reqheight() > app.npf_title.winfo_height() + 1:
            bad.append("title clipped")
        for b in row + [app.npf_close, app.npf_lyr_btn, app.npf_q_btn]:
            if b.winfo_width() < dpi.px(48):
                bad.append(f"tap target {b.icon} {b.winfo_width()}px < 48")
        if box(app.heart)[2] > box(app.mini)[2] + 1:
            bad.append("player bar heart pushed past the miniplayer column")
        if app.npf_play.winfo_width() < dpi.px(56):
            bad.append("Play tap target < 56")
        for m in bad:
            errors.append(f"{v}: {m}")
            print(f"EMBER ERROR: {v}: {m}", file=sys.stderr, flush=True)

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
        # Lyrics / Up next / a page asked for while the full player is up must show,
        # not open hidden under it; Esc steps back one layer at a time.
        app.close_side()
        app.open_np_full()
        app._npf_away()
        assert not app.npf_open
        app.open_np_full()
        r.update()
        app.toggle_side("lyrics")
        assert app.npf_open and app.npf_mode == "lyrics", "Lyrics from the full player shows inside it"
        app.toggle_side("lyrics")
        assert app.npf_open and app.npf_mode is None, "Lyrics again goes back to the cover"
        app._npf_away()
        r.update()
        app.toggle_side("lyrics")
        import dpi
        if r.winfo_width() >= dpi.px(900):
            assert not app.npf_open and app.side_open and app.np_view == "lyrics", "side panel when the player is down"
        else:   # the screen is too small for the side panel (CI macOS is 1024x768)
            assert app.npf_open and app.npf_mode == "lyrics", "narrow window: Lyrics opens in the player"
        # Under 900 px there is no side panel: Lyrics / Up next open the player on that view.
        app._npf_away()
        app.close_side()
        r.geometry(f"860x{H}+20+20")
        r.update()
        app.toggle_side("lyrics")
        r.update()
        assert app.npf_open and app.npf_mode == "lyrics", "narrow Lyrics opens the player's lyrics"
        app._npf_key = None
        app._npf_art()
        r.update()
        assert app.npf_panel.winfo_ismapped() and not app.npf_cover.winfo_ismapped(), "narrow: view in the cover's place"
        app.npf_set_mode(None)
        app._npf_away()
        r.geometry(f"{W}x{H}+20+20")
        r.update()
        app.open_np_full()
        app._focus_search()
        assert not app.npf_open and app.page == "search", "Ctrl+F left the player on top"

        def settle():
            t0 = time.time()
            while app._npf_job and time.time() - t0 < 3:
                r.update()
                time.sleep(0.01)
        app.open_np_full()
        settle()
        app.toggle_fullscreen(True)
        app.npf_set_mode("queue")
        app._escape()
        assert app.npf_open and app.npf_mode is None, "first Esc goes back to the cover"
        app._escape()
        settle()
        assert not app.npf_open and app.fullscreen, "next Esc closes the player, stays fullscreen"
        app._escape()
        assert not app.fullscreen, "second Esc leaves fullscreen"
        app.close_side()
        app.open_mood("Chill")
        r.after(400, lambda: [w.destroy() for w in r.winfo_children()
                              if isinstance(w, ui.tk.Toplevel)])
        ok = app._confirm("Test", "Close me")
        assert ok is False
        app.show_tab("home")

    def pause(ms):
        t0 = time.time()
        while time.time() - t0 < ms / 1000:
            r.update()
            time.sleep(0.005)

    def controls():
        """The song list, the search box and the switches, worked with real mouse and key events."""
        import dpi

        def click(cv, x, y, n=1):
            for ev in ["<Motion>"] + ["<ButtonPress-1>", "<ButtonRelease-1>"] * n:
                cv.event_generate(ev, x=x, y=y)
            r.update()

        def want(ok, what):
            if not ok:
                errors.append(what)
                print("EMBER ERROR:", what, file=sys.stderr, flush=True)
        app.close_side()
        app._npf_away()
        app.playlists["Long one"] = [track(i, "x") for i in range(400)]
        app.show_tab("library")
        app.lib_open_key("pl:Long one")
        pause(500)
        lst = app.coll_list
        cv = lst.canvas
        want(len(lst.items) == 400 and len(lst.rows) < 40, f"list: {len(lst.rows)} rows drawn for 400 songs")
        row = lst.top_h + 2 * lst.row_h + lst.row_h // 2
        x = cv.winfo_width() // 2
        # a double-click plays that song, once
        played = []
        real_play = app.play_list
        app.play_list = lambda tracks, i=0, shuffle=False: played.append(i)
        if row < cv.winfo_height():
            click(cv, x, row)
            want(lst.selected() == 2 and not played, "list: one click selects a song and doesn't play it")
            pause(450)
            click(cv, lst.pad + 5, row)
            want(played == [2], f"list: a click on the cover plays it (got {played})")
        lst.see(300)
        r.update()
        want(any(i == 300 for i in lst.rows), "list: see() shows a song far down")
        want(app._coll_bar_on and app.coll_bar.winfo_ismapped(), "playlist: the slim bar shows once the header is gone")
        at = cv.canvasy(0)
        lst.select(300)
        app._coll_render(keep=True)
        want(abs(cv.canvasy(0) - at) < 2 and lst.selected() == 300, "list: a refresh keeps the place and the selection")
        lst.focus()
        cv.event_generate("<Key-Down>")
        r.update()
        if r.focus_get() is cv:         # a headless machine may not give the window the keyboard
            want(lst.selected() == 301, "list: Down selects the next song")
            cv.event_generate("<Key-Home>")
            r.update()
            want(lst.selected() == 0, "list: Home selects the first song")
        lst.see(0)
        cv.yview_moveto(0)
        r.update()
        want(not app._coll_bar_on, "playlist: the slim bar goes away at the top")
        app.play_list = real_play
        app.playlists.pop("Long one")

        # Up next: drag a song, and the menu acts on the row it was opened on
        app.show_tab("home")
        app.queue = list(T[2:14])
        app.index, app.current = 1, app.queue[1]
        app._refresh_queue()
        if r.winfo_width() >= dpi.px(900):
            app.open_side("queue")
            pause(400)
            q, moved = app.q_list, app.queue[3]
            y = lambda i: int(q.tops[i] - q.canvas.canvasy(0) + q.row_h // 2)  # noqa: E731
            q.see(0)
            r.update()
            q.canvas.event_generate("<ButtonPress-1>", x=120, y=y(3))
            for i in (2, 1, 0):
                q.canvas.event_generate("<B1-Motion>", x=120, y=y(i))
            q.canvas.event_generate("<ButtonRelease-1>", x=120, y=y(0))
            r.update()
            want(app.queue[0] is moved and app.queue[app.index] is app.current, "queue: a song can be dragged up")
            app.close_side()
        gone = app.queue[5]
        app.q_list.select(0)
        app.remove(5)
        want(gone not in app.queue and len(app.queue) == 11, "queue: Remove takes out the row it was asked for")

        # search: the cross clears the box and brings the moods back; a suggestion can be picked
        app.show_tab("search")
        app.search_var.set("lil")
        app._sugg_show(["lil peep", "lil tracy"])
        r.update()
        app._sugg_move(1)
        app._sugg_move(1)
        app._sugg_pick()
        want(app.search_var.get() == "lil tracy", "search: Down, Down, Enter picks the second suggestion")
        pause(300)
        box = app.search_box
        click(box, box.winfo_width() - dpi.px(25), dpi.px(24))
        want(app.search_var.get() == "" and app.browse.winfo_ismapped(), "search: the cross clears the box")

        # settings: a click on the line flips its switch, and it is saved
        from widgets import IconButton, Switch
        app.show_settings()
        pause(300)
        found = []

        def walk(w):
            for c in w.winfo_children():
                found.append(c)
                walk(c)
        walk(app._settings_win)
        switches = [w for w in found if isinstance(w, Switch)]
        want(len(switches) == 5, f"settings: {len(switches)} switches")
        was = app.settings["normalize"]
        switches[0].flip()
        want(app.settings["normalize"] is not was, "settings: the first switch turns volume levelling")
        switches[0].flip()
        app.settings["offline_cap_mb"] = 900
        less, more = [w for w in found if isinstance(w, IconButton)]
        seen = []
        for b in (more, more, less, less, less):
            b.command()
            seen.append(app.settings["offline_cap_mb"])
        want(seen == [1000, 1500, 1000, 900, 800], f"settings: storage steps {seen}")
        win = app._settings_win
        want(win.winfo_rooty() + win.winfo_height() <= win.winfo_screenheight(), "settings: the window fits the screen")
        win.destroy()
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
            import dpi
            if 2 * app._coll_back[2] < dpi.px(48):
                errors.append("playlist: Back tap target under 48 px")
                print("EMBER ERROR: playlist: Back tap target under 48 px", file=sys.stderr, flush=True)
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
        elif v == "nowplaying-long":
            app._start_track(T[10])          # the longest title: must end in \u2026, one line
        elif v == "nowplaying-lyrics":
            app.toggle_side("lyrics")        # the bar's Lyrics button: inside the player
            app.player.deck.time_pos, app.player.deck.duration = 41.0, 200.0
        elif v == "nowplaying-queue":
            app.toggle_side("queue")
        elif v == "nowplaying-fullscreen":
            app.npf_set_mode(None)
            app._start_track(T[2])
            fullscreen(True)
        elif v == "nowplaying-lyrics-fullscreen":
            app._start_track(T[10])
            app.npf_set_mode("lyrics")
        elif v == "nowplaying-queue-fullscreen":
            app.npf_set_mode("queue")
        elif v == "fullscreen":
            app.npf_set_mode(None)
            app.close_np_full()
        elif v == "settings":
            fullscreen(False)
            app.close_np_full()
            app.show_settings()
        elif v == "help":
            app._settings_win.destroy()
            app.show_help()
        elif v == "actions":
            app._help.destroy()
            actions()
            controls()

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
                    if v.startswith("nowplaying"):
                        npf_layout(v)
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
