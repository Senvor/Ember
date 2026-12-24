"""Tkinter UI. All network work runs in background threads; results come back
to the Tk thread through a queue polled every 50 ms, so the window never freezes.

v1.3.12: arranged like the Android app. Three places (Home, Search, Library) in a
clean top bar; Home merges Daily Mix, Senvor's Picks, New Finds and the other
shelves; actions live in right-click and \u22ef menus (double-click plays); the
player bar is the miniplayer, and Up next / Lyrics open in a side panel only
when you ask for them. Buttons are icons with tooltips, never icon + word.
"""
import io
import os
import queue
import threading
from collections import OrderedDict
import tkinter as tk
import tkinter.font as tkfont
import urllib.request
import webbrowser
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

import crashlog
import dpi
import mediacontrols
import mediakeys
import random
import sys
import subprocess
import fonts
from dpi import px
import glass
import theme
import covers as coverlib
import widgets
from widgets import (Equalizer, NeonSlider, IconButton, ScrollFrame, CoverTile,
                     menu_events, ellipsize)
import storage
import updater
import time
import lyrics
import spotify
import playlistfile
import lastfm
import netwatch
import library
import winplace
import discord_rpc
from player import Player
from taste import Taste
import taste as taste_mod
from version import VERSION
from ytm import YTM, art_url
import ytupdate

# The palette, 1:1 with Android's Theme.kt (theme.py holds the full set of roles).
# Layered near-black, like Spotify / YT Music: page, surface, cards, pressed.
BG, PANEL, CARD = "#121212", "#181818", "#282828"
CARD_LOW, CARD_HI = "#1f1f1f", "#333333"
# Text: primary white, secondary grey (4.5:1 on every surface), tertiary (3:1).
FG, DIM, FAINT = "#ffffff", "#b3b3b3", "#7a7a7a"
ACCENT = "#ff6a1a"   # Ember orange: primary actions, active state, progress
GOLD = "#ffb020"
# Slider tracks and scrollbar thumbs: light enough to read on dark glass
# (at least 3:1 against any panel colour, WCAG AA for controls).
TRACK, THUMB = "#767676", "#6a6a6a"
LYRIC, LYRIC_PAST = "#d6d6d6", "#b3b3b3"
ART = 56
ISSUES = "https://github.com/Senvor/Ember/issues/new/choose"
APP_ID = "Senvor.Ember"   # Windows AppUserModelID; the installer's shortcuts carry the same one
MOODS = ("Chill", "Lofi", "Sad", "Workout", "Party", "Focus", "Bollywood", "Punjabi")
MAC = sys.platform == "darwin"


def fmt(sec):
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


def parse_dur(text):
    """'3:20' or '1:02:03' -> seconds (0 if unknown)."""
    try:
        sec = 0
        for part in str(text or "").split(":"):
            sec = sec * 60 + int(part)
        return sec
    except ValueError:
        return 0


def big_art_urls(t):
    """Cover URLs for the big player, sharpest first: 1200 px album art, or a video's
    maxres / sd / hq thumbnail; the small thumb last."""
    thumb = (t or {}).get("thumb") or ""
    vid = (t or {}).get("id") or ""
    out = []
    if "googleusercontent.com" in thumb or "ggpht.com" in thumb:
        out += [art_url(t, 1200), art_url(t, 544)]
    elif vid and ("ytimg.com" in thumb or not thumb):
        out += [f"https://i.ytimg.com/vi/{vid}/{n}.jpg" for n in ("maxresdefault", "sddefault", "hqdefault")]
    else:
        out.append(art_url(t))
    out.append(thumb)
    return [u for u in dict.fromkeys(out) if u]


def cover_of(t, size=240):
    return art_url(t, size) if t else ""


def greeting():
    h = time.localtime().tm_hour
    return ("Good morning" if 5 <= h < 12 else "Good afternoon" if 12 <= h < 17
            else "Good evening" if 17 <= h < 22 else "Late night")


class TrackList:
    """Rows with covers, like Android's TrackRow: cover, title, artist, small
    \u2665 / \u2713 marks and the time. No headings. Double-click or Enter plays,
    right-click (Ctrl-click on a Mac) opens the row's menu."""

    def __init__(self, app, parent, cols=("artist", "flags", "dur"), cover=40):
        self.app, self.cover, self.cols = app, px(cover), cols
        f = self.frame = ttk.Frame(parent, style="Panel.TFrame")
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        t = self.tree = ttk.Treeview(f, columns=cols, show="tree", selectmode="browse",
                                     style="Ember.Treeview")
        t.column("#0", width=px(260), minwidth=px(120), stretch=True, anchor="w")
        widths = {"artist": (px(170), True), "flags": (px(38), False), "dur": (px(54), False),
                  "count": (px(96), False), "sub": (px(170), True)}
        for c in cols:
            w, s = widths.get(c, (px(120), True))
            t.column(c, width=w, minwidth=px(28), stretch=s,
                     anchor="e" if c in ("dur", "count") else "w")
        self.sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=self._sb_set)
        t.grid(row=0, column=0, sticky="nsew")
        self.sb.grid(row=0, column=1, sticky="ns", padx=px((4, 0)))
        self.items, self.gen, self.imgs, self._hov = [], 0, {}, None
        self.on_activate = self.on_menu = None
        t.bind("<Double-1>", self._act)
        t.bind("<Return>", self._act)
        for ev in menu_events():
            t.bind(ev, self._menu, add="+")
        t.bind("<Motion>", self._hover, add="+")
        t.bind("<Leave>", lambda e: self._hover(None), add="+")
        t.bind("<Configure>", self._fit, add="+")
        self.narrow = None

    def _sb_set(self, a, b):
        if float(a) <= 0.0 and float(b) >= 1.0:
            self.sb.grid_remove()
        else:
            self.sb.grid()
        self.sb.set(a, b)

    def _fit(self, e=None):
        w = self.tree.winfo_width()
        narrow = w < px(470)
        if narrow != self.narrow:
            self.narrow = narrow
            show = [c for c in self.cols if not (narrow and c in ("artist", "sub") and len(self.cols) > 2)]
            self.tree.configure(displaycolumns=show or self.cols)
        if getattr(self, "_clip_job", None):
            self.tree.after_cancel(self._clip_job)
        self._clip_job = self.tree.after(80, self._clip)

    CLIP = ("artist", "sub")

    def _clip(self):
        """Long titles and artists end in \u2026 at their column's edge instead of
        being cut mid-letter (Treeview has no ellipsis of its own)."""
        self._clip_job = None
        t = self.tree
        try:
            font = ttk.Style().lookup(str(t.cget("style")) or "Treeview", "font") or fonts.ui(10)
            widths = {"#0": t.column("#0", "width") - self.cover - px(14)}
            for c in self.cols:
                if c in self.CLIP:
                    widths[c] = t.column(c, "width") - px(12)
            f = tkfont.Font(font=font)

            def cut(text, w):
                if f.measure(text) <= w:
                    return text
                lo, hi = 0, len(text)      # longest prefix that fits with the \u2026
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if f.measure(text[:mid].rstrip() + "\u2026") <= w:
                        lo = mid
                    else:
                        hi = mid - 1
                return text[:lo].rstrip() + "\u2026"
            for i, it in enumerate(self.items):
                iid = str(i)
                if not t.exists(iid):
                    continue
                t.item(iid, text="  " + cut(it.get("text", ""), max(px(40), widths["#0"])))
                if len(widths) > 1:
                    vals = [cut(str(it.get(c, "")), max(px(30), widths[c])) if c in widths
                            else it.get(c, "") for c in self.cols]
                    t.item(iid, values=tuple(vals))
        except tk.TclError:
            pass

    def _image(self, iid, img, gen):
        if not img:
            return None
        kind = img[0]
        shape = img[2] if kind == "url" and len(img) > 2 else "round"

        def deliver(ph):
            if gen == self.gen and self.tree.exists(iid):
                self.imgs[iid] = ph
                self.tree.item(iid, image=ph)
        cv = self.app.covers
        if kind == "tile":
            return cv.tile(img[1], self.cover)
        if kind == "mosaic":
            ph = cv.mosaic(img[1], self.cover, deliver, key=img[2] if len(img) > 2 else None)
        else:
            ph = cv.get(img[1], self.cover, deliver, shape=shape)
        return ph or cv.tile("blank", self.cover, "circle" if shape == "circle" else "round")

    def set(self, items, keep=False):
        t = self.tree
        sel = t.selection() if keep else ()
        y = t.yview()[0] if keep else 0.0
        self.gen += 1
        gen = self.gen
        t.delete(*t.get_children())
        for it in items:     # no empty boxes for emoji the installed fonts lack
            for k in ("text",) + tuple(self.cols):
                if isinstance(it.get(k), str):
                    it[k] = fonts.safe(it[k])
        self.items, self.imgs, self._hov = items, {}, None
        for i, it in enumerate(items):
            iid = str(i)
            ph = self._image(iid, it.get("img"), gen)
            if ph is not None:
                self.imgs[iid] = ph
            t.insert("", "end", iid=iid, text="  " + it.get("text", ""),
                     values=tuple(it.get(c, "") for c in self.cols),
                     tags=tuple(it.get("tags", ())), **({"image": ph} if ph is not None else {}))
        if sel:
            try:
                t.selection_set([s for s in sel if t.exists(s)])
            except tk.TclError:
                pass
        if keep:
            t.yview_moveto(y)
        self._clip()

    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def _act(self, e=None):
        if e is not None and getattr(e, "y", None) is not None and e.type == tk.EventType.ButtonPress:
            iid = self.tree.identify_row(e.y)
            if not iid:
                return
            self.tree.selection_set(iid)
        i = self.selected()
        if i is not None and self.on_activate:
            self.on_activate(i)
        return "break"

    def _menu(self, e):
        iid = self.tree.identify_row(e.y)
        if not iid:
            return "break"
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        if self.on_menu:
            self.on_menu(int(iid), e)
        return "break"

    def _hover(self, e):
        iid = self.tree.identify_row(e.y) if e is not None else None
        if iid == self._hov:
            return
        t = self.tree
        for old in (self._hov,):
            if old and t.exists(old):
                t.item(old, tags=tuple(x for x in t.item(old, "tags") if x != "hover"))
        self._hov = iid
        if iid and t.exists(iid) and "head" not in t.item(iid, "tags"):
            t.item(iid, tags=tuple(t.item(iid, "tags")) + ("hover",))

    def restyle(self, p):
        t = self.tree
        t.tag_configure("playing", foreground=p["ACCENT"])
        t.tag_configure("head", foreground=p["DIM"], font=fonts.mono(8))
        t.tag_configure("hover", background=p["HOVER"])
        t.tag_configure("off", foreground=p["FAINT"])


class App:
    def __init__(self):
        if os.name == "nt":  # own taskbar entry, so Windows shows Ember's icon, not Python's
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
            except Exception:
                pass
        dpi.enable()
        # className: the window's WM_CLASS on Linux, so docks match it to Ember.
        self.root = tk.Tk(className="Ember")
        self.root.title("Ember")
        crashlog.tk_errors(self.root)
        global ART
        ART = px(56) if dpi.init(self.root) else 56
        fonts.load(self.root)
        self._set_icon()
        self.settings = storage.load_settings()
        self.playlists = storage.load_playlists()
        old = self.settings.get("scale", 1.0)
        if old != dpi.SCALE:  # opened on a display with different scaling
            self.settings["geometry"] = dpi.scale_geometry(self.settings["geometry"],
                                                           old, dpi.SCALE)
            self.settings["scale"] = dpi.SCALE
        self.root.minsize(px(820), px(560))
        self._place_window()
        self.root.configure(bg=BG)

        self.ytm = YTM()
        self.taste = Taste(self.ytm)
        self.counted = False  # has the current song been counted as a play
        self.events = queue.Queue()
        self.covers = coverlib.Covers(lambda fn, args: self.events.put((fn, args)),
                                      disk=os.path.join(storage.DATA, "cache", "covers"))
        threading.Thread(target=self.covers.prune, daemon=True).start()
        self.player = Player(on_end=lambda: self.events.put((self._track_ended, ())),
                             on_error=lambda c: self.events.put((self._play_failed, (c,))),
                             on_advance=lambda: self.events.put((self._advanced, ())))
        self.player.set_volume(self.settings["volume"])
        self.presence = discord_rpc.Presence()
        self.lyr = None            # lyrics of the current song
        self._lyr_line = -1
        self._lyr_for = None
        self._queued = None        # queue index lined up in mpv for gapless play
        self._play_gen = 0         # newest play request; only it may start audio
        self._play_job = None      # a debounced start during a burst of skips
        self._skip_ms = self.SKIP_DEBOUNCE_MS
        self._play_at = 0.0
        self._loading = None       # the request still looking up its stream
        self._pending_seek = None  # a seek made while the song was still loading
        self._want_paused = False  # paused while loading: start paused
        self._ended = False        # stopped for good (queue finished, offline, refused)
        self._fade_started = False
        self._listen = 0.0         # seconds of the current song actually heard
        self._last_tick = time.monotonic()
        self._started_at = 0
        self._scrobbled = False
        self._lfm_on = False
        self.sleep = 0             # sleep timer: when to pause (time.time()), "end" of song, 0 = off
        self.np_view = "queue"
        self.side_open = False
        self.fullscreen = False

        self.results = []
        self.queue = list(self.settings.get("queue", []))
        self.index = -1
        self.current = None
        self.art_cache = OrderedDict()   # url -> card PhotoImage (LRU)
        self.seeking = False
        self.saved = storage.load_saved()   # downloaded songs, play offline
        self.online = True                   # kept up to date by netwatch
        self.downloading = set()
        self.pl_jobs = {}

        self.shuffle = self.settings.get("shuffle", False)
        self._orig = list(self.queue) if self.shuffle else None   # original order while shuffled
        self.repeat = self.settings.get("repeat", "off")  # off / all / one
        self.theme = theme.theme_of(self.settings)
        self._bd_small = glass.default_backdrop()
        self._bd_size = None
        self._bd_job = None
        self.art_small = OrderedDict()
        self.art_big = OrderedDict()           # url -> PIL cover (~544 px) for the full-window player
        self._tint = []             # (widget, colour role) repainted on every theme change
        self.pal = theme.palette("dark")
        self._panel = PANEL
        self._style(self.pal)
        self._build()
        self._apply_glass()
        self.root.bind("<Configure>", self._on_resize)
        self._fit_job = None
        self.root.after(200, self._fit)
        self._keys()
        # The system's media controls bring the media keys with them. Without them
        # (an old Windows, no D-Bus) Ember listens for the keys itself, as before.
        self.media = mediacontrols.start(
            lambda name, value: self.events.put((self._media_key, (name, value))), self.root.winfo_id())
        if not self.media:
            mediakeys.start(lambda name: self.events.put((self._media_key, (name,))))
        self._refresh_queue()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(50, self._pump)
        self.root.after(500, self._tick)
        self.root.after(1500, self._warm_up)
        self.root.after(4000, lambda: self.run_bg(updater.check, done=self._got_update,
                                                  fail=lambda e: None))
        self._ytdlp_ready = None   # a newer yt-dlp, used from the next start
        self._ytdlp_busy = False
        self.root.after(20000, self._check_ytdlp)
        self.root.after(8000, lambda: self.run_bg(lastfm.flush, fail=lambda e: None))
        self._session_saved = self._session()
        self.root.after(30000, self._keep_session)
        self.root.after(60000, self._auto_offline)
        self.root.after(8000, self._resume_playlist_downloads)  # finish downloaded playlists
        # Internet watch: changes come back through the events queue, onto the Tk thread.
        self._net_banner = None
        self._net_job = None
        self.net = netwatch.NetWatch(lambda up: self.events.put((self._net_changed, (up,))))
        self.root.after(3000, self.net.start)
        self.show_tab("home")

    @property
    def glass_on(self):
        return self.theme == "glass"

    def _set_icon(self):
        assets = os.path.join(storage.RES, "assets")
        if os.name == "nt":
            ico = os.path.join(assets, "logo.ico")
            try:
                # Every Toplevel (Settings, Help...) gets the .ico too.
                self.root.iconbitmap(default=ico)
            except Exception:
                pass
            # Tk hands Windows one 32 px icon and lets it stretch it, which is what
            # made the taskbar icon blurry at 125-200%. Give the window icons cut
            # for the screen's scale instead, straight from the .ico's own sizes.
            self.root.after_idle(lambda: self._win_icons(ico))
            return
        if sys.platform == "darwin" and getattr(sys, "frozen", False):
            return  # the app bundle's .icns already has every size; iconphoto would replace it
        try:
            self._icons = []
            for n in (256, 128, 96, 64, 48, 32, 24, 16):
                p = os.path.join(assets, "icons", f"icon-{n}.png")
                if os.path.exists(p):
                    self._icons.append(ImageTk.PhotoImage(Image.open(p)))
            self.root.iconphoto(True, *self._icons)
        except Exception:
            pass  # missing icon is fine

    def _win_icons(self, ico):
        """WM_SETICON with icons sized for this monitor's DPI (big: taskbar and
        Alt+Tab, small: title bar), each picked from the .ico, never scaled."""
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            u.LoadImageW.restype = wintypes.HANDLE
            u.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT]
            u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            self.root.update_idletasks()
            hwnd = int(self.root.wm_frame(), 16)
            try:
                dpi_now = u.GetDpiForWindow(wintypes.HWND(hwnd)) or 96
            except Exception:
                dpi_now = int(96 * dpi.SCALE)

            def metric(idx, fallback):
                try:
                    return u.GetSystemMetricsForDpi(idx, dpi_now) or fallback
                except Exception:
                    return round(fallback * dpi_now / 96)
            big = metric(11, 32)     # SM_CXICON: 32 at 100%, 48 at 150%, 64 at 200%
            small = metric(49, 16)   # SM_CXSMICON: 16, 24, 32
            self._hicons = []
            for which, size in ((1, big), (0, small)):          # ICON_BIG, ICON_SMALL
                h = u.LoadImageW(None, ico, 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
                if h:
                    self._hicons.append(h)
                    u.SendMessageW(wintypes.HWND(hwnd), 0x80, which, h)  # WM_SETICON
        except Exception:
            crashlog.log.debug("window icons", exc_info=True)

    # ---------- threading helpers ----------
    def run_bg(self, fn, args=(), done=None, fail=None):
        def work():
            try:
                res = fn(*args)
                if done:
                    self.events.put((done, (res,)))
            except Exception as e:  # never let a worker crash the app
                self.events.put((fail or self._error, (e,)))
        threading.Thread(target=work, daemon=True).start()

    def _pump(self):
        # One bad result must never stop the pump: before, an exception here
        # skipped the reschedule and every later background result was lost.
        try:
            for _ in range(200):  # a burst of results can't freeze the window
                try:
                    fn, args = self.events.get_nowait()
                except queue.Empty:
                    break
                try:
                    fn(*args)
                except Exception:
                    crashlog.log.exception("Error handling a background result")
        finally:
            # results land within 50 ms on screen; minimised, 4x a second is plenty
            self.root.after(250 if self._hidden() else 50, self._pump)

    def _error(self, e):
        msg = str(e).splitlines()[0][:120] if str(e) else e.__class__.__name__
        if "getaddrinfo" in msg or "urlopen" in msg or "Connection" in msg:
            msg = "No internet connection"
            if getattr(self, "net", None):
                self.net.check_now()
        elif "player response" in msg or "Sign in to confirm" in msg:
            if getattr(sys, "frozen", False):
                msg = "YouTube blocked the stream. Checking for a fix\u2026"
                self._check_ytdlp(tell=True)
            else:
                msg = "YouTube blocked the stream. Run update.bat to update yt-dlp"
        self.status(msg)

    def status(self, text):
        """A short note that slides up over the page, then fades: no status bar."""
        self.status_var.set(text)
        quiet = ("Playing ", "Loading ", "Searching ", "Making your", "Ready")
        if not text or text.startswith(quiet):
            return
        self._toast(text)

    def _toast(self, text):
        p = self.pal
        t = self.toast
        t.config(text=text, bg=p["CARD_HI"], fg=p["FG"],
                 wraplength=max(px(240), self.page_host.winfo_width() - px(60)))
        t.place(in_=self.page_host, relx=0.5, rely=1.0, y=-px(14), anchor="s")
        t.lift()
        if self._toast_job:
            self.root.after_cancel(self._toast_job)
        self._toast_job = self.root.after(3800 if len(text) < 60 else 6000, t.place_forget)

    # ---------- look ----------
    def _style(self, p):
        """Every ttk style, from a palette (theme.palette). Called again on theme changes
        and, with the Glass theme, whenever the cover changes."""
        s = ttk.Style(self.root)
        if s.theme_use() != "clam":
            s.theme_use("clam")
        PANEL_, CARD_, BG_, SEL, EDGE = p["PANEL"], p["CARD"], p["BG"], p["SEL"], p["EDGE"]
        FG_, DIM_, ACC = p["FG"], p["DIM"], p["ACCENT"]
        flat = dict(bordercolor=PANEL_, lightcolor=PANEL_, darkcolor=PANEL_)
        s.configure(".", background=BG_, foreground=FG_, font=fonts.ui(10), borderwidth=0,
                    focuscolor=PANEL_, selectbackground=SEL, selectforeground=FG_,
                    insertcolor=FG_, troughcolor=PANEL_, fieldbackground=CARD_)
        s.configure("TFrame", background=BG_)
        s.configure("Panel.TFrame", background=PANEL_)
        s.configure("Glass.TFrame", background=PANEL_, borderwidth=1, relief="solid",
                    bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE)
        s.configure("Card.TFrame", background=CARD_)
        s.configure("TLabel", background=BG_, foreground=FG_)
        s.configure("Panel.TLabel", background=PANEL_, foreground=FG_)
        s.configure("Card.TLabel", background=CARD_, foreground=FG_)
        s.configure("Dim.TLabel", background=PANEL_, foreground=DIM_)
        s.configure("CardDim.TLabel", background=CARD_, foreground=DIM_)
        s.configure("Eyebrow.TLabel", background=CARD_, foreground=p["GOLD"], font=fonts.mono(8))
        s.configure("Time.TLabel", background=PANEL_, foreground=DIM_, font=fonts.mono(9))
        s.configure("Title.TLabel", background=CARD_, foreground=FG_, font=fonts.display(18),
                    padding=px((0, 0, 0, 2)))
        # a little room under headings so p, g and y never get clipped
        s.configure("Head.TLabel", background=PANEL_, foreground=FG_,
                    font=fonts.display(15), padding=px((0, 2, 0, 4)))
        s.configure("Big.TLabel", background=PANEL_, foreground=FG_,
                    font=fonts.display(22), padding=px((0, 0, 0, 2)))
        s.configure("Section.TLabel", background=PANEL_, foreground=FG_, font=fonts.display(15))
        s.configure("Sub.TLabel", background=PANEL_, foreground=DIM_, font=fonts.ui(9))
        s.configure("Mini.TLabel", background=PANEL_, foreground=FG_, font=fonts.semi(10))
        s.configure("MiniDim.TLabel", background=PANEL_, foreground=DIM_, font=fonts.ui(9))
        s.configure("Logo.TLabel", background=PANEL_, foreground=FG_, font=fonts.display(16))
        # width=0: buttons as wide as their text (clam's default is 11 characters).
        hi = p["CARD_HI"]
        s.configure("TButton", background=CARD_, foreground=FG_, padding=px((12, 5)), width=0,
                    relief="flat", bordercolor=CARD_, lightcolor=CARD_, darkcolor=CARD_)
        s.map("TButton", background=[("active", hi)], foreground=[("disabled", p["FAINT"])],
              lightcolor=[("active", hi)], darkcolor=[("active", hi)], bordercolor=[("active", hi)])
        s.configure("Accent.TButton", background=ACC, foreground="#000000",
                    font=fonts.semi(10), padding=px((14, 6)),
                    bordercolor=ACC, lightcolor=ACC, darkcolor=ACC)
        s.map("Accent.TButton", background=[("active", p["ACCENT_HI"])],
              lightcolor=[("active", p["ACCENT_HI"])], darkcolor=[("active", p["ACCENT_HI"])],
              bordercolor=[("active", p["ACCENT_HI"])])
        # Pill chips, Spotify / Android style: a filled grey pill, inverted (white, black text) when on.
        s.configure("Tab.TButton", background=CARD_, foreground=FG_, padding=px((14, 5)),
                    font=fonts.semi(9), bordercolor=CARD_, lightcolor=CARD_, darkcolor=CARD_)
        s.map("Tab.TButton", background=[("active", hi)], foreground=[("active", FG_)],
              lightcolor=[("active", hi)], darkcolor=[("active", hi)], bordercolor=[("active", hi)])
        s.configure("TabOn.TButton", background="#ffffff", foreground="#000000",
                    padding=px((14, 5)), font=fonts.semi(9),
                    bordercolor="#ffffff", lightcolor="#ffffff", darkcolor="#ffffff")
        s.map("TabOn.TButton", background=[("active", "#e6e6e6")], foreground=[("active", "#000000")],
              lightcolor=[("active", "#e6e6e6")], darkcolor=[("active", "#e6e6e6")])
        # The three places in the top bar: bigger pills.
        s.configure("Nav.TButton", background=PANEL_, foreground=DIM_, padding=px((16, 6)),
                    font=fonts.semi(11), bordercolor=PANEL_, lightcolor=PANEL_, darkcolor=PANEL_)
        s.map("Nav.TButton", background=[("active", CARD_)], foreground=[("active", FG_)],
              lightcolor=[("active", CARD_)], darkcolor=[("active", CARD_)], bordercolor=[("active", CARD_)])
        s.configure("NavOn.TButton", background=CARD_, foreground=FG_, padding=px((16, 6)),
                    font=fonts.semi(11), bordercolor=CARD_, lightcolor=CARD_, darkcolor=CARD_)
        s.map("NavOn.TButton", background=[("active", hi)], lightcolor=[("active", hi)],
              darkcolor=[("active", hi)], bordercolor=[("active", hi)])
        s.configure("Link.TButton", background=PANEL_, foreground=DIM_, padding=px((6, 2)),
                    font=fonts.semi(9), bordercolor=PANEL_, lightcolor=PANEL_, darkcolor=PANEL_)
        s.map("Link.TButton", background=[("active", PANEL_)], foreground=[("active", FG_)],
              lightcolor=[("active", PANEL_)], darkcolor=[("active", PANEL_)], bordercolor=[("active", PANEL_)])
        s.configure("TEntry", fieldbackground=CARD_, foreground=FG_, insertcolor=FG_,
                    padding=px(7), bordercolor=CARD_, lightcolor=CARD_, darkcolor=CARD_,
                    selectbackground=ACC, selectforeground="#000000")
        s.map("TEntry", bordercolor=[("focus", ACC)], lightcolor=[("focus", CARD_)],
              fieldbackground=[("readonly", CARD_)])
        s.configure("Search.TEntry", padding=px((12, 9)), font=fonts.ui(11))
        rh = px(52)
        for name in ("Ember.Treeview", "Treeview"):
            s.configure(name, background=PANEL_, fieldbackground=PANEL_, foreground=FG_,
                        rowheight=rh, font=fonts.ui(10), indent=0, **flat)
            s.layout(name, [("Treeview.treearea", {"sticky": "nswe"})])  # no border
            s.map(name, background=[("selected", SEL)], foreground=[("selected", FG_)])
        s.configure("Small.Ember.Treeview", rowheight=px(44))
        # rows never expand: drop the expander's indent so the cover sits at the edge
        s.layout("Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
            ("Treeitem.image", {"side": "left", "sticky": ""}),
            ("Treeitem.focus", {"side": "left", "sticky": "", "children": [
                ("Treeitem.text", {"side": "left", "sticky": ""})]})]})])
        s.configure("Treeview.Item", padding=px((8, 0, 0, 0)))
        s.configure("Treeview.Heading", background=PANEL_, foreground=DIM_, relief="flat",
                    font=fonts.semi(9), padding=px((4, 4)), **flat)
        s.configure("Vertical.TScrollbar", background=THUMB, troughcolor=PANEL_,
                    arrowcolor=PANEL_, gripcount=0, arrowsize=px(6), relief="flat", **flat)
        s.map("Vertical.TScrollbar", background=[("active", "#8a8a8a")])
        for w in ("TCheckbutton", "TRadiobutton"):
            # clam draws the box/dot from indicatorbackground + indicatorforeground: an
            # orange fill with a black mark when on (7:1), an empty card when off.
            s.configure(w, background=PANEL_, foreground=FG_, font=fonts.ui(10),
                        indicatorbackground=CARD_, indicatorforeground=CARD_,
                        indicatorcolor=CARD_, upperbordercolor=TRACK, lowerbordercolor=TRACK,
                        indicatormargin=px((0, 0, 8, 0)), indicatorsize=px(14))
            s.map(w, background=[("active", PANEL_)], foreground=[("disabled", p["FAINT"])],
                  indicatorbackground=[("disabled", PANEL_), ("selected", ACC), ("pressed", p["CARD_HI"]),
                                       ("!selected", CARD_)],
                  indicatorforeground=[("selected", "#000000"), ("!selected", CARD_)],
                  indicatorcolor=[("selected", ACC), ("!selected", CARD_)],
                  upperbordercolor=[("selected", ACC), ("!selected", TRACK)],
                  lowerbordercolor=[("selected", ACC), ("!selected", TRACK)])
        # Tk's own widgets (menus, listboxes, dialogs built from tk.*) read the option database.
        r = self.root
        for k, v in (("*Menu.background", CARD_), ("*Menu.foreground", FG_),
                     ("*Menu.activeBackground", hi), ("*Menu.activeForeground", FG_),
                     ("*Menu.disabledForeground", DIM_), ("*Menu.selectColor", ACC),
                     ("*Menu.relief", "flat"), ("*Menu.borderWidth", 0),
                     ("*Listbox.background", CARD_), ("*Listbox.foreground", FG_),
                     ("*Toplevel.background", PANEL_)):
            r.option_add(k, v)

    # ---------- theme / glass ----------
    def tint(self, w, role="PANEL"):
        """Remember a tk (not ttk) widget so theme changes repaint it."""
        self._tint.append((w, role))
        return w

    def set_theme(self, name):
        if name == self.theme:
            return
        self.theme = name
        self.settings["theme"] = name
        self.settings["glass"] = name == "glass"
        storage.save_settings(self.settings)
        self._apply_glass()

    def _apply_glass(self, small=None):
        if small is not None:
            self._bd_small = small
            if not self.glass_on and self.pal.get("_theme") == "dark":
                return          # a new cover only matters to the Glass theme
        p = self.pal = theme.palette(self.theme, self._bd_small if self.glass_on else None)
        p["_theme"] = self.theme
        self._style(p)
        self._panel = p["PANEL"]
        widgets.COLORS.update(tip_bg=p["CARD_HI"], tip_fg=p["FG"], hover=p["HOVER"],
                              accent=p["ACCENT"], accent_hi=p["ACCENT_HI"], fg=p["FG"],
                              dim=p["DIM"], faint=p["FAINT"], card_low=p["CARD_LOW"])
        if self.glass_on:
            self._bd_size = None
            self._render_backdrop()
        else:
            self._bd_photo = None
            self.backdrop.config(image="", bg=p["BG"])
        self._restyle_tables()

    def _render_backdrop(self):
        self._bd_job = None
        if not self.glass_on:
            return
        size = (self.root.winfo_width(), self.root.winfo_height())
        if size == self._bd_size or size[0] < 50:
            return  # nothing changed, skip the work
        self._bd_size = size
        self._bd_photo = ImageTk.PhotoImage(glass.fill(self._bd_small, *size))
        self.backdrop.config(image=self._bd_photo)

    def _on_resize(self, e):
        # Only the window itself, and only once the drag settles.
        if e.widget is not self.root:
            return
        if self._fit_job:
            self.root.after_cancel(self._fit_job)
        self._fit_job = self.root.after(60, self._fit)
        if self.glass_on:
            if self._bd_job:
                self.root.after_cancel(self._bd_job)
            self._bd_job = self.root.after(200, self._render_backdrop)

    def _fit(self):
        """Small windows: squeeze the layout instead of cutting things off."""
        self._fit_job = None
        try:
            bw = self.bar.winfo_width()
            if bw < px(1000):
                self.vol.grid_remove()
            else:
                self.vol.grid()
            # the mini title gets what's left of its column, in one line
            # (cover, its gap, the equaliser and the heart are measured, so the heart is
            # never pushed under the controls column)
            self._mini_w = max(px(80), self.mini.winfo_width() - ART - px(10) - self.eq.winfo_reqwidth()
                               - px(6) - self.heart.winfo_reqwidth() - px(6) - px(4))
            self._set_np_title()
            self._home_fit()
            self._grid_fit()
            # the side panel gives way on a narrow window
            if self.side_open and self.root.winfo_width() < px(900):
                self.close_side()
        except (tk.TclError, AttributeError):
            pass

    def _restyle_tables(self):
        p = self.pal
        for tl in self._lists():
            tl.restyle(p)
        keep = []
        for w, role in self._tint:
            try:
                if not w.winfo_exists():
                    continue
                c = p[role]
                if hasattr(w, "recolor"):
                    w.recolor(c)
                else:
                    w.config(bg=c)
                keep.append((w, role))
            except tk.TclError:
                pass
        self._tint = keep
        if hasattr(self, "seek"):
            self.seek.recolor(p["PANEL"], TRACK)
            self.vol.recolor(p["PANEL"], TRACK)
            self.eq.config(bg=p["PANEL"])
        if hasattr(self, "lyr_text"):
            self.lyr_text.config(bg=p["PANEL"], fg=LYRIC, selectbackground=p["PANEL"],
                                 inactiveselectbackground=p["PANEL"])
            self.lyr_text.tag_configure("cur", foreground=p["ACCENT"])
            self.lyr_text.tag_configure("note", foreground=p["DIM"])
            self.lyr_text.tag_configure("src", foreground=p["DIM"])
        if hasattr(self, "sugg"):
            self.sugg.config(bg=p["CARD"], fg=p["FG"], selectbackground=p["ACCENT"],
                             highlightbackground=p["LINE_SOFT"])
        if getattr(self, "coll_head", None) is not None:
            self._coll_header()
        if getattr(self, "npf", None) is not None:
            self._npf_colors()

    def _lists(self):
        return [x for x in (getattr(self, "res_list", None), getattr(self, "lib_list", None),
                            getattr(self, "coll_list", None), getattr(self, "q_list", None),
                            getattr(self, "npf_q", None)) if x]

    # ---------- layout ----------
    def icon_btn(self, parent, icon, command, tip, role="PANEL", **kw):
        b = IconButton(parent, icon, command, tip=tip, bg=self.pal[role], **kw)
        return self.tint(b, role)

    def _build(self):
        r = self.root
        # Glass backdrop: one label behind everything, holding the blurred art.
        self.backdrop = tk.Label(r, bd=0, bg=BG)
        self.backdrop.place(x=0, y=0, relwidth=1, relheight=1)
        self.backdrop.lower()
        r.columnconfigure(0, weight=1)
        r.columnconfigure(1, weight=0)
        r.rowconfigure(1, weight=1)
        self.status_var = tk.StringVar(value="Ready")
        self._toast_job = None

        # ---- top bar: logo, the three places, settings ----
        top = ttk.Frame(r, style="Glass.TFrame", padding=px((12, 6)))
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=px(14), pady=px((12, 0)))
        try:
            img = Image.open(os.path.join(storage.RES, "assets", "logo-256.png"))
            self._logo = ImageTk.PhotoImage(img.resize((px(24), px(24)), Image.LANCZOS))
            ttk.Label(top, image=self._logo, style="Panel.TLabel").pack(side="left")
        except Exception:
            pass
        ttk.Label(top, text="Ember", style="Logo.TLabel").pack(side="left", padx=px((6, 18)))
        self.tabs = {}
        self.tab = "home"
        self.page = None
        self._mix_req = None
        for key, txt in (("home", "Home"), ("search", "Search"), ("library", "Library")):
            b = ttk.Button(top, text=txt, style="Nav.TButton", command=lambda k=key: self.show_tab(k))
            b.pack(side="left", padx=px((0, 4)))
            self.tabs[key] = b
        self.gear_btn = self.icon_btn(top, "gear", self.show_settings, "Settings")
        self.gear_btn.pack(side="right")
        self.update_btn = ttk.Button(top, text="", style="Accent.TButton", command=self.do_update)

        # ---- the page area ----
        host = self.page_host = ttk.Frame(r, style="Glass.TFrame")
        host.grid(row=1, column=0, sticky="nsew", padx=px((14, 14)), pady=px((10, 6)))
        host.columnconfigure(0, weight=1)
        host.rowconfigure(0, weight=1)
        self.toast = tk.Label(r, bd=0, padx=px(16), pady=px(8), font=fonts.ui(10), justify="center")
        self.pages = {}
        self._build_home()
        self._build_search()
        self._build_library()
        self._build_collection()

        # ---- side panel: Up next / Lyrics, only when asked for ----
        self._build_side()

        # ---- player bar: the miniplayer ----
        self._build_bar()
        self._build_np_full()

    def _page(self, key):
        """Show one page (home, search, library, collection)."""
        if self.page == key:
            return
        for k, f in self.pages.items():
            if k == key:
                f.grid(row=0, column=0, sticky="nsew")
            else:
                f.grid_remove()
        self.page = key
        self.toast.place_forget()

    def _tab_on(self, key):
        self.tab = key
        for k, b in self.tabs.items():
            b.config(style="NavOn.TButton" if k == key else "Nav.TButton")

    def show_tab(self, key):
        if key == "home":
            self._tab_on("home")
            self.back_stack = []
            self._page("home")
            self._home_load()
        elif key == "search":
            self._tab_on("search")
            self.back_stack = []
            self._page("search")
            self.search_entry.focus_set()
        elif key == "library":
            self.show_library()
        elif key in ("daily", "new", "picks"):   # older names: open that mix's page
            self._tab_on("home")
            self.open_shelf({"daily": "daily", "new": "finds", "picks": "picks"}[key])

    # ---------- menus and dialogs ----------
    def _menu(self):
        p = self.pal
        return tk.Menu(self.root, tearoff=0, bg=p["CARD"], fg=p["FG"],
                       activebackground=p["CARD_HI"], activeforeground=p["FG"],
                       disabledforeground=p["DIM"], selectcolor=p["ACCENT"], bd=0,
                       relief="flat", font=fonts.ui(10))

    def _popup(self, menu, widget=None, event=None):
        try:
            if event is not None:
                menu.tk_popup(event.x_root, event.y_root)
            else:
                menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())
        finally:
            menu.grab_release()

    def _fill(self, m, acts):
        """acts: (label, fn), None for a separator, (label, [sub acts]) for a submenu."""
        for a in acts:
            if a is None:
                m.add_separator()
            elif isinstance(a[1], list):
                sub = self._menu()
                self._fill(sub, a[1])
                m.add_cascade(label=fonts.safe(a[0]), menu=sub)
            elif a[1] is None:
                m.add_command(label=fonts.safe(a[0]), state="disabled")
            else:
                m.add_command(label=fonts.safe(a[0]), command=a[1])
        return m

    def _dialog(self, title):
        p = self.pal
        win = tk.Toplevel(self.root, bg=p["PANEL"])
        win.title(title)
        win.transient(self.root)
        win.resizable(False, False)
        body = ttk.Frame(win, style="Panel.TFrame", padding=px(18))
        body.pack(fill="both", expand=True)
        return win, body

    def _center(self, win, third=False):
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - win.winfo_height()) // (3 if third else 2))
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _modal(self, win):
        try:
            win.grab_set()
        except tk.TclError:
            pass
        win.wait_window()

    def _ask(self, title, prompt, initial=""):
        """A themed text prompt (Tk's simpledialog is grey on Linux). None if cancelled."""
        win, body = self._dialog(title)
        out = [None]
        ttk.Label(body, text=prompt, style="Panel.TLabel", wraplength=px(360)).pack(anchor="w")
        var = tk.StringVar(value=initial)
        e = ttk.Entry(body, textvariable=var, width=40)
        e.pack(fill="x", pady=px((8, 14)))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.pack(anchor="e")

        def ok(ev=None):
            out[0] = var.get()
            win.destroy()
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="left", padx=px((0, 8)))
        ttk.Button(row, text="OK", style="Accent.TButton", command=ok).pack(side="left")
        e.bind("<Return>", ok)
        win.bind("<Escape>", lambda ev: win.destroy())
        self._center(win, third=True)
        e.focus_set()
        e.select_range(0, "end")
        self._modal(win)
        return out[0]

    def _confirm(self, title, text, ok="Delete"):
        win, body = self._dialog(title)
        out = [False]
        ttk.Label(body, text=text, style="Panel.TLabel", wraplength=px(380),
                  justify="left").pack(anchor="w", pady=px((0, 14)))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.pack(anchor="e")

        def yes():
            out[0] = True
            win.destroy()
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="left", padx=px((0, 8)))
        b = ttk.Button(row, text=ok, style="Accent.TButton", command=yes)
        b.pack(side="left")
        win.bind("<Escape>", lambda ev: win.destroy())
        win.bind("<Return>", lambda ev: yes())
        self._center(win, third=True)
        b.focus_set()
        self._modal(win)
        return out[0]

    # ---------- keys ----------
    def _keys(self):
        r = self.root

        def not_typing(fn):
            def h(e):
                if isinstance(e.widget, (tk.Entry, ttk.Entry, tk.Text, tk.Spinbox)) \
                        and e.widget is not getattr(self, "lyr_text", None):
                    return
                fn()
                return "break"
            return h
        r.bind("<space>", not_typing(self.toggle))
        r.bind("<Control-Right>", lambda e: self.next())
        r.bind("<Control-Left>", lambda e: self.prev())
        r.bind("<Control-s>", lambda e: self.toggle_shuffle())
        r.bind("<Control-r>", lambda e: self.cycle_repeat())
        r.bind("<Control-Up>", lambda e: self._nudge_volume(5))
        r.bind("<Control-Down>", lambda e: self._nudge_volume(-5))
        r.bind("<Control-l>", lambda e: self.toggle_side("lyrics"))
        r.bind("<Control-t>", lambda e: self._sleep_menu())
        r.bind("<Control-q>", lambda e: self.toggle_side("queue"))
        # Going to a page while the full player covers the window brings the page up.
        r.bind("<Control-Key-1>", lambda e: (self._npf_away(), self.show_tab("home")))
        r.bind("<Control-Key-2>", lambda e: (self._npf_away(), self.show_tab("search")))
        r.bind("<Control-Key-3>", lambda e: (self._npf_away(), self.show_tab("library")))
        r.bind("<F1>", lambda e: self.show_help())
        r.bind("<F11>", lambda e: self.toggle_fullscreen())
        r.bind("<Escape>", self._escape)
        r.bind("<Control-n>", lambda e: self.toggle_np_full())
        r.bind("<BackSpace>", not_typing(self.go_back))
        r.bind("<Alt-Left>", lambda e: self.go_back())
        if MAC:
            r.bind("<Command-f>", lambda e: self._focus_search())
            r.bind("<Control-Command-f>", lambda e: self.toggle_fullscreen())
        for key, fn in (("<XF86AudioPlay>", self.toggle), ("<XF86AudioNext>", self.next),
                        ("<XF86AudioPrev>", self.prev)):
            try:
                r.bind(key, lambda e, f=fn: f())
            except tk.TclError:
                pass  # this system has no such key
        r.bind("<Control-f>", lambda e: self._focus_search())

    def _escape(self, e=None):
        """Esc steps back one layer: Lyrics / Up next in the player, the full player,
        then fullscreen, then the side panel."""
        if self.npf_open and self.npf_mode:
            self.npf_set_mode(None)       # first back to the cover
        elif self.npf_open:
            self.close_np_full()
        elif self.fullscreen:
            self.toggle_fullscreen(False)
        else:
            self.close_side()

    def toggle_fullscreen(self, on=None):
        """F11: the whole window fills the screen (no title bar); F11 or Esc leaves."""
        on = (not self.fullscreen) if on is None else bool(on)
        if on == self.fullscreen:
            return
        try:
            self.root.attributes("-fullscreen", on)
        except tk.TclError:
            return
        self.fullscreen = on
        self._bd_size = None
        self.root.after(120, self._fit)
        if self.npf_open:
            self.root.after(150, lambda: self.npf_open and not self._npf_job and self._npf_place(0))

    def _npf_away(self):
        """Close the full player at once (no slide), so a page or panel asked for shows."""
        if self.npf_open:
            if self._npf_job:
                self.root.after_cancel(self._npf_job)
                self._npf_job = None
            self.npf.place_forget()
            self.npf_open = False
            self.npf_off = self._npf_closed_off()
            self.expand_btn.set_icon("up")
            self._side_buttons()

    def _focus_search(self):
        self._npf_away()
        self.show_tab("search")
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")

    # ---------- search page ----------
    def _build_search(self):
        f = self.pages["search"] = ttk.Frame(self.page_host, style="Panel.TFrame", padding=px((18, 16)))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(3, weight=1)
        ttk.Label(f, text="Search", style="Big.TLabel").grid(row=0, column=0, sticky="w")
        row = ttk.Frame(f, style="Panel.TFrame")
        row.grid(row=1, column=0, sticky="ew", pady=px((10, 0)))
        row.columnconfigure(0, weight=1)
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(row, textvariable=self.search_var, style="Search.TEntry")
        self.search_entry.grid(row=0, column=0, sticky="ew")
        self.search_entry.bind("<Return>", self._enter)
        self.search_entry.bind("<KP_Enter>", self._enter)
        self._suggest_box(f)
        # Songs or Playlists: what the search box looks for.
        self.search_mode = "songs"
        self.view = "tracks"
        self.pl_results = []
        chips = ttk.Frame(row, style="Panel.TFrame")
        chips.grid(row=0, column=1, padx=px((10, 0)))
        self.mode_btns = {}
        for key, txt in (("songs", "Songs"), ("playlists", "Playlists")):
            b = ttk.Button(chips, text=txt, style="Tab.TButton",
                           command=lambda k=key: self.set_search_mode(k))
            b.pack(side="left", padx=px((0, 6)))
            self.mode_btns[key] = b
        self.mode_btns["songs"].config(style="TabOn.TButton")
        self.res_head = ttk.Label(f, text="", style="Sub.TLabel")
        self.res_head.grid(row=2, column=0, sticky="w", pady=px((12, 6)))
        self.res_list = TrackList(self, f, cols=("artist", "flags", "dur"))
        self.res_list.frame.grid(row=3, column=0, sticky="nsew")
        self.res_list.on_activate = self._res_activate
        self.res_list.on_menu = self._res_menu
        self.res_tree = self.res_list.tree
        self.res_hint = ttk.Label(f, text="Find songs, artists and playlists. Press Enter to search.",
                                  style="Dim.TLabel")
        self.res_hint.place(in_=self.res_list.frame, relx=0.5, rely=0.25, anchor="center")

    def set_search_mode(self, mode):
        self.search_mode = mode
        for k, b in self.mode_btns.items():
            b.config(style="TabOn.TButton" if k == mode else "Tab.TButton")
        if self.search_var.get().strip():
            self.search()

    # ---------- search suggestions ----------
    def _suggest_box(self, parent):
        """A drop-down of YouTube Music suggestions under the search box, filled while typing."""
        self._sugg_after = None
        p = self.pal
        self.sugg = tk.Listbox(parent, bg=p["CARD"], fg=p["FG"], selectbackground=ACCENT,
                               selectforeground="#000000", activestyle="none",
                               highlightthickness=1, highlightbackground=p["LINE_SOFT"],
                               borderwidth=0, relief="flat", font=fonts.ui(10), height=0)
        e = self.search_entry
        e.bind("<KeyRelease>", self._typed, add="+")
        e.bind("<Down>", lambda ev: self._sugg_move(1))
        e.bind("<Up>", lambda ev: self._sugg_move(-1))
        e.bind("<Escape>", lambda ev: self._sugg_hide())
        e.bind("<FocusOut>", lambda ev: self.root.after(150, self._sugg_hide), add="+")
        self.sugg.bind("<ButtonRelease-1>", lambda ev: self._sugg_pick())
        self.sugg.bind("<Motion>", lambda ev: (self.sugg.selection_clear(0, "end"),
                                               self.sugg.selection_set(self.sugg.nearest(ev.y))))

    def _typed(self, ev):
        if ev.keysym in ("Up", "Down", "Return", "KP_Enter", "Escape", "Tab"):
            return
        if self._sugg_after:
            self.root.after_cancel(self._sugg_after)
        q = self.search_var.get().strip()
        if not q:
            self._sugg_hide()
            return
        self._sugg_after = self.root.after(220, lambda: self._sugg_fetch(q))

    def _sugg_fetch(self, q):
        self._sugg_after = None

        def done(items):
            # Only if they're still typing that same thing
            if self.search_var.get().strip() == q and self.root.focus_get() is self.search_entry:
                self._sugg_show(items)
        self.run_bg(self.ytm.suggest, (q,), done=done, fail=lambda e: None)

    def _sugg_show(self, items):
        self.sugg.delete(0, "end")
        if not items:
            self._sugg_hide()
            return
        for it in items:
            self.sugg.insert("end", "  " + it)
        self.sugg.config(height=len(items))
        self.sugg.place(in_=self.search_entry, x=0, rely=1, relwidth=1, y=px(2))
        self.sugg.lift()

    def _sugg_hide(self):
        self.sugg.place_forget()

    def _sugg_open(self):
        return bool(self.sugg.winfo_ismapped() and self.sugg.size())

    def _sugg_move(self, step):
        if not self._sugg_open():
            return
        cur = self.sugg.curselection()
        i = (cur[0] + step) if cur else (0 if step > 0 else self.sugg.size() - 1)
        i = max(0, min(self.sugg.size() - 1, i))
        self.sugg.selection_clear(0, "end")
        self.sugg.selection_set(i)
        self.sugg.see(i)
        return "break"

    def _sugg_pick(self):
        cur = self.sugg.curselection()
        if not cur:
            return
        self.search_var.set(self.sugg.get(cur[0]).strip())
        self.search_entry.icursor("end")
        self.search()

    def _enter(self, ev=None):
        if self._sugg_open() and self.sugg.curselection():
            self._sugg_pick()
        else:
            self.search()


    # ---------- search ----------
    def search(self):
        self._sugg_hide()
        q = self.search_var.get().strip()
        if not q:
            return
        if self.tab != "search":
            self._tab_on("search")
        self.back_stack = []
        self._page("search")
        self.res_hint.place_forget()
        self.res_head.config(text=f"Searching \u201c{q}\u201d\u2026")
        self.status(f"Searching \u201c{q}\u201d\u2026")
        self._mix_req = token = object()
        if self.search_mode == "playlists":
            def got(lists):
                if self._mix_req is token:
                    self.res_head.config(text=f"Playlists for \u201c{q}\u201d")
                    self._show_playlists(lists)
            return self.run_bg(self.ytm.search_playlists, (q,), done=got)

        def done(tracks):
            if self._mix_req is token:
                self.res_head.config(text=f"Songs for \u201c{q}\u201d")
                self._show_results(tracks)
        self.run_bg(self.ytm.search, (q,), done=done)

    def _show_playlists(self, lists):
        self.view = "playlists"
        self.pl_results = lists
        self.results = []
        # "20 songs" needs more room than "3:45"
        self.res_tree.column("dur", width=px(90), minwidth=px(90))
        self.res_list.set([{"text": p["title"], "artist": p["author"],
                            "dur": (p["count"] + " songs") if p.get("count") else "",
                            "img": ("url", p.get("thumb"))} for p in lists])
        if lists:
            self.res_tree.selection_set("0")
            self.res_tree.focus_set()
        if not lists:
            self.res_head.config(text="No playlists found")

    def _show_results(self, tracks):
        self.view = "tracks"
        self.results = tracks
        self.res_tree.column("dur", width=px(54), minwidth=px(28))
        self.res_list.set(self._track_items(tracks))
        if tracks:
            self.res_tree.selection_set("0")
            self.res_tree.focus_set()
        else:
            self.res_head.config(text="No results")

    def _track_items(self, tracks, offline_dim=False):
        cur = self.current["id"] if self.current else None
        out = []
        for t in tracks:
            flags = ("\u2665" if self.taste.is_liked(t["id"]) else "") + \
                (" \u2713" if t["id"] in self.saved else " \u2913" if t["id"] in self.downloading else "")
            tags = ["playing"] if t["id"] == cur else []
            if offline_dim and not self.online and t["id"] not in self.saved:
                tags.append("off")
            out.append({"text": t.get("title", ""), "artist": t.get("artist", ""),
                        "flags": flags.strip(), "dur": t.get("duration", ""),
                        "img": ("url", cover_of(t, 120)), "tags": tags})
        return out

    def _res_activate(self, i):
        if self.view == "playlists":
            return self.open_online_playlist(self.pl_results[i])
        if 0 <= i < len(self.results):
            self.play_list(self.results, i)

    def _res_menu(self, i, e):
        if self.view == "playlists":
            p = self.pl_results[i]
            acts = [("Open", lambda: self.open_online_playlist(p)),
                    ("Play", lambda: self._with_playlist(p, lambda info: self.play_list(info["tracks"], 0))),
                    ("Add to queue", lambda: self._with_playlist(p, lambda info: self.enqueue(info["tracks"]))),
                    None,
                    ("Save to Library", lambda: self._with_playlist(p, self._keep_online)),
                    ("Save and download", lambda: self._with_playlist(
                        p, lambda info: self._keep_online(info, download=True)))]
            return self._popup(self._fill(self._menu(), acts), event=e)
        self._song_menu(self.results[i], e)

    # ---------- shared song actions ----------
    def play_list(self, tracks, i=0, shuffle=False):
        """Play a list from song i (offline: only its downloaded songs)."""
        tracks = list(tracks)
        if not tracks:
            return
        pick = tracks[i] if 0 <= i < len(tracks) else tracks[0]
        ok = library.offline_playable(tracks, self.saved, self.online)
        if not ok:
            return self.status("You're offline and none of these are downloaded")
        if pick not in ok:
            return self.status("You're offline and this song isn't downloaded")
        self.queue = list(ok)
        start = ok.index(pick)
        if shuffle and not self.shuffle:
            self.shuffle = True     # the Shuffle buttons turn shuffle on, and it shows
            self._mode_buttons()
        if self.shuffle:
            if shuffle:             # "Shuffle" a list: start anywhere in it
                start = random.randrange(len(self.queue))
            self.index = start
            self._shuffle_from_current(orig=ok)
            start = 0
        else:
            self._orig = None
        self.play_index(start)

    def enqueue(self, tracks):
        self.queue.extend(tracks)
        if getattr(self, "_orig", None) is not None:
            self._orig.extend(tracks)
        self._refresh_queue()
        self.status(f"Added {library.songs(len(tracks))} to Up next" if len(tracks) != 1
                    else f"Added to Up next: {tracks[0]['title']}")

    def _orig_after_current(self, t):
        """While shuffled, a song put after the current one goes after it in the
        original order too, so turning shuffle off keeps it next."""
        orig = getattr(self, "_orig", None)
        if orig is None:
            return
        cur = self.current
        k = next((n for n, x in enumerate(orig) if x is cur), len(orig) - 1)
        orig.insert(k + 1, t)

    def play_next(self, t):
        pos = self.index + 1
        self._orig_after_current(t)
        self.queue.insert(pos, t)
        self._refresh_queue()
        self.status(f"Plays next: {t['title']}")

    def play_now(self, t):
        pos = self.index + 1
        self._orig_after_current(t)
        self.queue.insert(pos, t)
        self.play_index(pos)

    def start_radio(self, t):
        """A radio from a song. From the song already playing, it keeps playing from
        where it is and only Up next is replaced; from any other song, that song plays
        first. If the radio can't be fetched, nothing changes."""
        from_current = bool(self.current and self.current.get("id") == t["id"])
        self.status(f"Starting radio from {t['title']}\u2026")

        def done(tracks):
            seen, more = {t["id"]}, []
            for x in tracks or []:
                if x.get("id") and x["id"] not in seen:
                    seen.add(x["id"])
                    more.append(x)
            if not more:
                return self.status("Couldn't start a radio. Check your connection.")
            if from_current and self.current and 0 <= self.index < len(self.queue):
                # The song keeps playing; it may have moved on while the radio loaded.
                cur = self.current.get("id")
                self.queue = self.queue[:self.index + 1] + [x for x in more if x["id"] != cur]
                self._new_list_order(self.index + 1)
                self._refresh_queue()
                self.status(f"Radio from {t['title']}: {library.songs(len(more))} up next")
            else:
                self.queue = [t] + more
                self._new_list_order(1)
                self.play_index(0)

        def fail(_e):
            self.status("Couldn't start a radio. Check your connection.")
        self.run_bg(self.ytm.radio, (t["id"],), done=done, fail=fail)

    def _new_list_order(self, frm):
        """A radio plays in its own order (like the phone app): shuffle goes off."""
        self._orig = None
        if getattr(self, "shuffle", False):
            self.shuffle = False
            if hasattr(self, "_mode_buttons"):
                self._mode_buttons()

    def _playlist_menu(self, tracks):
        """The "Add to playlist" submenu: a new one, then every playlist."""
        acts = [("New playlist\u2026", lambda: self.add_to_playlist(tracks))]
        names = [n for n, _ in library.sorted_playlists(self.playlists, False)]
        if names:
            acts.append(None)
            acts += [(n if len(n) < 40 else n[:39] + "\u2026", lambda n=n: self.add_to_playlist(tracks, n))
                     for n in names[:30]]
        return acts

    def _song_acts(self, t):
        liked = self.taste.is_liked(t["id"])
        acts = [("Play", lambda: self.play_now(t)), ("Play next", lambda: self.play_next(t)),
                ("Add to queue", lambda: self.enqueue([t])), ("Start radio", lambda: self.start_radio(t)),
                ("Add to playlist", self._playlist_menu([t])), None,
                ("Remove from Liked Songs" if liked else "Add to Liked Songs", lambda: self.toggle_like(t))]
        if t["id"] in self.saved:
            acts.append(("Remove download", lambda: self.delete_saved(t)))
        elif t["id"] in self.downloading:
            acts.append(("Downloading\u2026", None))
        else:
            acts.append(("Download", lambda: self.download(t)))
        return acts

    def _song_menu(self, t, e, extra=()):
        acts = self._song_acts(t) + list(extra)
        self._popup(self._fill(self._menu(), acts), event=e)

    # ---------- online playlists ----------
    def _with_playlist(self, p, then):
        """Fetch an online playlist's songs, then call then(info)."""
        if not p:
            return
        self.status(f"Loading \u201c{p['title']}\u201d\u2026")
        self.run_bg(self.ytm.playlist, (p["id"],), done=then)

    def open_online_playlist(self, p=None):
        p = p or self._selected_playlist()
        if not p:
            return

        def done(info):
            self.open_collection({"kind": "online", "key": "online:" + p["id"], "eyebrow": "PLAYLIST",
                                  "title": info["title"], "sub": f"{info['author']} \u00b7 "
                                  f"{library.songs(len(info['tracks']))}", "tracks": info["tracks"],
                                  "info": info, "thumb": p.get("thumb")})
        self._with_playlist(p, done)

    def _selected_playlist(self):
        i = self.res_list.selected()
        return self.pl_results[i] if i is not None and self.view == "playlists" else None

    # ---------- Home ----------
    # Shelves in Android's order. Each: key, title, subtitle, how it loads.
    SHELVES = (("because", "Because you played", "", "tracks"),
               ("picks", "Senvor's Picks", "", "tracks"),
               ("artists", "Your top artists", "From what you play most", "artists"),
               ("finds", "New Finds", "Fresh artists for you", "tracks"),
               ("recent", "Recently played", "Jump back in", "tracks"),
               ("trending", "Trending in India", "What everyone is playing", "tracks"),
               ("repeat", "On repeat", "Your most played", "tracks"))

    def _build_home(self):
        sf = self.home = ScrollFrame(self.page_host, bg=self.pal["PANEL"])
        self.tint(sf, "PANEL")
        self.pages["home"] = sf
        inner = sf.inner
        inner.columnconfigure(0, weight=1)
        pad = px(18)
        head = ttk.Frame(inner, style="Panel.TFrame")
        head.grid(row=0, column=0, sticky="ew", padx=pad, pady=px((16, 4)))
        head.columnconfigure(0, weight=1)
        self.greet = ttk.Label(head, text=greeting(), style="Big.TLabel")
        self.greet.grid(row=0, column=0, sticky="w")
        self.home_refresh = self.icon_btn(head, "refresh", lambda: self._home_load(force=True),
                                          "Refresh Home")
        self.home_refresh.grid(row=0, column=1, sticky="e")
        # mood chips: each opens the top playlist for "<mood> songs"
        moods = self.mood_row = ttk.Frame(inner, style="Panel.TFrame")
        moods.grid(row=1, column=0, sticky="ew", padx=pad, pady=px((8, 0)))
        self.mood_btns = [ttk.Button(moods, text=m, style="Tab.TButton",
                                     command=lambda m=m: self.open_mood(m)) for m in MOODS]
        self._mood_cols = None
        # Daily Mix card
        card = ttk.Frame(inner, style="Card.TFrame", padding=px(14))
        card.grid(row=2, column=0, sticky="ew", padx=pad, pady=px((16, 0)))
        card.columnconfigure(1, weight=1)
        self.daily_art = tk.Label(card, bd=0, cursor="hand2")
        self.tint(self.daily_art, "CARD")
        self.daily_art.grid(row=0, column=0, rowspan=4, sticky="nw", padx=px((0, 16)))
        ttk.Label(card, text="DAILY MIX", style="Eyebrow.TLabel").grid(row=0, column=1, sticky="sw")
        t = ttk.Label(card, text="Made for today", style="Title.TLabel", cursor="hand2")
        t.grid(row=1, column=1, sticky="w")
        self.daily_sub = ttk.Label(card, text="Mixing your songs\u2026", style="CardDim.TLabel")
        self.daily_sub.grid(row=2, column=1, sticky="nw")
        acts = ttk.Frame(card, style="Card.TFrame")
        acts.grid(row=3, column=1, sticky="sw", pady=px((10, 0)))
        self.daily_play = self.icon_btn(acts, "play", lambda: self._play_shelf("daily"),
                                        "Play Daily Mix", role="CARD", size=56, glyph=20, filled=True)
        self.daily_play.pack(side="left")
        self.daily_shuf = self.icon_btn(acts, "shuffle", lambda: self._play_shelf("daily", shuffle=True),
                                        "Shuffle Daily Mix", role="CARD", size=48, glyph=20)
        self.daily_shuf.pack(side="left", padx=px((8, 0)))
        self.daily_more = self.icon_btn(acts, "more", lambda: self._shelf_menu("daily", self.daily_more),
                                        "More", role="CARD", size=48, glyph=18)
        self.daily_more.pack(side="left", padx=px((4, 0)))
        for w in (card, self.daily_art, t):
            w.bind("<ButtonRelease-1>", lambda e: self.open_shelf("daily"))
        card.rowconfigure(3, weight=1)
        # shelves
        self.home_data = {"daily": {"title": "Daily Mix", "sub": "Made for today", "tracks": [],
                                    "loading": False, "failed": False}}
        self.shelves = {}
        for i, (key, title, sub, kind) in enumerate(self.SHELVES):
            f = ttk.Frame(inner, style="Panel.TFrame")
            f.grid(row=3 + i, column=0, sticky="ew", padx=pad, pady=px((22, 0)))
            f.columnconfigure(0, weight=1)
            hd = ttk.Frame(f, style="Panel.TFrame")
            hd.grid(row=0, column=0, sticky="ew")
            hd.columnconfigure(0, weight=1)
            sl = ttk.Label(hd, text=sub, style="Sub.TLabel")
            tl = ttk.Label(hd, text=title, style="Section.TLabel")
            sl.grid(row=0, column=0, sticky="w")
            tl.grid(row=1, column=0, sticky="w")
            more = ttk.Button(hd, text="Show all", style="Link.TButton",
                              command=lambda k=key: self.open_shelf(k))
            if kind == "tracks":
                more.grid(row=1, column=1, sticky="e")
            # Play all: icon only, on the title's line, at the right edge (v1.3.12)
            pa = self.icon_btn(hd, "play", lambda k=key: self._play_shelf(k), "Play all",
                               size=48, glyph=18, filled=True, dot=36)
            pa.grid(row=1, column=2, sticky="e", padx=px((8, 0)))
            body = ttk.Frame(f, style="Panel.TFrame")
            body.grid(row=1, column=0, sticky="ew", pady=px((8, 0)))
            self.shelves[key] = {"frame": f, "title": tl, "sub": sl, "body": body, "kind": kind,
                                 "tiles": [], "n": None, "w": None}
            self.home_data[key] = {"title": title, "sub": sub, "tracks": [], "loading": False,
                                   "failed": False}
            f.grid_remove()
        ttk.Frame(inner, style="Panel.TFrame", height=px(24)).grid(row=99, column=0)
        self._home_loaded = 0.0
        sf.canvas.bind("<Configure>", lambda e: self._home_fit(), add="+")

    def _home_load(self, force=False):
        """Fill every shelf in the background, each one showing up as soon as it's ready."""
        self.greet.config(text=greeting())
        if not force and time.time() - self._home_loaded < 600:
            return self._home_fit()
        self._home_loaded = time.time()
        if force:
            self.taste.h.get("mixes", {}).pop("daily", None)
            self.taste.h.get("mixes", {}).pop("new", None)
        busy = [0]

        def load(key, fn, args=(), title=None, sub=None):
            d = self.home_data[key]
            d["loading"], d["failed"] = True, False
            busy[0] += 1
            self.home_refresh.set_on(True, animate=False)

            def done(res):
                busy[0] -= 1
                if busy[0] <= 0:
                    self.home_refresh.set_on(False)
                if isinstance(res, tuple):        # creator_picks: (title, sub, tracks)
                    d["title"], d["sub"], res = res[0], res[1] or "Hand-picked by Senvor", res[2]
                d["tracks"], d["loading"] = list(res or []), False
                self._home_render(key)

            def fail(e):
                busy[0] -= 1
                if busy[0] <= 0:
                    self.home_refresh.set_on(False)
                d["loading"], d["failed"] = False, True
                self._home_render(key)
            if title:
                d["title"] = title
            if sub is not None:
                d["sub"] = sub
            self.run_bg(fn, args, done=done, fail=fail)

        last = self.taste.last_played()
        load("daily", self.taste.daily_mix)
        if last:
            load("because", self.ytm.radio, (last["id"],),
                 title=f"Because you played {last['title']}", sub="")
        load("picks", self.ytm.creator_picks)
        load("artists", self.taste.top_artists)
        load("finds", self.taste.new_finds)
        load("recent", lambda: self.taste.recent(20))
        load("trending", self.taste.trending_india)
        load("repeat", lambda: [v["track"] for _, v in self.taste._top(self.taste.h["songs"], 20)])

    def _home_render(self, key):
        d = self.home_data[key]
        if key == "daily":
            n = len(d["tracks"])
            self.daily_sub.config(text=(f"{library.songs(n)} \u00b7 from your plays" if n and self.taste.has_history()
                                        else f"{library.songs(n)} \u00b7 popular songs to start you off" if n
                                        else "Couldn't make your mix. Check your connection and refresh"
                                        if d["failed"] or not d["loading"] else "Mixing your songs\u2026"))
            urls = [cover_of(t) for t in d["tracks"][:8]]
            ph = self.covers.mosaic(urls, px(132), lambda p: self.daily_art.config(image=p), key="daily-mix")
            self.daily_art.config(image=ph or self.covers.tile("blank", px(132)))
            for b in (self.daily_play, self.daily_shuf, self.daily_more):
                b.set_enabled(bool(n))
            return
        sh = self.shelves[key]
        items = d["tracks"]
        if key == "because" and items:
            items = items[1:] if items[0].get("id") == (self.taste.last_played() or {}).get("id") else items
            d["tracks"] = items
        if not items:
            sh["frame"].grid_remove()
            return
        sh["title"].config(text=d["title"])
        sh["sub"].config(text=d["sub"])
        if not d["sub"]:
            sh["sub"].grid_remove()
        else:
            sh["sub"].grid()
        sh["frame"].grid()
        sh["n"] = None          # rebuild its tiles
        self._shelf_tiles(key)

    def _home_fit(self):
        if self.page != "home":
            return
        try:
            w = self.home.canvas.winfo_width() - 2 * px(18)
        except tk.TclError:
            return
        if w < 50:
            return
        # mood chips flow onto as many rows as they need
        rows, cur, used = [], [], 0
        for b in self.mood_btns:
            bw = b.winfo_reqwidth() + px(8)
            if used + bw > w and cur:
                rows.append(cur)
                cur, used = [], 0
            cur.append(b)
            used += bw
        rows.append(cur)
        shape = tuple(len(r) for r in rows)
        if shape != self._mood_cols:
            self._mood_cols = shape
            frames = getattr(self, "_mood_frames", [])
            while len(frames) < len(rows):
                frames.append(ttk.Frame(self.mood_row, style="Panel.TFrame"))
            self._mood_frames = frames
            for b in self.mood_btns:
                b.pack_forget()
            for i, fr in enumerate(frames):
                if i < len(rows):
                    fr.pack(anchor="w", pady=(0, px(8)))
                    for b in rows[i]:
                        b.pack(in_=fr, side="left", padx=(0, px(8)))
                        b.lift(fr)
                else:
                    fr.pack_forget()
        for key in self.shelves:
            if self.home_data[key]["tracks"]:
                self._shelf_tiles(key)

    def _tile_layout(self, w):
        """How many tiles fit a row, and the cover size that fills it exactly."""
        gap, pad = px(6), px(8)
        n = max(2, int((w + gap) // (px(150) + 2 * pad + gap)))
        cover = int((w - gap * (n - 1)) / n - 2 * pad)
        return n, max(px(96), min(px(190), cover)), gap

    def _shelf_tiles(self, key):
        sh, d = self.shelves[key], self.home_data[key]
        try:
            w = self.home.canvas.winfo_width() - 2 * px(18)
        except tk.TclError:
            return
        if w < 50:
            return
        n, cover, gap = self._tile_layout(w)
        if sh["n"] == (n, cover):
            return
        sh["n"] = (n, cover)
        for t in sh["tiles"]:
            t.destroy()
        sh["tiles"] = []
        bg = self.pal["PANEL"]
        for i, item in enumerate(d["tracks"][:n]):
            if sh["kind"] == "artists":
                a = item
                tile = CoverTile(sh["body"], cover, a["name"], "Artist", bg, round_cover=True,
                                 on_open=lambda a=a: self.open_artist(a))
                url = cover_of({"id": "", "thumb": a.get("thumb")}) if a.get("thumb") else ""
                shape = "circle"
            else:
                t = item
                tile = CoverTile(sh["body"], cover, t.get("title", ""), t.get("artist", ""), bg,
                                 on_play=lambda i=i, k=key: self.play_list(self.home_data[k]["tracks"], i),
                                 on_menu=lambda e, t=t: self._song_menu(t, e))
                url = cover_of(t)
                shape = "round"
            tile.grid(row=0, column=i, padx=(0 if i == 0 else gap, 0), sticky="nw")
            self.tint(tile, "PANEL")
            ph = self.covers.get(url, cover, tile.set_image, shape=shape) if url else None
            if ph is not None:
                tile.set_image(ph)
            elif not url:
                tile.set_image(self.covers.tile("blank", cover, shape))
            sh["tiles"].append(tile)

    def _shelf_songs(self, key):
        """The songs a shelf plays: its tracks, or for the artists shelf, your top songs
        by each of those artists."""
        d = self.home_data[key]
        if self.shelves.get(key, {}).get("kind") == "artists":
            return self.taste.artists_songs(d["tracks"])
        return list(d["tracks"])

    def _play_shelf(self, key, shuffle=False):
        """Plays the shelf in order from its first song, replacing Up next."""
        self.play_list(self._shelf_songs(key), 0, shuffle=shuffle)

    def _shelf_menu(self, key, widget):
        tracks = self.home_data[key]["tracks"]
        acts = [("Open", lambda: self.open_shelf(key)), ("Add to queue", lambda: self.enqueue(tracks)),
                ("Save as playlist\u2026", lambda: self.add_to_playlist(tracks))]
        self._popup(self._fill(self._menu(), acts), widget)

    def open_shelf(self, key):
        d = self.home_data[key]
        eyebrow = {"daily": "DAILY MIX", "picks": "PLAYLIST", "finds": "MIX", "trending": "CHART"}.get(key, "MIX")
        title = d["title"] if key != "daily" else "Daily Mix"
        sub = d["sub"] if key != "daily" else "Made for today"
        tracks = d["tracks"]
        coll = {"kind": "mix", "key": "home:" + key, "eyebrow": eyebrow, "title": title,
                "sub": (sub + " \u00b7 " if sub else "") + library.songs(len(tracks)), "tracks": tracks}
        if not tracks:
            if d["loading"]:
                return self.status(f"Still loading {title}\u2026")
            self._home_loaded = 0
            self._home_load()
            return self.status(f"Loading {title}\u2026")
        self.open_collection(coll)

    def open_mood(self, mood):
        """Like the phone: find "<mood> songs" playlists and open the first."""
        if getattr(self, "_mood_busy", None):
            return
        self._mood_busy = mood
        self.status(f"Finding a {mood} playlist\u2026")

        def got(lists):
            self._mood_busy = None
            if not lists:
                return self.status(f"Couldn't find a {mood} playlist. Check your connection")
            self.open_online_playlist(lists[0])

        def fail(e):
            self._mood_busy = None
            self._error(e)
        self.run_bg(self.ytm.search_playlists, (f"{mood} songs",), done=got, fail=fail)

    def open_artist(self, a):
        self.status(f"Loading {a['name']}\u2026")

        def done(res):
            songs = res[0]
            self.open_collection({"kind": "artist", "key": "artist:" + a["id"], "eyebrow": "ARTIST",
                                  "title": a["name"], "sub": f"Top songs \u00b7 {library.songs(len(songs))}",
                                  "tracks": songs, "thumb": a.get("thumb"), "circle": True})
        self.run_bg(self.ytm.artist, (a["id"],), done=done)

    # ---------- collection page (a playlist, mix, artist, Liked Songs...) ----------
    def _build_collection(self):
        f = self.pages["collection"] = ttk.Frame(self.page_host, style="Panel.TFrame")
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)
        self.coll = None
        self.back_stack = []
        hc = self.coll_head = tk.Canvas(f, height=px(180), bd=0, highlightthickness=0)
        hc.grid(row=0, column=0, sticky="ew")
        hc.bind("<Configure>", lambda e: self._coll_header())
        self._coll_color = None
        # Back is a 48 px circle: hit-tested by distance, since an unfilled canvas
        # oval only reacts on its outline (the chevron's 2 px strokes were the target).
        self._coll_back = (0, 0, 0)
        self._coll_back_hov = False

        def on_back(e):
            cx, cy, r = self._coll_back
            return (e.x - cx) ** 2 + (e.y - cy) ** 2 <= r * r

        def hover(on):
            if on == self._coll_back_hov:
                return
            self._coll_back_hov = on
            hc.itemconfigure("backbg", fill=theme.mix(self._coll_top, "#000000", 0.35) if on else "")
            hc.config(cursor="hand2" if on else "")
        hc.bind("<Motion>", lambda e: hover(on_back(e)), add="+")
        hc.bind("<Leave>", lambda e: hover(False), add="+")
        hc.bind("<ButtonRelease-1>", lambda e: on_back(e) and self.go_back(), add="+")
        widgets.Tooltip(hc, "Back", tag="back")
        row = ttk.Frame(f, style="Panel.TFrame", padding=px((18, 6, 18, 8)))
        row.grid(row=1, column=0, sticky="ew")
        self.coll_play = self.icon_btn(row, "play", lambda: self.coll and self.play_list(self.coll["tracks"], 0),
                                       "Play", size=56, glyph=20, filled=True)
        self.coll_play.pack(side="left")
        self.coll_shuf = self.icon_btn(row, "shuffle",
                                       lambda: self.coll and self.play_list(self.coll["tracks"], 0, shuffle=True),
                                       "Shuffle", size=42, glyph=22)
        self.coll_shuf.pack(side="left", padx=px((10, 0)))
        self.coll_dl = self.icon_btn(row, "download", self._coll_download, lambda: self._coll_dl_tip(),
                                     size=42, glyph=22)
        self.coll_save = self.icon_btn(row, "library_add", self._coll_save, "Save to your Library",
                                       size=42, glyph=20)
        self.coll_more = self.icon_btn(row, "more", self._coll_menu, "More", size=42, glyph=20)
        self.coll_list = TrackList(self, f, cols=("artist", "flags", "dur"))
        self.coll_list.frame.grid(row=2, column=0, sticky="nsew", padx=px((10, 6)), pady=px((0, 8)))
        self.coll_list.on_activate = lambda i: self.coll and self.play_list(self.coll["tracks"], i)
        self.coll_list.on_menu = self._coll_row_menu
        self.coll_empty = ttk.Label(f, text="", style="Dim.TLabel")

    def open_collection(self, coll, push=True):
        """Show a list of songs with a cover-colour header (from Home, Library or Search)."""
        if push and self.page and self.page != "collection":
            self.back_stack = [self.page]
        elif push and self.page == "collection" and self.coll:
            self.back_stack.append(self.coll)
        self.coll = coll
        self._coll_color = {"liked": theme.for_backdrop((255, 106, 26)),
                            "saved": theme.for_backdrop((42, 120, 90))}.get(coll.get("tile"))
        self._page("collection")
        self._coll_render()
        tracks = coll["tracks"]
        url = coll.get("thumb") or (cover_of(tracks[0]) if tracks else "")
        if url and not coll.get("tile"):
            key = coll["key"]
            self.covers.backdrop(url, lambda c: self.coll and self.coll["key"] == key
                                 and self._set_coll_color(c))
        self.coll_list.tree.focus_set()

    def _set_coll_color(self, c):
        self._coll_color = c
        self._coll_header()

    def go_back(self):
        if self.npf_open:
            return self.close_np_full()
        if self.page == "collection":
            if self.back_stack and isinstance(self.back_stack[-1], dict):
                return self.open_collection(self.back_stack.pop(), push=False)
            prev = self.back_stack[-1] if self.back_stack else self.tab
            self.back_stack = []
            if prev == "library":
                return self.show_library(keep=True)
            self._tab_on(prev if prev in self.tabs else "home")
            self._page(prev if prev in self.pages else "home")
            if self.page == "home":
                self._home_fit()
        elif self.page == "library" and self.lib_filter:
            self.show_library("")

    def _coll_header(self):
        """The cover's colour fading down into the panel, cover and title on top."""
        hc, c = self.coll_head, self.coll
        if c is None:
            return
        p = self.pal
        W = max(hc.winfo_width(), 200)
        H = px(150) if self.root.winfo_height() < px(760) else px(196)
        hc.config(height=H, bg=p["PANEL"])
        top = self._coll_top = self._coll_color or theme.mix(p["CARD_HI"], p["PANEL"], 0.3)
        key = (W, H, top, p["PANEL"])
        if getattr(self, "_coll_grad_key", None) != key:
            self._coll_grad_key = key
            a = tuple(int(top[i:i + 2], 16) for i in (1, 3, 5))
            b = tuple(int(p["PANEL"][i:i + 2], 16) for i in (1, 3, 5))
            col = Image.new("RGB", (1, H))
            for y in range(H):
                k = (y / max(H - 1, 1)) ** 0.9
                col.putpixel((0, y), tuple(int(x + (z - x) * k) for x, z in zip(a, b)))
            self._coll_grad = ImageTk.PhotoImage(col.resize((W, H)))
        hc.delete("all")
        hc.create_image(0, 0, image=self._coll_grad, anchor="nw")
        size = H - px(60)
        x0, y0 = px(18), px(52)
        tracks = c["tracks"]
        art = None
        if c.get("tile"):
            art = self.covers.tile(c["tile"], size)
        elif c.get("thumb") and c.get("circle"):
            art = self.covers.get(cover_of({"id": "", "thumb": c["thumb"]}), size,
                                  lambda ph: self._coll_header(), shape="circle")
        elif c.get("thumb"):
            art = self.covers.get(c["thumb"], size, lambda ph: self._coll_header())
        elif tracks:
            art = self.covers.mosaic([cover_of(t) for t in tracks[:8]], size,
                                     lambda ph: self._coll_header(), key=c["key"])
        hc.create_image(x0, y0, image=art or self.covers.tile("blank", size), anchor="nw")
        tx = x0 + size + px(18)
        tw = W - tx - px(18)
        hc.create_text(tx, y0 + size - px(4), anchor="sw", fill=LYRIC, font=fonts.ui(10),
                       text=ellipsize(c.get("sub", ""), fonts.ui(10), tw))
        tsize = 26 if W > px(700) else 20
        hc.create_text(tx, y0 + size - px(26), anchor="sw", fill="#ffffff", font=fonts.display(tsize),
                       text=ellipsize(c["title"], fonts.display(tsize), tw))
        hc.create_text(tx, y0 + size - px(26) - px(tsize * 1.9), anchor="sw", fill=LYRIC,
                       font=fonts.mono(8), text=c.get("eyebrow", ""))
        r, cx, cy = px(24), px(30), px(26)
        self._coll_back = (cx, cy, r)
        hov = theme.mix(top, "#000000", 0.35) if self._coll_back_hov else ""
        hc.create_oval(cx - px(18), cy - px(18), cx + px(18), cy + px(18), outline="", fill=hov,
                       tags=("back", "backbg"))
        import icons
        icons.draw(hc, "back", cx, cy, px(20), "#ffffff", tag="back")

    def _coll_render(self, keep=False):
        c = self.coll
        if c is None:
            return
        if c["kind"] == "lib":
            got = library.collection(c["key"], self.playlists, self.taste.liked(), self.saved)
            if c["key"] == "saved":
                got = ("Downloaded", "Downloaded", [e["track"] for e in self.saved.values()][::-1])
            if c["key"] == "queue":
                got = ("Up next", "Queue", list(self.queue))
            if got is None:
                return self.go_back()
            title, kind, tracks = got
            c.update(title=title, tracks=tracks, sub=f"{kind} \u00b7 {library.songs(len(tracks))}")
            if c["key"].startswith("pl:"):
                name = c["key"][3:]
                label, have, total = library.download_state(tracks, self.saved, name in self._offline_names(),
                                                            name in self.pl_jobs)
                if name in self._offline_names() and have < total:
                    c["sub"] += f" \u00b7 {have} downloaded"
        tracks = c["tracks"]
        self.coll_list.set(self._track_items(tracks, offline_dim=True), keep=keep)
        for b in (self.coll_dl, self.coll_save, self.coll_more):
            b.pack_forget()
        is_pl = c["key"].startswith("pl:")
        if is_pl:
            self.coll_dl.pack(side="left", padx=px((4, 0)))
            self._coll_dl_state()
        if c["kind"] == "online":
            self.coll_save.pack(side="left", padx=px((4, 0)))
        self.coll_more.pack(side="left", padx=px((4, 0)))
        on = bool(library.offline_playable(tracks, self.saved, self.online))
        self.coll_play.set_enabled(on)
        self.coll_shuf.set_enabled(on and len(tracks) > 1)
        if not tracks:
            msg = {"liked": "No liked songs yet. Press \u2661 on a playing song",
                   "queue": "Nothing in Up next"}.get(c["key"], "No songs here yet. Add some from a song's menu")
            self.coll_empty.config(text=msg)
            self.coll_empty.place(in_=self.coll_list.frame, relx=0.5, rely=0.3, anchor="center")
        else:
            self.coll_empty.place_forget()
        self._coll_header()

    def _coll_dl_state(self):
        c = self.coll
        if not c or not c["key"].startswith("pl:"):
            return
        name = c["key"][3:]
        label, have, total = library.download_state(c["tracks"], self.saved, name in self._offline_names(),
                                                    name in self.pl_jobs)
        if name in self.pl_jobs:
            self.coll_dl.set_progress(have / total if total else 0)
        elif label == "Downloaded":
            self.coll_dl.set_progress("done")
        else:
            self.coll_dl.set_progress(None)
            self.coll_dl.set_on(name in self._offline_names(), animate=False)

    def _coll_dl_tip(self):
        c = self.coll
        if not c or not c["key"].startswith("pl:"):
            return ""
        name = c["key"][3:]
        label, have, total = library.download_state(c["tracks"], self.saved, name in self._offline_names(),
                                                    name in self.pl_jobs)
        return {"Downloaded": "Downloaded \u00b7 click to remove the download",
                "Download": "Download playlist"}.get(label, label)

    def _coll_download(self):
        c = self.coll
        if c and c["key"].startswith("pl:"):
            self._toggle_playlist_download(c["key"][3:])

    def _coll_save(self):
        c = self.coll
        if c and c.get("info"):
            self._keep_online(c["info"])

    def _coll_menu(self):
        c = self.coll
        if not c:
            return
        tracks = c["tracks"]
        acts = [("Play", lambda: self.play_list(tracks, 0)),
                ("Shuffle", lambda: self.play_list(tracks, 0, shuffle=True)),
                ("Add to queue", lambda: self.enqueue(tracks))]
        if c["kind"] != "lib" or not c["key"].startswith("pl:"):
            acts.append(("Save as playlist\u2026", lambda: self.add_to_playlist(tracks)))
        if c["kind"] == "online":
            acts.append(("Save and download", lambda: self._keep_online(c["info"], download=True)))
        if c["key"].startswith("pl:"):
            name = c["key"][3:]
            acts.append(None)
            acts.append(("Rename\u2026", lambda: self.rename_playlist(name)))
            acts.append(("Export\u2026", lambda: self.export_playlists(name)))
            if name in self._offline_names():
                acts.append(("Remove download", lambda: self.remove_playlist_download(name)))
            else:
                acts.append(("Download", lambda: self.download_playlist(name)))
            acts.append(("Delete playlist", lambda: self.delete_playlist(name)))
        if c["key"] == "queue":
            acts += [None, ("Clear Up next", self.clear_queue)]
        self._popup(self._fill(self._menu(), acts), self.coll_more)

    def _coll_row_menu(self, i, e):
        c = self.coll
        t = c["tracks"][i]
        extra = []
        if c["key"].startswith("pl:"):
            name = c["key"][3:]
            extra = [None, ("Remove from this playlist", lambda: self.remove_from_playlist(name, t))]
        self._song_menu(t, e, extra)

    # ---------- Library ----------
    def _build_library(self):
        f = self.pages["library"] = ttk.Frame(self.page_host, style="Panel.TFrame", padding=px((18, 16, 18, 8)))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)
        self.lib_filter = ""
        self.lib_rows = []
        head = ttk.Frame(f, style="Panel.TFrame")
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(0, weight=1)
        self.lib_title = ttk.Label(head, text="Your Library", style="Big.TLabel")
        self.lib_title.grid(row=0, column=0, sticky="w")
        tools = ttk.Frame(head, style="Panel.TFrame")
        tools.grid(row=0, column=1, sticky="e")
        self.lib_sort_btn = ttk.Button(tools, text="", style="Link.TButton", command=self._sort_menu)
        widgets.Tooltip(self.lib_sort_btn, "Sort")
        self.lib_sort_btn.pack(side="left", padx=px((0, 4)))
        self.lib_view_btn = self.icon_btn(tools, "grid", self.toggle_lib_view,
                                          lambda: "List view" if self._lib_grid() else "Grid view")
        self.lib_view_btn.pack(side="left")
        self.lib_more_btn = self.icon_btn(tools, "more", self._lib_menu, "More")
        self.lib_more_btn.pack(side="left", padx=px((2, 0)))
        chips = ttk.Frame(f, style="Panel.TFrame")
        chips.grid(row=1, column=0, sticky="w", pady=px((10, 10)))
        self.lib_clear = self.icon_btn(chips, "close", lambda: self.show_library(""), "Show everything",
                                       size=30, glyph=12)
        self.lib_chip_btns = {}
        for key, txt in library.FILTERS:
            b = ttk.Button(chips, text=txt, style="Tab.TButton",
                           command=lambda k=key: self.show_library("" if self.lib_filter == k else k))
            b.pack(side="left", padx=px((0, 6)))
            self.lib_chip_btns[key] = b
        self.lib_list = TrackList(self, f, cols=("sub", "dur"), cover=44)
        self.lib_list.frame.grid(row=2, column=0, sticky="nsew")
        self.lib_list.on_activate = self._lib_activate
        self.lib_list.on_menu = self._lib_menu_row
        self.lib_grid = ScrollFrame(f, bg=self.pal["PANEL"])
        self.tint(self.lib_grid, "PANEL")
        self.lib_grid.grid(row=2, column=0, sticky="nsew")
        self.lib_grid.grid_remove()
        self.lib_grid.canvas.bind("<Configure>", lambda e: self._grid_fit(), add="+")
        self._grid_n = None
        self.lib_tiles = []
        self.lib_note = ttk.Label(f, text="", style="Dim.TLabel", wraplength=px(420), justify="center")

    def _lib_grid(self):
        return self.settings.get("lib_view") == "grid"

    def toggle_lib_view(self):
        self.settings["lib_view"] = "list" if self._lib_grid() else "grid"
        storage.save_settings(self.settings)
        self._lib_render()

    def show_library(self, filt=None, keep=False):
        if filt is not None:
            self.lib_filter = filt
        self._tab_on("library")
        self.back_stack = []
        self._page("library")
        self._lib_render(keep_selection=keep)
        if self.lib_rows and not self._lib_grid():
            self.lib_list.tree.focus_set()

    def lib_open_key(self, key):
        """Open a Library collection (pl:<name>, ar:<name>, liked, saved, queue) as a page."""
        if key == "queue":
            return self.open_side("queue")
        eyebrow = {"liked": "PLAYLIST", "saved": "DOWNLOADED"}.get(key, "ARTIST" if key.startswith("ar:") else "PLAYLIST")
        coll = {"kind": "lib", "key": key, "eyebrow": eyebrow, "title": "", "sub": "", "tracks": [],
                "tile": {"liked": "liked", "saved": "saved"}.get(key)}
        if self.page != "library":
            self._tab_on("library")
            self.back_stack = ["library"]
            self.page = "library"
        self.open_collection(coll)
        if key.startswith("ar:") and coll["tracks"]:
            coll["thumb"] = cover_of(coll["tracks"][0])
            coll["circle"] = True
            self._coll_header()

    def _sort_az(self):
        return self.settings.get("lib_sort") == "az"

    def _sort_menu(self):
        m = self._menu()
        var = self._sort_var = tk.StringVar(value="az" if self._sort_az() else "recent")
        m.add_command(label="Sort by", state="disabled")

        def pick(v):
            self.settings["lib_sort"] = v
            storage.save_settings(self.settings)
            self._lib_render()
        m.add_radiobutton(label="Recent", variable=var, value="recent", command=lambda: pick("recent"))
        m.add_radiobutton(label="A\u2013Z", variable=var, value="az", command=lambda: pick("az"))
        self._popup(m, self.lib_sort_btn)

    def _lib_menu(self):
        acts = [("New playlist from Up next\u2026", self.save_playlist),
                ("Import from Spotify\u2026", self.import_spotify), None,
                ("Import playlists from a file\u2026", self.import_playlists),
                ("Export all playlists\u2026", self.export_playlists if self.playlists else None), None,
                ("Grid view" if not self._lib_grid() else "List view", self.toggle_lib_view)]
        self._popup(self._fill(self._menu(), acts), self.lib_more_btn)

    def _lib_row_item(self, r):
        if r["kind"] == "head":
            return {"text": r["title"], "tags": ("head",)}
        img = None
        if r["kind"] in ("liked", "saved", "queue"):
            img = ("tile", r["kind"])
        elif r["kind"] == "pl":
            img = ("mosaic", [cover_of(t) for t in r["tracks"][:8]], "pl:" + r["title"])
        elif r["kind"] == "ar":
            img = ("url", cover_of(r["tracks"][0]) if r["tracks"] else "", "circle")
        elif r["kind"] == "song":
            img = ("url", cover_of(r["track"]))
        sub = r["sub"]
        dur = r.get("dur", "")
        if r.get("glyph") == library.DONE_GLYPH:
            dur = "\u2713"
        if r["kind"] == "song" and self.taste.is_liked(r["track"]["id"]):
            dur = "\u2665  " + dur
        return {"text": r["title"], "sub": sub, "dur": dur, "img": img}

    def _lib_render(self, keep_selection=False):
        """Re-render whatever shows Library data: the Library page, or an open collection."""
        if self.page == "collection" and self.coll and self.coll["kind"] in ("lib", "mix", "online", "artist"):
            self._coll_render(keep=True)
            return
        if self.page == "search" and self.view == "tracks" and self.results:
            return self.res_list.set(self._track_items(self.results), keep=True)
        if self.page != "library":
            return
        liked = self.taste.liked()
        az = self._sort_az()
        self.lib_sort_btn.config(text="A\u2013Z" if az else "Recent")
        for k, b in self.lib_chip_btns.items():
            b.config(style="TabOn.TButton" if k == self.lib_filter else "Tab.TButton")
        if self.lib_filter:
            if not self.lib_clear.winfo_ismapped():
                self.lib_clear.pack(side="left", padx=px((0, 6)), before=self.lib_chip_btns[library.FILTERS[0][0]])
        else:
            self.lib_clear.pack_forget()
        self.lib_rows = library.rows(self.lib_filter, self.playlists, liked, self.saved,
                                     self._offline_names(), self.pl_jobs, az, queue=self.queue)
        self.view = "library"
        self.lib_view_btn.set_icon("list" if self._lib_grid() else "grid")
        if self._lib_grid():
            self.lib_list.frame.grid_remove()
            self.lib_grid.grid()
            self._grid_n = None
            self._grid_fit()
        else:
            self.lib_grid.grid_remove()
            self.lib_list.frame.grid()
            self.lib_list.set([self._lib_row_item(r) for r in self.lib_rows], keep=keep_selection)
            if not keep_selection:
                first = next((str(i) for i, r in enumerate(self.lib_rows) if r["kind"] != "head"), None)
                if first:
                    self.lib_list.tree.selection_set(first)
        empty = {library.ARTISTS: "No artists yet. Like, download or save songs and their artists gather here",
                 library.DOWNLOADED: ("You're offline and nothing is downloaded yet" if not self.online else
                                      "Nothing downloaded yet. Download a song, or a whole playlist from its page")}
        real = [r for r in self.lib_rows if r["kind"] != "head"]
        if not real and self.lib_filter in empty:
            self.lib_note.config(text=empty[self.lib_filter])
            self.lib_note.place(in_=self.lib_list.frame, relx=0.5, rely=0.3, anchor="center")
        elif self.lib_filter in ("", library.PLAYLISTS) and not self.playlists:
            self.lib_note.config(text="No playlists yet. Save Up next, import from Spotify,\n"
                                      "or use Add to playlist on any song")
            self.lib_note.place(in_=self.lib_list.frame if not self._lib_grid() else self.lib_grid,
                                relx=0.5, rely=0.75, anchor="center")
        else:
            self.lib_note.place_forget()

    def _grid_fit(self):
        if self.page != "library" or not self._lib_grid():
            return
        w = self.lib_grid.canvas.winfo_width()
        if w < 50:
            return
        n, cover, gap = self._tile_layout(w - px(4))
        rows = [r for r in self.lib_rows if r["kind"] != "head"]
        key = (n, cover, len(rows), tuple(r["key"] for r in rows), tuple(r["sub"] for r in rows))
        if key == self._grid_n:
            return
        self._grid_n = key
        for t in self.lib_tiles:
            t.destroy()
        self.lib_tiles = []
        bg = self.pal["PANEL"]
        for i, r in enumerate(rows):
            tile = CoverTile(self.lib_grid.inner, cover, r["title"], r["sub"], bg,
                             round_cover=r["kind"] == "ar",
                             on_open=lambda r=r: self._lib_open_row(r),
                             on_play=(lambda r=r: self._play_row(r)) if r["kind"] != "queue" else None,
                             on_menu=lambda e, r=r: self._lib_menu_for(r, e))
            tile.grid(row=i // n, column=i % n, padx=(0 if i % n == 0 else gap, 0), pady=(0, px(6)), sticky="nw")
            self.tint(tile, "PANEL")
            it = self._lib_row_item(r)["img"]
            ph = None
            if it[0] == "tile":
                ph = self.covers.tile(it[1], cover)
            elif it[0] == "mosaic":
                ph = self.covers.mosaic(it[1], cover, tile.set_image, key=it[2])
            elif it[1]:
                ph = self.covers.get(it[1], cover, tile.set_image, shape=it[2] if len(it) > 2 else "round")
            tile.set_image(ph or self.covers.tile("blank", cover))
            self.lib_tiles.append(tile)

    def _lib_activate(self, i):
        r = self.lib_rows[i] if i < len(self.lib_rows) else None
        if r:
            self._lib_open_row(r)

    def _lib_open_row(self, r):
        if r["kind"] == "head":
            return
        if r["kind"] == "song":
            return self._play_row(r)
        if r["kind"] == "saved" and self._offline_names():
            return self.show_library(library.DOWNLOADED)
        self.lib_open_key(r["key"])

    def _play_row(self, row, shuffle=False):
        if not row or row["kind"] == "head":
            return
        if row["kind"] == "song":
            return self.play_list(row["tracks"], row["tracks"].index(row["track"])
                                  if row["track"] in row["tracks"] else 0)
        self.play_list(row["tracks"], 0, shuffle=shuffle)

    def _row_actions(self, row):
        """The right-click menu of a Library row: [(label, fn)], None = separator."""
        if not row or row["kind"] == "head":
            return []
        if row["kind"] == "queue":
            return [("Show Up next", lambda: self.open_side("queue")),
                    ("Save as playlist\u2026", self.save_playlist), ("Clear Up next", self.clear_queue)]
        if row["kind"] == "song":
            t = row["track"]
            return self._song_acts(t)
        acts = [("Open", lambda: self._lib_open_row(row)),
                ("Play", lambda: self._play_row(row)),
                ("Shuffle", lambda: self._play_row(row, shuffle=True)),
                ("Add to queue", lambda: self.enqueue(row["tracks"]))]
        if row["kind"] == "pl":
            name = row["title"]
            label, _, _ = library.download_state(row["tracks"], self.saved,
                                                 name in self._offline_names(), name in self.pl_jobs)
            acts.append(None)
            acts.append(("Rename\u2026", lambda: self.rename_playlist(name)))
            acts.append(("Export\u2026", lambda: self.export_playlists(name)))
            if name in self._offline_names():
                acts.append(("Remove download", lambda: self.remove_playlist_download(name)))
                if label != "Downloaded" and name not in self.pl_jobs:
                    acts.append(("Download the rest", lambda: self.download_playlist(name)))
            else:
                acts.append(("Download", lambda: self.download_playlist(name)))
            acts.append(("Delete playlist", lambda: self.delete_playlist(name)))
        return acts

    def _lib_menu_row(self, i, e):
        self._lib_menu_for(self.lib_rows[i], e)

    def _lib_menu_for(self, row, e):
        acts = self._row_actions(row)
        if acts:
            self._popup(self._fill(self._menu(), acts), event=e)

    # ---------- side panel: Up next / Lyrics ----------
    def _build_side(self):
        side = self.side = ttk.Frame(self.root, style="Glass.TFrame", padding=px(10), width=px(340))
        side.columnconfigure(0, weight=1)
        side.rowconfigure(1, weight=1)
        head = ttk.Frame(side, style="Panel.TFrame")
        head.grid(row=0, column=0, sticky="ew", pady=px((0, 8)))
        self.view_btns = {}
        for key, txt in (("queue", "Up next"), ("lyrics", "Lyrics")):
            b = ttk.Button(head, text=txt, style="Tab.TButton", command=lambda k=key: self.show_np_view(k))
            b.pack(side="left", padx=px((0, 6)))
            self.view_btns[key] = b
        self.view_btns["queue"].config(style="TabOn.TButton")
        self.side_close = self.icon_btn(head, "close", self.close_side, "Close", size=30, glyph=15)
        self.side_close.pack(side="right")
        self.q_more = self.icon_btn(head, "more", self._queue_menu, "Up next options", size=30, glyph=16)
        self.q_more.pack(side="right")
        self.np_body = ttk.Frame(side, style="Panel.TFrame")
        self.np_body.grid(row=1, column=0, sticky="nsew")
        self.q_list = TrackList(self, self.np_body, cols=("dur",), cover=36)
        self.q_list.tree.column("#0", width=px(200), minwidth=px(100))
        self.q_list.tree.column("dur", width=px(46), minwidth=px(40))
        self.q_list.tree.configure(style="Small.Ember.Treeview")
        self.q_frame = self.q_list.frame
        self.q_tree = self.q_list.tree
        self.q_list.on_activate = lambda i: self.play_index(i)
        self.q_list.on_menu = self._queue_row_menu
        self.q_tree.bind("<Delete>", lambda e: self.remove())
        # drag a song to move it in the queue
        self.q_tree.bind("<ButtonPress-1>", self._q_press, add="+")
        self.q_tree.bind("<B1-Motion>", self._q_drag, add="+")
        self.q_tree.bind("<ButtonRelease-1>", lambda e: setattr(self, "_q_from", None), add="+")
        self._q_from = None
        p = self.pal
        self.lyr_frame = tk.Frame(self.np_body, bg=p["PANEL"], bd=0)
        self.tint(self.lyr_frame, "PANEL")
        self.lyr_text = tk.Text(self.lyr_frame, bg=p["PANEL"], fg=LYRIC, bd=0, highlightthickness=0,
                                wrap="word", cursor="hand2", font=fonts.ui(11),
                                padx=px(6), pady=px(6), spacing1=px(3), spacing3=px(3),
                                selectbackground=p["PANEL"], inactiveselectbackground=p["PANEL"])
        self.lyr_text.tag_configure("cur", foreground=ACCENT, font=fonts.semi(12))
        self.lyr_text.tag_configure("past", foreground=LYRIC_PAST)
        self.lyr_text.tag_configure("note", foreground=DIM, font=fonts.ui(9))
        self._lyr_keep_line(self.lyr_text)
        self.lyr_text.tag_configure("base")
        self.lyr_text.tag_configure("src", foreground=DIM, font=fonts.ui(9))
        self.lyr_text.pack(fill="both", expand=True)
        self.lyr_text.bind("<Button-1>", self._lyric_click)
        self.lyr_text.config(state="disabled")
        self.q_frame.place(x=0, rely=0, relwidth=1, relheight=1)

    def open_side(self, view=None):
        if self.root.winfo_width() < px(900):
            # No room for the side panel: show the view inside the full player.
            if view and self.current:
                if self.npf_mode != view:
                    self.npf_set_mode(view)
            return self.open_np_full()
        if not self.side_open:
            self.side_open = True
            self.page_host.grid_configure(padx=px((14, 6)))
            self.side.grid(row=1, column=1, sticky="nsew", padx=px((6, 14)), pady=px((10, 6)))
            self.side.grid_propagate(False)
            self.root.columnconfigure(1, minsize=px(340))
        if view:
            self.show_np_view(view)
        self._side_buttons()
        self.root.after(80, self._fit)

    def close_side(self):
        if not self.side_open:
            return
        self.side_open = False
        self.side.grid_remove()
        self.root.columnconfigure(1, minsize=0)
        self.page_host.grid_configure(padx=px((14, 14)))
        self._side_buttons()
        self.root.after(80, self._fit)

    def toggle_side(self, view):
        if self.npf_open:
            # The full player is up: Lyrics / Up next show inside it (the side panel
            # would be hidden under it).
            return self.npf_set_mode(view)
        if self.side_open and self.np_view == view:
            self.close_side()
        else:
            self.open_side(view)

    def _side_buttons(self):
        """The bar's Lyrics / Up next light up for whichever is showing: in the side
        panel, or inside the full player while it is up."""
        mode = getattr(self, "npf_mode", None) if self.npf_open else None
        for key, b in (("queue", self.queue_btn), ("lyrics", self.lyrics_btn)):
            b.set_on(mode == key if self.npf_open else (self.side_open and self.np_view == key))
        if getattr(self, "npf", None) is not None:
            self.npf_lyr_btn.set_on(mode == "lyrics")
            self.npf_q_btn.set_on(mode == "queue")

    def _queue_menu(self):
        acts = [("Save as playlist\u2026", self.save_playlist), ("Shuffle Up next", self._shuffle_rest),
                None, ("Clear Up next", self.clear_queue)]
        self._popup(self._fill(self._menu(), acts), self.q_more)

    def _shuffle_rest(self):
        if self.index + 2 < len(self.queue):
            rest = self.queue[self.index + 1:]
            random.shuffle(rest)
            self.queue[self.index + 1:] = rest
            self._refresh_queue()

    def _queue_row_menu(self, i, e):
        t = self.queue[i]
        acts = [("Play", lambda: self.play_index(i)),
                ("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1)),
                ("Remove from Up next", self.remove), None,
                ("Remove from Liked Songs" if self.taste.is_liked(t["id"]) else "Add to Liked Songs",
                 lambda: self.toggle_like(t)),
                ("Add to playlist", self._playlist_menu([t]))]
        self._popup(self._fill(self._menu(), acts), event=e)

    # ---------- player bar ----------
    def _build_bar(self):
        r = self.root
        bar = self.bar = ttk.Frame(r, style="Glass.TFrame", padding=px((10, 8)))
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=px(14), pady=px((6, 14)))
        bar.columnconfigure(0, weight=3, uniform="bar")
        bar.columnconfigure(1, weight=4, uniform="bar")
        bar.columnconfigure(2, weight=3, uniform="bar")
        # left: the miniplayer (click or drag up to open the full player)
        mini = self.mini = ttk.Frame(bar, style="Panel.TFrame")
        mini.grid(row=0, column=0, sticky="ew")
        mini.columnconfigure(3, weight=1)
        self.blank_art = self.covers.tile("blank", ART)
        self.art_label = tk.Label(mini, image=self.blank_art, bd=0, cursor="hand2")
        self.tint(self.art_label, "PANEL")
        self.art_label.grid(row=0, column=0, rowspan=2, padx=px((0, 10)))
        trow = ttk.Frame(mini, style="Panel.TFrame")
        trow.grid(row=0, column=1, sticky="sw")
        self.np_title = ttk.Label(trow, text="Nothing playing", style="Mini.TLabel", cursor="hand2")
        self.np_title.pack(side="left")
        self.eq = Equalizer(trow, ACCENT, PANEL)
        self.eq.pack(side="left", padx=px((6, 0)))
        self.np_artist = ttk.Label(mini, text="Pick a song to start", style="MiniDim.TLabel", cursor="hand2")
        self.np_artist.grid(row=1, column=1, sticky="nw")
        self.heart = self.icon_btn(mini, "heart", self.toggle_like,
                                   lambda: "Remove from Liked Songs" if self._liked_now() else "Add to Liked Songs",
                                   size=34, glyph=17)
        self.heart.grid(row=0, column=2, rowspan=2, padx=px((6, 0)))
        # middle: controls over the seek bar
        mid = ttk.Frame(bar, style="Panel.TFrame")
        mid.grid(row=0, column=1, sticky="ew", padx=px(8))
        mid.columnconfigure(1, weight=1)
        ctl = ttk.Frame(mid, style="Panel.TFrame")
        ctl.grid(row=0, column=0, columnspan=3)
        self.shuffle_btn = self.icon_btn(ctl, "shuffle", self.toggle_shuffle,
                                         lambda: "Shuffle is on" if self.shuffle else "Shuffle",
                                         size=32, glyph=16, on=self.shuffle)
        self.shuffle_btn.pack(side="left", padx=px((0, 6)))
        self.icon_btn(ctl, "prev", self.prev, "Previous", size=34, glyph=15).pack(side="left")
        self.play_btn = self.icon_btn(ctl, "play", self.toggle, lambda: "Pause" if self._playing() else "Play",
                                      size=56, glyph=16, filled=True, dot=40)
        self.play_btn.pack(side="left", padx=px(8))
        self.icon_btn(ctl, "next", self.next, "Next", size=34, glyph=15).pack(side="left")
        self.repeat_btn = self.icon_btn(ctl, "repeat_one" if self.repeat == "one" else "repeat",
                                        self.cycle_repeat,
                                        lambda: {"off": "Repeat", "all": "Repeating Up next",
                                                 "one": "Repeating this song"}[self.repeat],
                                        size=32, glyph=16, on=self.repeat != "off")
        self.repeat_btn.pack(side="left", padx=px((6, 0)))
        self.pos_lbl = ttk.Label(mid, text="0:00", style="Time.TLabel", width=5, anchor="e")
        self.pos_lbl.grid(row=1, column=0, padx=px((0, 6)))
        self.seek_var = tk.DoubleVar()
        self.seek = NeonSlider(mid, self.seek_var, ACCENT, TRACK, PANEL,
                               on_press=lambda: setattr(self, "seeking", True),
                               on_release=self._seek_release, height=14)
        self.seek.grid(row=1, column=1, sticky="ew")
        self.dur_lbl = ttk.Label(mid, text="0:00", style="Time.TLabel", width=5)
        self.dur_lbl.grid(row=1, column=2, padx=px((6, 0)))
        # right: lyrics, up next, volume, open the player
        right = ttk.Frame(bar, style="Panel.TFrame")
        right.grid(row=0, column=2, sticky="e")
        self.lyrics_btn = self.icon_btn(right, "lyrics", lambda: self.toggle_side("lyrics"), "Lyrics",
                                        size=32, glyph=16)
        self.lyrics_btn.grid(row=0, column=0)
        self.queue_btn = self.icon_btn(right, "queue", lambda: self.toggle_side("queue"), "Up next",
                                       size=32, glyph=16)
        self.queue_btn.grid(row=0, column=1, padx=px((2, 0)))
        self.vol_btn = self.icon_btn(right, "volume", self._toggle_mute,
                                     lambda: "Unmute" if self.vol_var.get() < 1 else "Mute", size=32, glyph=16)
        self.vol_btn.grid(row=0, column=2, padx=px((6, 0)))
        self.vol_var = tk.DoubleVar(value=self.settings["volume"])
        self.vol = NeonSlider(right, self.vol_var, ACCENT, TRACK, PANEL, length=96,
                              command=self._set_volume)
        self.vol.grid(row=0, column=3, padx=px((2, 4)))
        self.expand_btn = self.icon_btn(right, "up", self.toggle_np_full,
                                        lambda: "Close the player" if self.npf_open else "Open the player",
                                        size=32, glyph=16)
        self.expand_btn.grid(row=0, column=4, padx=px((2, 0)))
        # thin neon line along the top of the player bar
        self.neon = tk.Frame(bar, height=1, bg=ACCENT)
        self.neon.place(x=0, y=0, relwidth=1)
        for w in (self.art_label, self.np_title, self.np_artist, mini, trow, bar):
            w.bind("<ButtonPress-1>", self._mini_press, add="+")
            w.bind("<B1-Motion>", self._mini_drag, add="+")
            w.bind("<ButtonRelease-1>", self._mini_release, add="+")
        for w in (self.art_label, self.np_title, self.np_artist):
            w.bind("<ButtonRelease-3>" if not MAC else "<ButtonRelease-2>",
                   lambda e: self.current and self._song_menu(self.current, e))
        self._mini_w = px(200)

    def _playing(self):
        return bool(self.current) and not self.player.paused

    def _liked_now(self):
        return bool(self.current) and self.taste.is_liked(self.current["id"])

    def _set_volume(self, v):
        self.player.set_volume(v)
        self.vol_btn.set_icon("mute" if float(v) < 1 else "volume")

    def _toggle_mute(self):
        v = self.vol_var.get()
        if v >= 1:
            self._unmute_to = v
            self.vol_var.set(0)
            self._set_volume(0)
        else:
            back = getattr(self, "_unmute_to", 70) or 70
            self.vol_var.set(back)
            self._set_volume(back)

    def _mode_buttons(self):
        for sb, rb in ((self.shuffle_btn, self.repeat_btn), (getattr(self, "npf_shuffle", None),
                                                             getattr(self, "npf_repeat", None))):
            if sb is None:
                continue
            sb.set_on(self.shuffle)
            rb.set_icon("repeat_one" if self.repeat == "one" else "repeat")
            rb.set_on(self.repeat != "off")

    # ---------- downloads ----------
    def download(self, t):
        tid = t["id"]
        if tid in self.saved:
            if self.saved[tid].get("auto"):  # smart offline got it: now it's yours to keep
                self.saved[tid]["auto"] = False
                storage.save_saved(self.saved)
                return self.status(f"Kept for good: {t['title']}")
            return self.status(f"Already downloaded: {t['title']}")
        if tid in self.downloading:
            return self.status(f"Already downloading: {t['title']}")
        if not self.online:
            return self.status("You're offline. Download it when you're back online")
        self.downloading.add(tid)
        self.status(f"Downloading {t['title']}\u2026")
        self._lib_render(keep_selection=True)
        last = [0]

        def progress(p):  # called on the worker thread
            pct = int(p * 100)
            if pct >= last[0] + 25:
                last[0] = pct
                self.events.put((self.status, (f"Downloading {t['title']}  {pct}%",)))

        def done(path):
            self.downloading.discard(tid)
            self.saved[tid] = {"track": dict(t), "file": path, "added": time.time()}
            storage.save_saved(self.saved)
            self.status(f"Downloaded: {t['title']}")
            self._lib_render(keep_selection=True)

        def fail(e):
            self.downloading.discard(tid)
            self._lib_render(keep_selection=True)
            self._error(e)
        self.run_bg(self.ytm.download, (tid, storage.music_dir(), progress),
                    done=done, fail=fail)

    def delete_saved(self, t):
        if not self._confirm("Remove download", f"Remove the download of \u201c{t['title']}\u201d "
                             "from this computer?", ok="Remove"):
            return
        hit = self.saved.pop(t["id"], None)
        if hit:
            try:
                os.remove(hit["file"])
            except OSError:
                pass
            storage.save_saved(self.saved)
        self._lib_render(keep_selection=True)
        self.status(f"Removed the download: {t['title']}")

    # ---------- queue ----------
    def _refresh_queue(self):
        self._drop_gapless()  # the order may have changed: line up the next song again
        items = self._track_items(self.queue)
        for i, it in enumerate(items):
            it["tags"] = ["playing"] if i == self.index else []
            it["dur"] = it["dur"]
        self.q_list.set(items, keep=True)
        if getattr(self, "npf", None) is not None:
            self.npf_q.set([dict(it) for it in items], keep=True)
        if self.page == "library" and not self._lib_grid() and any(r["kind"] == "queue" for r in self.lib_rows[:4]):
            self._lib_render(keep_selection=True)
        elif self.page == "collection" and self.coll and self.coll["key"] == "queue":
            self._coll_render(keep=True)

    def _drop_gapless(self):
        self.player.drop_appended()
        self._queued = None

    def _q_press(self, e):
        self._q_from = self.q_tree.identify_row(e.y) or None

    def _q_drag(self, e):
        """Drag a song up or down the queue."""
        if self._q_from is None:
            return
        to = self.q_tree.identify_row(e.y)
        if not to or to == self._q_from:
            return
        i, j = int(self._q_from), int(to)
        item = self.queue.pop(i)
        self.queue.insert(j, item)
        if self.index == i:
            self.index = j
        elif i < self.index <= j:
            self.index -= 1
        elif j <= self.index < i:
            self.index += 1
        self._refresh_queue()
        self.q_tree.selection_set(to)
        self._q_from = to

    def remove(self):
        sel = self.q_tree.selection()
        if not sel:
            return
        i = int(sel[0])
        del self.queue[i]
        if i < self.index:
            self.index -= 1
        elif i == self.index:
            self.index -= 1  # current keeps playing; next() moves on correctly
        self._refresh_queue()

    def move(self, d):
        sel = self.q_tree.selection()
        if not sel:
            return
        i = int(sel[0])
        j = i + d
        if not 0 <= j < len(self.queue):
            return
        self.queue[i], self.queue[j] = self.queue[j], self.queue[i]
        if self.index in (i, j):
            self.index = j if self.index == i else i
        self._refresh_queue()
        self.q_tree.selection_set(str(j))

    def clear_queue(self):
        self.queue = [self.current] if self.current else []
        self.index = 0 if self.current else -1
        self._refresh_queue()

    # ---------- playback ----------
    def _start_track(self, t):
        """Show a song as the current one and reset everything that follows it."""
        self.current = t
        self.counted = False
        self._fade_started = False
        self._listen = 0.0
        self._started_at = int(time.time())
        self._scrobbled = False
        self._lfm_on = lastfm.enabled()
        self._refresh_queue()
        self._set_np_title()
        self._npf_texts()
        if self.npf_open:
            self._npf_colors()
        self._set_play("\u2016")
        self._show_heart()
        self._load_art(t)
        self.lyr, self._lyr_line, self._lyr_for = None, -1, None
        if self._lyrics_wanted():
            self._fetch_lyrics()
        self._presence()
        if self._lfm_on:
            self.run_bg(lastfm.now_playing, (t,), fail=lambda e: None)

    def _gain_now(self, tid, then=None):
        """Normalisation gain for a song: known right away if YouTube's loudness
        is cached, otherwise looked up in the background and applied when it lands."""
        if not self.settings.get("normalize", True):
            return 0.0
        cache = self.ytm.__dict__.get("_loud") or {}
        if tid in cache:
            return self.ytm.gain_for(cache[tid])

        def got(db):
            if self.current and self.current["id"] == tid and self.settings.get("normalize", True):
                self.player.set_gain(self.ytm.gain_for(db))
        self.run_bg(self.ytm.loudness, (tid,), done=got, fail=lambda e: None)
        return 0.0

    def _load(self, url, headers, fade, gain):
        if fade and self.player.position() > 0 and not self.player.paused:
            self.player.crossfade(url, headers, fade, gain)
        else:
            self.player.play(url, headers, gain)

    # A burst of skips starts only the song you land on: the next press has this long to
    # come. It grows on a slow PC, which spends most of 180 ms just drawing a press.
    SKIP_DEBOUNCE_MS, SKIP_DEBOUNCE_MAX = 180, 700

    def play_index(self, i, retry=False, fade=False):
        """Make queue song i the current one. The UI updates at once; the audio of
        the old song stops at once; only the newest request may start audio (each
        has a generation number, stale stream lookups and starts are dropped), and
        a burst of skips waits a moment so only the last one is looked up."""
        if not 0 <= i < len(self.queue):
            return
        if not self.online and not self._is_saved(self.queue[i]):
            # Offline: this one can't stream, so play the next saved song instead.
            j = netwatch.next_saved(self.queue, i + 1, self._is_saved,
                                    wrap=self.repeat == "all")
            if j is None or j == i:
                self._offline_stop()
                return
            i = j
        self._play_gen += 1
        gen = self._play_gen
        if self._play_job:
            self.root.after_cancel(self._play_job)
            self._play_job = None
        now = time.monotonic()
        burst = now - self._play_at < self._skip_ms / 1000.0 and not retry and not fade
        self._play_at = now
        self.index = i
        t = self.queue[i]
        self._note_skip()
        if not fade:
            # never two songs at once: the old one stops now, not when the new one loads
            self._drop_gapless()
            self.player.stop()
            self._fade_started = False
        self._loading = gen
        self._pending_seek = None
        self._want_paused = False     # picking a song means play it
        self._ended = False
        self._start_track(t)
        self.status(f"Loading {t['title']}\u2026")
        if burst:
            self._play_job = self.root.after(self._skip_ms, lambda: self._begin_play(gen, i, retry, fade))
        else:
            self._begin_play(gen, i, retry, fade)
        self.root.after_idle(self._skip_drawn, now, gen, i, retry, fade)

    def _skip_drawn(self, pressed, gen, i, retry, fade):
        """The window has caught up with a press: the debounce counts from here. On a
        slow PC the redraw alone can take longer than the debounce, so counting from
        the press started every song that was skipped past."""
        if gen != self._play_gen:
            return
        self._play_at = time.monotonic()
        took = int((self._play_at - pressed) * 1500)  # one and a half times as long, in ms
        self._skip_ms = max(self.SKIP_DEBOUNCE_MS, min(self.SKIP_DEBOUNCE_MAX, took))
        if self._play_job:
            self.root.after_cancel(self._play_job)
            self._play_job = self.root.after(self._skip_ms, lambda: self._begin_play(gen, i, retry, fade))

    def _begin_play(self, gen, i, retry, fade):
        self._play_job = None
        if gen != self._play_gen or not 0 <= i < len(self.queue):
            return
        t = self.queue[i]
        tid = t["id"]
        xf = int(self.settings.get("crossfade", 0) or 0) if fade else 0
        gain = self._gain_now(tid)
        local = self.saved.get(tid)
        if local and os.path.isfile(local["file"]):  # downloaded: no internet needed
            self._retried = True
            self._start_audio(gen, local["file"], None, xf, gain)
            self.status(f"Playing {t['title']}  (saved)")
            self.root.after(5000, lambda: self._prefetch_next(tid))
            return

        def done(hit):
            if gen != self._play_gen:
                return              # a newer request took over: never start this one
            url, headers = hit
            self._retried = retry
            self._start_audio(gen, url, headers, xf, gain)
            self.status(f"Playing {t['title']}")
            self.root.after(5000, lambda: self._prefetch_next(tid))

        def fail(e):
            if gen != self._play_gen:
                return              # stale: must not skip or retry the song now playing
            self._loading = None
            if not retry and "403" in str(e):  # expired URL, get a fresh one
                self.ytm._stream_cache.pop(tid, None)
                self.play_index(i, retry=True)
            elif "unavailable" in str(e).lower() or "private" in str(e).lower():
                self.status(f"Unavailable, skipping: {t['title']}")
                self.next()
            else:
                self._set_play("\u25b6")
                self._error(e)
        self.run_bg(self.ytm.stream_url, (tid, retry, lambda: gen == self._play_gen),
                    done=done, fail=fail)

    def _start_audio(self, gen, url, headers, xf, gain):
        """The one place a song's audio starts; the newest request only."""
        if gen != self._play_gen:
            return
        self._loading = None
        self._load(url, headers, xf, gain)
        # what the user did while it loaded still counts
        if self._pending_seek is not None:
            self.player.seek(self._pending_seek)
            self._pending_seek = None
        if self._want_paused:
            self.player.deck.pause = True
        self._set_play("\u25b6" if self.player.paused else "\u2016")
        self._presence()

    def _advanced(self):
        """mpv went straight into the song we lined up (gapless)."""
        i = self._queued
        self._queued = None
        if i is None or not 0 <= i < len(self.queue):
            return self.next()
        self.counted = True  # the last song finished: never a skip
        if self.current:
            self.taste.completed(self.current)
        self.index = i
        t = self.queue[i]
        self._start_track(t)
        self._retried = False
        if self.settings.get("normalize", True):
            self.player.set_gain(self._gain_now(t["id"]))
        else:
            self.player.set_gain(0.0)
        self.status(f"Playing {t['title']}")
        self.root.after(5000, lambda: self._prefetch_next(t["id"]))

    def _upcoming(self):
        """The queue index that plays after this song, or None."""
        if self.repeat == "one" or not self.queue:
            return None
        n = self.index + 1
        if n < len(self.queue):
            return n
        return 0 if self.repeat == "all" else None

    def _source(self, tid):
        """(url or file, headers) if the song can start right now, else None."""
        local = self.saved.get(tid)
        if local and os.path.isfile(local["file"]):
            return local["file"], None
        hit = self.ytm._stream_cache.get(tid)
        if hit and hit[1] > time.time():
            return hit[0]
        return None

    def _transition_check(self, pos, dur):
        """Near the end of a song: start the crossfade, or line the next song
        up inside mpv so it follows with no gap."""
        if not self.current or not dur or self.player.paused or self.player.fading:
            return
        if self.sleep == "end":
            return  # nothing follows this song
        n = self._upcoming()
        if n is None:
            return
        left = dur - pos
        nid = self.queue[n]["id"]
        xf = int(self.settings.get("crossfade", 0) or 0)
        if xf > 0:
            if left <= xf and not self._fade_started and dur > xf * 2 + 5:
                if self._source(nid):
                    self._fade_started = True
                    self.play_index(n, fade=True)
                elif left > 1:
                    self._prefetch_next(self.current["id"])
        elif self.settings.get("gapless", True) and left <= 15 and self._queued is None \
                and not self.player.appended:
            src = self._source(nid)
            if src and self.player.append(*src):
                self._queued = n

    # ---------- speed ----------
    def _warm_up(self):
        """Load the heavy bits in the background so the first song starts faster."""
        def warm():
            self.ytm.api  # creates the YouTube Music client
            if self.queue:  # the song you're most likely to play first
                self.ytm.stream_url(self.queue[max(self.index, 0)]["id"])
        self.run_bg(warm, fail=lambda e: None)

    def _prefetch_next(self, tid):
        """While a song plays, get the next song's link ready."""
        if not self.current or self.current["id"] != tid:
            return
        nxt = self.index + 1
        if nxt >= len(self.queue) and self.repeat == "all" and self.queue:
            nxt = 0
        if nxt >= len(self.queue):
            return
        nid = self.queue[nxt]["id"]
        if nid not in self.saved and not self.ytm.has_stream(nid):
            self.run_bg(self.ytm.stream_url, (nid,), fail=lambda e: None)
        if self.settings.get("normalize", True) and nid not in (self.ytm.__dict__.get("_loud") or {}):
            self.run_bg(self.ytm.loudness, (nid,), fail=lambda e: None)

    # ---------- updates ----------
    def _got_update(self, found):
        """Like VS Code: the installed app fetches the update in the background,
        then one click on "Restart to update" installs it."""
        if not found:
            return
        tag, url, sums = found
        if not url or not updater.can_self_update():
            self.update_btn.config(text=f"Get {tag}")
            self.update_btn.pack(side="right", padx=px((0, 10)))
            return

        def ready(new):
            self.update_file = new
            self.update_btn.config(state="normal", text="Restart to update")
            self.update_btn.pack(side="right", padx=px((0, 10)))
            self.status(f"Ember {tag} is ready. Click Restart to update.")
        def failed(e):
            # Cut off or checksum mismatch: nothing is installed, the button
            # just opens the Releases page.
            self.update_btn.config(text=f"Get {tag}")
            self.update_btn.pack(side="right", padx=px((0, 10)))
        self.run_bg(updater.download, (url, sums, None), done=ready, fail=failed)

    def _check_ytdlp(self, tell=False):
        """Get a newer yt-dlp when there is one (installed app only, see ytupdate.py).
        tell: a song just failed, so say how it went either way."""
        if self._ytdlp_ready:
            return self._ytdlp_note()
        if self._ytdlp_busy:
            return
        self._ytdlp_busy = True

        def done(v):
            self._ytdlp_busy = False
            self._ytdlp_ready = v
            if v:
                self._ytdlp_note()
            elif tell:
                self.status("YouTube blocked the stream and there's no fix yet. Try again later")

        def fail(e):
            self._ytdlp_busy = False
            crashlog.log.warning("yt-dlp update: %s", e)
            if tell:
                self.status("YouTube blocked the stream. Couldn't check for a fix")
        self.run_bg(ytupdate.update, done=done, fail=fail)

    def _ytdlp_note(self):
        self.status("YouTube support was updated. Restart Ember to use it")

    def do_update(self):
        new = getattr(self, "update_file", None)
        if not new:
            webbrowser.open(updater.PAGE)
            return
        self.update_btn.config(state="disabled", text="Restarting\u2026")
        try:
            updater.install(new)
        except Exception:
            crashlog.log.exception("Couldn't start the update")
            self.update_file = None
            self.update_btn.config(state="normal", text="Get the update")
            self.status("Couldn't start the update. Get it from the Releases page")
            return
        self.quit()

    def _play_failed(self, code):
        """mpv couldn't open the stream (usually YouTube refused the URL)."""
        if not self.current or self._loading or self._play_job:
            return
        if not getattr(self, "_retried", False):
            self.ytm._stream_cache.pop(self.current["id"], None)
            self.status("Stream refused, trying again\u2026")
            self.play_index(self.index, retry=True)
        else:
            self._ended = True
            self._set_play("\u25b6")
            if getattr(sys, "frozen", False):
                self.status("YouTube refused the audio stream. Checking for a fix\u2026")
                self._check_ytdlp(tell=True)
            else:
                self.status("YouTube refused the audio stream. Run update.bat to update yt-dlp")

    def _note_skip(self):
        """Leaving a song in its first 30 seconds counts as a skip."""
        t = self.current
        if t and not self.counted:
            try:
                if self.player.position() < taste_mod.SKIP_SECONDS:
                    self.taste.skipped(t)
            except Exception:
                pass
        self.counted = True

    def toggle(self):
        if self.current is None:
            if self.queue:
                self.play_index(max(self.index, 0))
            return
        if self._loading or self._play_job:
            # still looking up the stream: remember it, the song starts that way
            self._want_paused = not self._want_paused
            self._set_play("\u25b6" if self._want_paused else "\u2016")
            return
        if self._ended:
            # the queue finished (or playback stopped): Play starts this song again
            return self.play_index(self.index)
        self.player.toggle()
        self._set_play("\u25b6" if self.player.paused else "\u2016")
        self._presence()

    def _is_saved(self, t):
        local = self.saved.get(t["id"])
        return bool(local and os.path.isfile(local["file"]))

    def next(self):
        if not self.online:
            # Offline: only saved songs can play, and there's no Auto play.
            j = netwatch.next_saved(self.queue, self.index + 1, self._is_saved,
                                    wrap=self.repeat == "all")
            if j is not None and j != self.index:
                return self.play_index(j)
            self._offline_stop()
            return
        if self.index + 1 < len(self.queue):
            self.play_index(self.index + 1)
        elif self.repeat == "all" and self.queue:
            self.play_index(0)
        elif self.current:
            # Queue ran out: ask YouTube Music for related songs.
            self.status("Finding more songs\u2026")
            gen = self._play_gen
            self.run_bg(self.ytm.related, (self.current["id"],),
                        done=lambda tracks: self._autoplay(tracks, gen),
                        fail=lambda e: self._autoplay([], gen))

    def _offline_stop(self):
        """Offline with no saved song left to play: stop and say why."""
        if self.current and not self.player.paused and not self._is_saved(self.current):
            self.player.toggle()
        self._ended = True
        self._set_play("\u25b6")
        self.status("You're offline and no saved songs are left in the queue")

    # ---------- offline ----------
    HOME_TABS = ("home", "search")

    def _busy_elsewhere(self):
        """Now Playing, Settings or another window is open: don't move the user."""
        if getattr(self, "npf_open", False):
            return True
        for w in (getattr(self, "_settings_win", None), getattr(self, "_help", None)):
            try:
                if w is not None and w.winfo_exists():
                    return True
            except tk.TclError:
                pass
        return False

    def _net_changed(self, up):
        was = self.online
        self.online = up
        if not up and was:
            self._show_banner("You're offline \u2014 showing your saved songs", off=True)
            if self.tab in self.HOME_TABS and not self._busy_elsewhere():
                self.show_library(library.DOWNLOADED)
        elif up and not was:
            self._show_banner("Back online", off=False)
            self.root.after(2500, lambda: self.online and self._hide_banner())
            self.status("Back online")
            self.root.after(3000, self._resume_playlist_downloads)

    def _show_banner(self, text, off):
        """A strip that eases down from the top of the window."""
        if self._net_banner is None:
            self._net_banner = tk.Label(self.root, bd=0, padx=px(16), pady=px(8),
                                        font=fonts.semi(10))
        b = self._net_banner
        b.config(text=text, bg="#363636" if off else ACCENT, fg=FG if off else "#000000")
        self._slide_banner(px(14), from_y=-px(40))

    def _hide_banner(self):
        if self._net_banner is not None and self._net_banner.winfo_ismapped():
            self._slide_banner(-px(48), then=lambda: self._net_banner.place_forget())

    def _slide_banner(self, to_y, from_y=None, then=None, ms=280):
        b = self._net_banner
        if self._net_job:
            self.root.after_cancel(self._net_job)
            self._net_job = None
        try:
            start = float(b.place_info().get("y", from_y if from_y is not None else to_y)) \
                if b.winfo_manager() == "place" else (from_y if from_y is not None else to_y)
        except (tk.TclError, ValueError):
            start = from_y or 0
        b.place(relx=0.5, y=int(start), anchor="n")
        b.lift()
        t0 = time.monotonic()

        def step():
            k = min(1.0, (time.monotonic() - t0) * 1000 / ms)
            e = 1 - (1 - k) ** 3
            b.place_configure(y=int(start + (to_y - start) * e))
            if k < 1.0:
                self._net_job = self.root.after(12, step)
            else:
                self._net_job = None
                if then:
                    then()
        step()

    def _autoplay(self, tracks, gen):
        if gen != self._play_gen:
            return  # another song was picked while these loaded: leave it alone
        # YouTube's next songs, minus what you skip, other uploads of songs already
        # queued, non-music and over-represented artists (taste.fill)
        seed = (self.current or {}).get("id", "")
        try:
            new = self.taste.fill(seed, tracks, limit=10, have=self.queue)
        except Exception:
            known = {t["id"] for t in self.queue}
            new = [t for t in tracks if t["id"] not in known]
        if not new:
            self.status("Queue finished")
            self._ended = True
            self._set_play("\u25b6")
            return
        self.queue.extend(new)
        self.play_index(self.index + 1)

    def _stale_event(self):
        """An end / error from mpv that belongs to a song we already left: a new
        request is loading, or one started a moment ago."""
        return bool(self._loading or self._play_job) or time.monotonic() - self._play_at < 0.8

    def _track_ended(self):
        if self._stale_event():
            return
        if self.current:
            self.taste.completed(self.current)
        if self.sleep == "end":
            self._sleep_done()
            self._ended = True
            self._set_play("\u25b6")
            return
        if self.repeat == "one" and self.current:
            self.play_index(self.index)
        else:
            self.next()

    def _media_key(self, name, value=None):
        if name == "toggle":
            self.toggle()
        elif name in ("play", "pause"):
            if self._is_playing() != (name == "play"):
                self.toggle()
        elif name == "seek":
            self._seek_to(value)
        elif name == "next":
            self.next()
        elif name == "prev":
            self.prev()
        elif name == "stop" and self.current and not self.player.paused:
            self.toggle()

    def _is_playing(self):
        """What the play button shows: also true while a song you started is loading."""
        if not self.current or self._ended:
            return False
        return not (self._want_paused if self._loading or self._play_job else self.player.paused)

    def _nudge_volume(self, d):
        v = max(0, min(100, int(self.vol_var.get()) + d))
        self.vol_var.set(v)
        self._set_volume(v)

    def toggle_shuffle(self):
        """Shuffle on: the current song stays first and every other song in Up next
        follows in one random order, made once (next / previous walk it, nothing
        repeats until all have played). Shuffle off: back to the original order,
        carrying on from the current song. Edits made meanwhile are kept."""
        self.shuffle = not self.shuffle
        if self.shuffle:
            self._shuffle_from_current()
        else:
            self._unshuffle()
        self._mode_buttons()
        self.status("Shuffle on" if self.shuffle else "Shuffle off")

    def _shuffle_from_current(self, orig=None):
        q = list(self.queue) if orig is None else list(orig)
        self._orig = q
        cur = self.queue[self.index] if 0 <= self.index < len(self.queue) else None
        rest = [t for t in self.queue if t is not cur]
        random.shuffle(rest)
        self.queue = ([cur] if cur is not None else []) + rest
        self.index = 0 if cur is not None else -1
        self._refresh_queue()

    def _unshuffle(self):
        orig, self._orig = getattr(self, "_orig", None), None
        if not orig:
            return
        # the original order, minus songs removed while shuffled, plus songs added
        # (in the order they were added); multiset by identity, so a song that is
        # in the queue twice stays twice
        left = {}
        for t in self.queue:
            left[id(t)] = left.get(id(t), 0) + 1
        out = []
        for t in orig:
            if left.get(id(t), 0):
                left[id(t)] -= 1
                out.append(t)
        for t in self.queue:
            if left.get(id(t), 0):
                left[id(t)] -= 1
                out.append(t)
        cur = self.queue[self.index] if 0 <= self.index < len(self.queue) else None
        self.queue = out
        self.index = next((k for k, t in enumerate(out) if t is cur), max(0, min(self.index, len(out) - 1)))
        self._refresh_queue()

    def cycle_repeat(self):
        self.repeat = {"off": "all", "all": "one", "one": "off"}[self.repeat]
        self._mode_buttons()
        self.status({"off": "Repeat off", "all": "Repeating the queue",
                     "one": "Repeating this song"}[self.repeat])

    def _open_path(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            self.status(f"Couldn't open it: {str(e)[:60]}")

    def show_help(self):
        """Keyboard shortcuts (F1, or Settings > About). Everything else about Ember
        lives once, in Settings > About."""
        if getattr(self, "_help", None) and self._help.winfo_exists():
            self._help.lift()
            return
        win, body = self._dialog("Keyboard shortcuts")
        self._help = win
        p = self.pal
        keys = (("Space", "play / pause"), ("Ctrl + \u2192 / \u2190", "next / previous"),
                ("Ctrl + \u2191 / \u2193", "volume"), ("Ctrl + S", "shuffle"),
                ("Ctrl + R", "repeat"), ("Ctrl + F", "search"), ("Ctrl + 1 / 2 / 3", "Home / Search / Library"),
                ("Ctrl + Q", "Up next"), ("Ctrl + L", "lyrics"), ("Ctrl + N", "full player"),
                ("Ctrl + T", "sleep timer"),
                ("F11" if not MAC else "F11 / Ctrl + Cmd + F", "fullscreen"), ("Esc", "close / leave fullscreen"),
                ("Backspace", "back"), ("Double-click", "play / open"),
                ("Right-click" if not MAC else "Right-click / Ctrl-click", "more options"),
                ("Media keys", "play / pause, next, previous"))
        grid = tk.Frame(body, bg=p["PANEL"])
        grid.pack(anchor="w")
        for i, (k, what) in enumerate(keys):
            tk.Label(grid, text=k, bg=p["PANEL"], fg=p["ACCENT"], font=fonts.mono(10)
                     ).grid(row=i, column=0, sticky="w", padx=px((0, 14)))
            tk.Label(grid, text=what, bg=p["PANEL"], fg=p["FG"], font=fonts.ui(10)
                     ).grid(row=i, column=1, sticky="w")
        win.bind("<Escape>", lambda e: win.destroy())
        self._center(win, third=True)

    def prev(self):
        if self.player.position() > 3 or self.index <= 0:
            self.player.seek(0)
        else:
            self.play_index(self.index - 1)

    def _seek_release(self, e=None):
        if self._loading or self._play_job:
            # seeking before the song has loaded: it starts from there
            dur = parse_dur((self.current or {}).get("duration"))
        else:
            dur = self.player.duration()
        if dur:
            self._seek_to(self.seek_var.get() / 100 * dur)
        self.seeking = False

    def _seek_to(self, sec):
        if self._loading or self._play_job:
            self._pending_seek = sec
        elif self.current and self.player.duration():
            self.player.seek(sec)
            self._fade_started = False
            self._drop_gapless()
            self.root.after(300, self._presence)

    def _tick(self):
        # Two updates a second keeps CPU near zero (four while lyrics are open).
        now = time.monotonic()
        step, self._last_tick = now - self._last_tick, now
        hidden = self._hidden()
        try:
            self._sleep_check()
            pos, dur = self.player.position(), self.player.duration()
            playing = bool(self.current) and bool(pos) and not self.player.paused
            if hidden:
                # Minimised: no drawing at all, only what keeps the music going
                # (gapless / crossfade into the next song, counting plays, scrobbles).
                self._tick_audio(pos, dur, playing, step)
                return
            self.eq.step(playing)
            # the play/pause icon follows the player (media keys, mpv pausing on its own)
            if self.current and not (self._loading or self._play_job):
                want = "play" if (self._ended or self.player.paused) else "pause"
                if self.play_btn.icon != want:
                    self._set_play("\u25b6" if want == "play" else "\u2016")
            p, d = fmt(pos), fmt(dur)
            if p != self.pos_lbl.cget("text"):  # skip redraws when nothing changed
                self.pos_lbl.config(text=p)
            if d != self.dur_lbl.cget("text"):
                self.dur_lbl.config(text=d)
            if dur and not self.seeking:
                self.seek_var.set(pos / dur * 100)
            if self.npf_open:
                txt = f"{p}  /  {d}"
                if txt != self.npf_time.cget("text"):
                    self.npf_time.config(text=txt)
            self._tick_audio(pos, dur, playing, step)
            if self.lyr and self._lyrics_wanted():
                self._lyrics_follow(pos)
        except Exception:
            pass
        finally:
            self.root.after(1000 if hidden else 250 if self._lyrics_wanted() else 500, self._tick)

    def _tick_audio(self, pos, dur, playing, step):
        # 30 seconds in (or most of a short song) counts as a play.
        if self.current and not self.counted and pos and (
                pos > 30 or (dur and pos > dur * 0.6)):
            self.counted = True
            self.taste.played(self.current)
        if playing:
            self._listen += min(step, 2.0)
            if self._lfm_on and not self._scrobbled and \
                    lastfm.should_scrobble(self._listen, dur):
                self._scrobbled = True
                self.run_bg(lastfm.scrobble, (self.current, self._started_at, dur),
                            fail=lambda e: None)
        self._transition_check(pos, dur)

    def _hidden(self):
        """The window is minimised (or otherwise not on screen)."""
        try:
            return self.root.state() in ("iconic", "withdrawn") or not self.root.winfo_viewable()
        except tk.TclError:
            return False

    def _set_np_title(self):
        """One line each in the miniplayer, cut with \u2026 to the room it has."""
        t = self.current
        if not t:
            return
        w = getattr(self, "_mini_w", px(200))
        self.np_title.config(text=ellipsize(t["title"], fonts.semi(10), w))
        self.np_artist.config(text=ellipsize(t["artist"], fonts.ui(9), w + px(30)))

    # ---------- full-window Now Playing ----------
    def _set_play(self, text):
        icon = "play" if text == "\u25b6" else "pause"
        self.play_btn.set_icon(icon)
        if getattr(self, "npf", None) is not None:
            self.npf_play.set_icon(icon)

    def _build_np_full(self):
        """A big cover with title and controls that slides up over the window
        (like the phone's full-screen player) and slides back down to close."""
        f = self.npf = tk.Frame(self.root, bd=0, highlightthickness=0)
        self.npf_open = False
        self.npf_off = 0.0       # current slide offset in px (0 = fully open)
        self._npf_job = None
        self._npf_drag = None
        self._npf_photo = None
        self._npf_bg = PANEL
        head = tk.Frame(f, bd=0, height=px(48))
        head.pack(fill="x", padx=px(16), pady=px((12, 0)))
        self.npf_head = head
        self.npf_close = IconButton(head, "down", self.close_np_full, tip="Close (Esc)", size=48,
                                    glyph=26, bg=PANEL, fg=LYRIC)
        self.npf_close.pack(side="left")
        self.npf_sleep = IconButton(head, "moon", self._sleep_menu, tip="Sleep timer (Ctrl+T)", size=48,
                                    glyph=20, bg=PANEL, fg=LYRIC)
        self.npf_sleep.pack(side="right")
        # centred on the window, not on what's left beside the close button
        self.npf_label = tk.Label(head, text="NOW PLAYING", font=fonts.mono(9))
        self.npf_label.place(relx=0.5, rely=0.5, anchor="center")
        # Cover, titles and controls are one block, centred as a whole in the space
        # under the header (no dead band between the cover and the title).
        body = self.npf_body = tk.Frame(f, bd=0)
        body.pack(fill="both", expand=True)
        stage = self.npf_stage = tk.Frame(body, bd=0)
        stage.place(relx=0.5, rely=0.5, anchor="center")
        # The art row: the cover alone, or (Lyrics / Up next on) the cover with the
        # view beside it on a wide window, or the view in the cover's place on a narrow one.
        art = self.npf_art_row = tk.Frame(stage, bd=0)
        art.pack(pady=px((0, 24)))
        self.npf_cover = tk.Label(art, bd=0, cursor="fleur")
        self.npf_cover.pack(side="left")
        self.npf_mode = None      # None, "lyrics" or "queue": the view shown inside the player
        self.npf_panel = tk.Frame(art, bd=0, width=px(300), height=px(300))
        self.npf_panel.pack_propagate(False)
        self.npf_lyr = tk.Text(self.npf_panel, bd=0, highlightthickness=0, wrap="word", cursor="hand2",
                               font=fonts.ui(15), padx=px(12), pady=px(8), spacing1=px(6),
                               spacing3=px(6), height=1, width=1)
        self.npf_lyr.tag_configure("base", justify="center")
        self.npf_lyr.tag_configure("cur", foreground=ACCENT, font=fonts.semi(17))
        self.npf_lyr.tag_configure("past", foreground=LYRIC_PAST)
        self.npf_lyr.tag_configure("note", foreground=LYRIC, font=fonts.ui(13))   # loading / none
        self.npf_lyr.tag_configure("src", foreground=LYRIC_PAST, font=fonts.mono(9))
        self.npf_lyr.bind("<Button-1>", self._lyric_click)
        self.npf_lyr.config(state="disabled")
        self._lyr_keep_line(self.npf_lyr)
        self.npf_q = TrackList(self, self.npf_panel, cols=("artist", "dur"), cover=40)
        self.npf_q.tree.configure(style="Npf.Ember.Treeview")
        self.npf_q.frame.configure(style="Npf.TFrame")
        # no scrollbar on the cover-coloured player (the wheel scrolls; a cut row shows there is more)
        self.npf_q.sb.grid_forget()
        self.npf_q._sb_set = lambda a, b: None
        self.npf_q.tree.configure(yscrollcommand="")
        self.npf_q.tree.column("#0", width=px(220), minwidth=px(100))
        self.npf_q.tree.column("artist", width=px(120))
        self.npf_q.on_activate = lambda i: self.play_index(i)
        self.npf_q.on_menu = self._queue_row_menu
        self.npf_title = tk.Label(stage, text="", font=fonts.semi(18), justify="center")
        self.npf_title.pack()
        self.npf_artist = tk.Label(stage, text="", font=fonts.ui(12), justify="center")
        self.npf_artist.pack(pady=px((4, 8)))
        self.npf_time = tk.Label(stage, text="0:00  /  0:00", font=fonts.mono(10))
        self.npf_time.pack()
        # Like | shuffle prev PLAY next repeat | more: mirror-symmetric around Play.
        ctl = tk.Frame(stage, bd=0)
        ctl.pack(pady=px((12, 0)))
        self.npf_ctl = ctl
        mk = lambda *a, **k: IconButton(ctl, *a, bg=PANEL, fg=LYRIC, **k)  # noqa: E731
        self.npf_like = mk("heart", self.toggle_like, tip="Like", size=48, glyph=22)
        self.npf_shuffle = mk("shuffle", self.toggle_shuffle, tip="Shuffle", size=48, glyph=20, on=self.shuffle)
        self.npf_prev = mk("prev", self.prev, tip="Previous", size=48, glyph=20)
        self.npf_play = mk("play", self.toggle, tip="Play / pause", size=64, glyph=24, filled=True)
        self.npf_next = mk("next", self.next, tip="Next", size=48, glyph=20)
        self.npf_repeat = mk("repeat_one" if self.repeat == "one" else "repeat", self.cycle_repeat,
                             tip="Repeat", size=48, glyph=20, on=self.repeat != "off")
        self.npf_more = mk("more", lambda: self.current and self._song_menu_at(self.npf_more),
                           tip="More", size=48, glyph=20)
        row = (self.npf_like, self.npf_shuffle, self.npf_prev, self.npf_play, self.npf_next,
               self.npf_repeat, self.npf_more)
        gaps = (0, 20, 8, 12, 12, 8, 20)   # px before each button, mirrored around Play
        for i, (b, g) in enumerate(zip(row, gaps)):
            b.grid(row=0, column=i, padx=(px(g), 0))
        # Lyrics | Up next: a second, smaller row centred under Play, so the main row
        # stays mirror-symmetric around it. They show the view inside the player.
        views = self.npf_views = tk.Frame(stage, bd=0)
        views.pack(pady=px((8, 0)))
        self.npf_lyr_btn = IconButton(views, "lyrics", lambda: self.npf_set_mode("lyrics"),
                                      tip="Lyrics (Ctrl+L)", size=48, glyph=18, bg=PANEL, fg=LYRIC)
        self.npf_q_btn = IconButton(views, "queue", lambda: self.npf_set_mode("queue"),
                                    tip="Up next (Ctrl+Q)", size=48, glyph=18, bg=PANEL, fg=LYRIC)
        self.npf_lyr_btn.grid(row=0, column=0, padx=(0, px(8)))
        self.npf_q_btn.grid(row=0, column=1, padx=(px(8), 0))
        self.npf_btns = (self.npf_close, self.npf_sleep, self.npf_more, self.npf_shuffle, self.npf_prev, self.npf_play,
                         self.npf_next, self.npf_repeat, self.npf_like, self.npf_lyr_btn, self.npf_q_btn)
        # Drag the header or the cover down to close; it follows the mouse.
        for w in (head, self.npf_label, self.npf_cover, f, body, stage, art):
            w.bind("<ButtonPress-1>", self._npf_press, add="+")
            w.bind("<B1-Motion>", self._npf_motion, add="+")
            w.bind("<ButtonRelease-1>", self._npf_release, add="+")
        f.bind("<Configure>", lambda e: self._npf_art(), add="+")
        self._npf_colors()

    def _sleep_menu(self):
        self._popup(self._fill(self._menu(), self._sleep_acts()), self.npf_sleep if self.npf_open else self.play_btn)

    def _song_menu_at(self, widget):
        m = self._fill(self._menu(), self._song_acts(self.current))
        self._popup(m, widget)

    def _npf_colors(self):
        """The full player sits on the cover's colour, like the phone (darkened so the
        grey text keeps 4.5:1). The Glass theme uses its tinted panel instead."""
        if self.glass_on or not self.current:
            bg = self._panel
        else:
            url = cover_of(self.current)
            c = self.covers.color.get(url)
            if c is None:
                self.covers.backdrop(url, lambda c: self._npf_colors())
                bg = self._panel
            else:
                c2 = theme.mix(c, BG, 0.45)
                rgb = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
                bg = glass._hex(glass._darken_until(rgb, (214, 214, 214), 4.5))
        self._npf_bg = bg
        for w in (self.npf, self.npf_head, self.npf_body, self.npf_stage, self.npf_ctl, self.npf_cover,
                  self.npf_art_row, self.npf_panel, self.npf_views):
            w.config(bg=bg)
        self.npf_lyr.config(bg=bg, fg=LYRIC, selectbackground=bg, inactiveselectbackground=bg)
        self.npf_lyr.tag_configure("cur", foreground=self.pal["ACCENT"])
        s = ttk.Style()
        s.configure("Npf.Ember.Treeview", background=bg, fieldbackground=bg)
        s.map("Npf.Ember.Treeview", background=[("selected", theme.mix(bg, "#ffffff", 0.12))],
              foreground=[("selected", FG)])
        s.configure("Npf.TFrame", background=bg)
        self.npf_q.tree.tag_configure("hover", background=theme.mix(bg, "#ffffff", 0.07))
        self.npf_label.config(bg=bg, fg=ACCENT if self.glass_on or not self.current else LYRIC)
        self.npf_title.config(bg=bg, fg=FG)
        self.npf_artist.config(bg=bg, fg=LYRIC)   # lighter than DIM: readable on tinted glass
        self.npf_time.config(bg=bg, fg=LYRIC)
        for b in self.npf_btns:
            b.recolor(bg)

    def _npf_texts(self):
        """One line each, cut with \u2026 to the width the block can take, so a long
        title never pushes the controls off the bottom."""
        t = self.current
        w = max(px(240), min(self.root.winfo_width() - px(96), px(900)))
        self.npf_title.config(text=ellipsize(t["title"], fonts.semi(18), w) if t else "Nothing playing")
        self.npf_artist.config(text=ellipsize(t["artist"], fonts.ui(12), w) if t else "")

    NPF_GAP = 48    # between the cover and the Lyrics / Up next view beside it

    def _npf_wide(self):
        """Lyrics / Up next go beside the cover on a wide window, in its place on a narrow one."""
        return self.root.winfo_width() >= px(900)

    def _npf_art(self):
        """Fit the big cover (and the Lyrics / Up next view) to the room the header,
        titles and controls leave; only rebuilt when a size, the view or the song changes."""
        if getattr(self, "npf", None) is None:
            return
        h = self.root.winfo_height() - self._npf_bar_h()
        w = self.root.winfo_width()
        # everything in the block except the art row, measured (scales with the display)
        rest = (self.npf_head.winfo_reqheight() + px(12) + px(24) + self.npf_title.winfo_reqheight()
                + self.npf_artist.winfo_reqheight() + px(12) + self.npf_time.winfo_reqheight()
                + px(12) + self.npf_ctl.winfo_reqheight() + px(8) + self.npf_views.winfo_reqheight()
                + px(40))
        mode, wide = self.npf_mode, self._npf_wide()
        room_w = w - px(96)
        if mode and wide:
            room_w = (room_w - px(self.NPF_GAP)) // 2
        size = int(max(px(120), min(room_w, h - rest, px(560))))
        url = (self.current or {}).get("thumb")
        img = self.art_big.get(url) if url else None
        key = (url, size, img is None, w, mode, wide)
        if key == getattr(self, "_npf_key", None):
            return
        self._npf_key = key
        self._npf_texts()
        # the art row: [cover], [cover gap view] or [view]
        show_cover = not mode or wide
        self.npf_cover.pack_forget()
        self.npf_panel.pack_forget()
        if show_cover:
            self.npf_cover.pack(side="left")
        if mode:
            pw = size if wide else int(max(px(240), min(w - px(96), px(640))))
            self.npf_panel.config(width=pw, height=size)
            # Up next's columns share the box exactly (a Treeview never shrinks to fit):
            # title, then artist (dropped when the box is small), then the time.
            q = self.npf_q.tree
            dur = px(54)
            show_artist = pw >= px(380)
            q.configure(displaycolumns=("artist", "dur") if show_artist else ("dur",))
            title_w = int((pw - dur) * (0.6 if show_artist else 1.0))
            q.column("#0", width=title_w, minwidth=px(60))
            q.column("artist", width=max(px(40), pw - dur - title_w - px(2)), minwidth=px(30))
            q.column("dur", width=dur)
            self.npf_q.narrow = not show_artist
            self.npf_panel.pack(side="left", padx=(px(self.NPF_GAP), 0) if wide else 0)
            self.npf_q.frame.pack_forget()
            self.npf_lyr.pack_forget()
            if mode == "queue":
                self.npf_q.frame.pack(fill="both", expand=True)
                self.root.after_idle(self._npf_q_show_current)
            else:
                # a loading / "no lyrics" line sits in the middle of the box, not at its top
                self.npf_lyr.tag_configure("note", spacing1=max(0, size // 2 - px(24)))
                self.npf_lyr.pack(fill="both", expand=True)
                self.root.after_idle(lambda: self._lyr_line >= 0 and self._lyrics_scroll(self._lyr_line))
        if not show_cover:
            return
        if img is None:
            self._npf_photo = tk.PhotoImage(width=size, height=size)
            self.npf_cover.config(image=self._npf_photo, bg="#333333")
            return
        self._npf_photo = ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))
        self.npf_cover.config(image=self._npf_photo, bg=self._npf_bg)

    def npf_set_mode(self, mode):
        """Lyrics / Up next inside the full player; the same button again goes back
        to the cover alone."""
        mode = None if mode == self.npf_mode else mode
        self.npf_mode = mode
        if mode == "lyrics" and self.current and self._lyr_for != self.current["id"]:
            self._fetch_lyrics()
        elif mode == "lyrics" and not self.current:
            self._lyr_set([("Play a song to see its lyrics.", "note")])
        self._npf_key = None
        self._npf_art()
        self._side_buttons()

    def _npf_q_show_current(self):
        t = self.npf_q.tree
        iid = str(self.index)
        if t.exists(iid):
            t.see(iid)
            # the playing song at the top of the view, Up next under it
            try:
                n = max(len(self.queue), 1)
                t.yview_moveto(max(0.0, self.index / n))
            except tk.TclError:
                pass

    def _npf_bar_h(self):
        try:
            return self.bar.winfo_height() + px(20)
        except Exception:
            return px(90)

    def _npf_place(self, off):
        self.npf_off = off
        self.npf.place(x=0, y=int(off), relwidth=1, relheight=1, height=-self._npf_bar_h())
        self.bar.lift()  # the player bar stays on top, like the phone's controls

    def _npf_animate(self, target, ms=240, then=None):
        """Ease-out slide from the current offset to `target` (px)."""
        if self._npf_job:
            self.root.after_cancel(self._npf_job)
            self._npf_job = None
        start, t0 = self.npf_off, time.monotonic()

        def step():
            k = min(1.0, (time.monotonic() - t0) * 1000 / ms)
            e = 1 - (1 - k) ** 3  # ease-out cubic
            self._npf_place(start + (target - start) * e)
            if k < 1.0:
                self._npf_job = self.root.after(15, step)
            else:
                self._npf_job = None
                if then:
                    then()
        step()

    def _npf_closed_off(self):
        return max(self.root.winfo_height() - self._npf_bar_h(), px(200))

    def _npf_show(self):
        self.npf_open = True
        self._npf_texts()
        self._npf_key = None
        self._npf_colors()
        self._npf_art()
        self._show_heart()
        self.npf_play.set_icon(self.play_btn.icon)
        self.npf_play.morph = self.play_btn.morph
        self.npf_shuffle.set_on(self.shuffle, animate=False)
        self.npf_repeat.set_on(self.repeat != "off", animate=False)
        self.npf_time.config(text=f"{self.pos_lbl.cget('text')}  /  {self.dur_lbl.cget('text')}")
        self.expand_btn.set_icon("down")
        if self.npf_mode == "lyrics" and self.current and self._lyr_for != self.current["id"]:
            self._fetch_lyrics()
        self._lyr_line = -2 if self._lyr_line >= 0 else self._lyr_line   # re-mark the sung line
        self._side_buttons()

    def open_np_full(self):
        if not self.current:
            return self.status("Play something first, then open the player")
        if self.npf_open and not self._npf_job:
            return
        if not self.npf_open:
            self._npf_show()
            self._npf_place(self._npf_closed_off())
        self._npf_animate(0)

    def close_np_full(self):
        if not self.npf_open:
            return

        def gone():
            self.npf.place_forget()
            self.npf_open = False
            self.expand_btn.set_icon("up")
            self._side_buttons()
        self._npf_animate(self._npf_closed_off(), ms=200, then=gone)

    def toggle_np_full(self):
        if self.npf_open and self._npf_job is None and self.npf_off < 1:
            self.close_np_full()
        else:
            self.open_np_full()

    # Drag the full view down: it follows the mouse; let go past a quarter to close.
    def _npf_press(self, e):
        if self.npf_open and self._npf_job is None:
            self._npf_drag = (e.y_root, self.npf_off)

    def _npf_motion(self, e):
        if self._npf_drag:
            y0, off0 = self._npf_drag
            self._npf_place(max(0, off0 + e.y_root - y0))

    def _npf_release(self, e):
        if not self._npf_drag:
            return
        self._npf_drag = None
        if self.npf_off > self._npf_closed_off() * 0.22:
            self.close_np_full()
        elif self.npf_off > 0:
            self._npf_animate(0, ms=180)

    # The card / bar as a miniplayer: click to open, or drag up and it follows.
    def _mini_press(self, e):
        self._mini_drag_from = e.y_root
        self._mini_dragged = False

    def _mini_drag(self, e):
        y0 = getattr(self, "_mini_drag_from", None)
        if y0 is None or self.npf_open and self._npf_job is None and self.npf_off == 0:
            return
        dy = y0 - e.y_root
        if dy > px(12) and self.current:
            self._mini_dragged = True
            if not self.npf_open:
                self._npf_show()
            self._npf_place(max(0, self._npf_closed_off() - dy))

    def _mini_release(self, e):
        y0 = getattr(self, "_mini_drag_from", None)
        self._mini_drag_from = None
        if y0 is None:
            return
        if getattr(self, "_mini_dragged", False):
            # Past a fifth of the way up: open. Otherwise slide back down.
            if self.npf_off < self._npf_closed_off() * 0.8:
                self._npf_animate(0, ms=180)
            else:
                self.close_np_full()
        elif e.widget in (self.art_label, self.np_title, self.np_artist) and abs(y0 - e.y_root) < px(4):
            self.open_np_full()

    # ---------- now playing: up next / lyrics ----------
    NP_VIEW_MS = 300

    def show_np_view(self, key):
        """Slide "Up next" or "Lyrics" up into the side panel."""
        if not self.side_open:
            return self.open_side(key)
        if key == self.np_view:
            return self._side_buttons()
        self.np_view = key
        for k, b in self.view_btns.items():
            b.config(style="TabOn.TButton" if k == key else "Tab.TButton")
        self._side_buttons()
        show = self.q_frame if key == "queue" else self.lyr_frame
        hide = self.lyr_frame if key == "queue" else self.q_frame
        if key == "queue":
            self.q_more.pack(side="right", before=None) if not self.q_more.winfo_ismapped() else None
        else:
            self.q_more.pack_forget()
            if self.current and self._lyr_for != self.current["id"]:
                self._fetch_lyrics()
            elif not self.current:
                self._lyr_set([("Play a song to see its lyrics.", "note")])
        # A view switch mid-slide takes over from where the last one was, no jump.
        job = getattr(self, "_npv_job", None)
        if job:
            self.root.after_cancel(job)
            self._npv_job = None
        try:
            start = float(show.place_info().get("rely", 1)) if show.winfo_manager() == "place" else 1.0
        except (tk.TclError, ValueError):
            start = 1.0
        if start <= 0.0:
            start = 1.0
        show.place(x=0, rely=start, relwidth=1, relheight=1)
        show.lift()
        t0, ms = time.monotonic(), self.NP_VIEW_MS

        def slide():
            # Time-based, critically-damped ease (the same feel as the phone's spring).
            k = min(1.0, (time.monotonic() - t0) * 1000 / ms)
            e = 1 - (1 - k) ** 3 * (1 + 3 * k)  # smooth ease-out, no overshoot
            show.place_configure(rely=start * (1 - e))
            if k < 1.0:
                self._npv_job = self.root.after(12, slide)
            else:
                self._npv_job = None
                hide.place_forget()
                if key == "lyrics" and self._lyr_line >= 0:
                    self._lyrics_scroll(self._lyr_line)
        slide()

    def _lyr_texts(self):
        """The lyrics views: the side panel's and the full player's."""
        return [t for t in (getattr(self, "lyr_text", None), getattr(self, "npf_lyr", None)) if t is not None]

    def _lyrics_wanted(self):
        return self.np_view == "lyrics" or (self.npf_open and getattr(self, "npf_mode", None) == "lyrics")

    def _lyr_set(self, parts):
        for t in self._lyr_texts():
            t.config(state="normal")
            t.delete("1.0", "end")
            for text, tag in parts:
                t.insert("end", fonts.safe(text), (tag, "base") if tag else ("base",))
            t.config(state="disabled")
            t.yview_moveto(0)

    def _fetch_lyrics(self):
        t = self.current
        if not t:
            return self._lyr_set([("Play a song to see its lyrics.", "note")])
        self._lyr_for = t["id"]
        self.lyr, self._lyr_line = None, -1
        self._lyr_set([("Looking for lyrics\u2026", "note")])

        def done(res):
            if self.current is not t:
                return
            self.lyr = res if res.get("lines") else None
            if not self.lyr:
                self._lyr_for = None  # try again next time (maybe offline now)
                return self._lyr_set([("No lyrics found for this song.", "note")])
            parts = [(line[1] or "\u266a", "") for line in res["lines"]]
            parts = [(p + "\n", tag) for p, tag in parts]
            src = res.get("source", "")
            note = ("synced" if res.get("synced") else "not synced") + (f" \u00b7 {src}" if src else "")
            self._lyr_set(parts + [("\n" + note, "src")])
            self._lyr_line = -1
        self.run_bg(lyrics.get, (dict(t), self.ytm), done=done,
                    fail=lambda e: self._lyr_set([("Couldn't load lyrics.", "note")]))

    def _lyrics_follow(self, pos):
        if not self.lyr or not self.lyr.get("synced"):
            return
        i = lyrics.line_at(self.lyr["lines"], pos + 0.25)
        if i == self._lyr_line:
            return
        for t in self._lyr_texts():
            t.tag_remove("cur", "1.0", "end")
            t.tag_remove("past", "1.0", "end")
            if i > 0:
                t.tag_add("past", "1.0", f"{i + 1}.0")
            if i >= 0:
                t.tag_add("cur", f"{i + 1}.0", f"{i + 1}.end")
        if i >= 0:
            self._lyrics_scroll(i)
        self._lyr_line = i

    def _lyr_keep_line(self, t):
        """When a lyrics view appears or changes size (fullscreen, scaling, a new
        window size), bring the sung line back into view once it settles."""
        jobs = self.__dict__.setdefault("_lyr_cfg_jobs", {})

        def later(_e=None):
            if jobs.get(t):
                self.root.after_cancel(jobs.pop(t))

            def go():
                jobs.pop(t, None)
                if self._lyr_line >= 0 and t.winfo_ismapped():
                    self._lyrics_scroll(self._lyr_line)
            jobs[t] = self.root.after(80, go)
        t.bind("<Map>", later, add="+")
        t.bind("<Configure>", later, add="+")

    def _lyrics_scroll(self, i):
        """Keep the sung line a little above the middle of each lyrics view
        (measured in pixels, so wrapped lines and the bigger current line count)."""
        for t in self._lyr_texts():
            if not t.winfo_ismapped():
                continue
            try:
                def ypx(a, b):
                    r = t.count(a, b, "update", "ypixels")
                    return (r[0] if isinstance(r, tuple) else r) or 0
                total = ypx("1.0", "end")
                if total <= 0:
                    continue
                y = ypx("1.0", f"{i + 1}.0")
                view = max(t.winfo_height(), 1)
                # top of the view on a line's edge, so no half-cut line sits at the top
                j = i
                while j > 0 and y - ypx("1.0", f"{j}.0") <= view * 0.4:
                    j -= 1
                top = ypx("1.0", f"{j + 1}.0") if j < i else y
                self._lyr_glide(t, max(0.0, min(1.0, top / total)))
            except tk.TclError:
                pass

    def _lyr_glide(self, t, target, ms=320):
        """Ease a lyrics view to `target` (a yview fraction) instead of jumping."""
        jobs = self.__dict__.setdefault("_lyr_jobs", {})
        if jobs.get(t):
            self.root.after_cancel(jobs.pop(t))
        try:
            start = t.yview()[0]
        except tk.TclError:
            return
        if abs(target - start) < 1e-4:
            return
        t0 = time.monotonic()

        def step():
            k = min(1.0, (time.monotonic() - t0) * 1000 / ms)
            e = 1 - (1 - k) ** 3
            try:
                t.yview_moveto(start + (target - start) * e)
            except tk.TclError:
                jobs.pop(t, None)
                return
            if k < 1.0:
                jobs[t] = self.root.after(15, step)
            else:
                jobs.pop(t, None)
        step()

    def _lyric_click(self, e):
        """Tap a synced line to jump there."""
        if not self.lyr or not self.lyr.get("synced"):
            return
        line = int(e.widget.index(f"@{e.x},{e.y}").split(".")[0]) - 1
        if 0 <= line < len(self.lyr["lines"]):
            self.player.seek(self.lyr["lines"][line][0])
            self._fade_started = False
            self._drop_gapless()
            self._lyr_line = -2  # force a redraw on the next tick

    # ---------- likes ----------
    def _show_heart(self):
        on = self._liked_now()
        self.heart.set_on(on)
        if getattr(self, "npf", None) is not None:
            self.npf_like.set_on(on)

    def toggle_like(self, t=None):
        t = t or self.current
        if not t:
            return
        on = self.taste.toggle_like(t)
        self._show_heart()
        self.status(("Added to Liked Songs: " if on else "Removed from Liked Songs: ") + t["title"])
        self._lib_render(keep_selection=True)
        if self.side_open:
            self._refresh_queue()

    # ---------- Discord ----------
    def _presence(self):
        """The song changed, paused or jumped: tell the system's controls and Discord."""
        if self.media:
            try:
                if self.current:
                    self.media.show(self.current, self.player.position(),
                                    self.player.duration() or parse_dur(self.current.get("duration")),
                                    not self._is_playing())
                else:
                    self.media.clear()
            except Exception:
                crashlog.log.exception("System media controls stopped working")
                self.media = None
        if not self.settings.get("discord", True) or not self.current:
            return self.presence.clear()
        try:
            self.presence.show(self.current, self.player.position(), self.player.duration(),
                               self.player.paused)
        except Exception:
            pass

    # ---------- Spotify ----------
    def import_spotify(self):
        link = self._ask("Import from Spotify", "Paste a public Spotify playlist or album link:")
        if not link:
            return
        if not spotify.parse_link(link):
            return self.status("That isn't a Spotify playlist or album link")
        self.status("Reading the Spotify playlist\u2026")

        def work():
            info = spotify.fetch(link)
            total, found, missed, seen = len(info["tracks"]), [], [], set()
            for k, song in enumerate(info["tracks"], 1):
                hit = spotify.match(self.ytm, song)
                if hit and hit["id"] not in seen:
                    seen.add(hit["id"])
                    found.append(hit)
                elif not hit:
                    missed.append(song)
                self.events.put((self.status, (f"Importing \u201c{info['name']}\u201d  "
                                               f"{k}/{total}  \u00b7  {len(found)} found",)))
            return info["name"], found, missed, total

        def done(res):
            name, found, missed, total = res
            if not found:
                return self.status("None of those songs were found on YouTube Music")
            name = name.strip() or "Spotify playlist"
            base, n = name, 2
            while name in self.playlists:
                name = f"{base} ({n})"
                n += 1
            self._save_playlist(name, found)
            self.status(f"Imported \u201c{name}\u201d: {len(found)} of {total} songs"
                        + (f", {len(missed)} not found on YouTube Music" if missed else ""))
        self.run_bg(work, done=done)

    # ---------- playlists in a file ----------
    FILE_TYPES = (("Ember playlists", "*.json"), ("All files", "*.*"))

    def export_playlists(self, name=None):
        """Save one playlist, or all of them, to a file Ember can read on any device."""
        lists = {name: self.playlists[name]} if name in self.playlists else dict(self.playlists)
        if not lists:
            return self.status("You have no playlists to export yet")
        safe = "".join(c for c in name or "" if c.isalnum() or c in " -_").strip()
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Export playlists", defaultextension=".json",
            initialfile=f"{safe or 'Ember playlists'}.json", filetypes=self.FILE_TYPES)
        if not path:
            return
        what = f"\u201c{name}\u201d" if name else f"{len(lists)} playlist{'s' if len(lists) != 1 else ''}"
        self.run_bg(playlistfile.write, (path, lists),
                    done=lambda _: self.status(f"Exported {what}"),
                    fail=lambda e: self.status("Couldn't save the file there. Try another folder"))

    def import_playlists(self):
        path = filedialog.askopenfilename(parent=self.root, title="Import playlists",
                                          filetypes=self.FILE_TYPES)
        if path:
            self.run_bg(playlistfile.read, (path,), done=self._import_lists,
                        fail=lambda e: self.status(str(e) if isinstance(e, ValueError)
                                                   else "Couldn't open that file"))

    def _import_lists(self, new):
        self.playlists, added = playlistfile.merge(self.playlists, new)
        if not added:
            return self.status("You already have all of those playlists")
        storage.save_playlists(self.playlists)
        self._lib_render(keep_selection=True)
        self.status(f"Imported {added} playlist{'s' if added != 1 else ''}")

    # ---------- sleep timer ----------
    SLEEP_MINUTES = (15, 30, 45, 60)

    def set_sleep(self, minutes):
        """Pause after so many minutes, at the end of this song ("end"), or never (0)."""
        self.sleep = "end" if minutes == "end" else time.time() + minutes * 60 if minutes else 0
        if self.sleep == "end":
            self._drop_gapless()   # the next song may already be lined up inside mpv
        self.npf_sleep.set_on(bool(self.sleep))
        self.status("Music stops after this song" if self.sleep == "end" else
                    f"Music stops in {minutes} minutes" if self.sleep else "Sleep timer off")

    def _sleep_acts(self):
        acts = [(f"{m} minutes", lambda m=m: self.set_sleep(m)) for m in self.SLEEP_MINUTES]
        acts.append(("End of this song", lambda: self.set_sleep("end")))
        if self.sleep:
            left = "" if self.sleep == "end" else f" ({max(1, round((self.sleep - time.time()) / 60))} min left)"
            acts += [None, (f"Turn off{left}", lambda: self.set_sleep(0))]
        return acts

    def _sleep_check(self):
        """Time's up: pause, whatever the player is doing right now."""
        if not self.sleep or self.sleep == "end" or time.time() < self.sleep:
            return
        self._sleep_done()
        if self._loading or self._play_job:
            self._want_paused = True
            self._set_play("\u25b6")
        elif self.current and not self._ended and not self.player.paused:
            self.toggle()

    def _sleep_done(self):
        self.sleep = 0
        self.npf_sleep.set_on(False)
        self.status("Sleep timer: the music stopped. Good night")

    # ---------- smart offline ----------
    def _auto_offline(self):
        """Every few hours: keep today's Daily Mix and your On repeat songs downloaded."""
        self.root.after(6 * 3600 * 1000, self._auto_offline)
        if self.settings.get("auto_offline"):
            self._auto_offline_once()

    def _auto_offline_once(self):
        if getattr(self, "_offline_busy", False):
            return
        self._offline_busy = True
        cap = int(self.settings.get("offline_cap_mb", 500) or 500) * 1024 * 1024
        saved = dict(self.saved)

        def size(e):
            try:
                return os.path.getsize(e["file"])
            except OSError:
                return 0

        def work():
            want = self.taste.daily_mix()[:30] + \
                [v["track"] for _, v in self.taste._top(self.taste.h["songs"], 20)]
            seen, keep = set(), []
            for t in want:
                if t.get("id") and t["id"] not in seen:
                    seen.add(t["id"])
                    keep.append(t)
            used = sum(size(e) for e in saved.values() if e.get("auto") and e["track"]["id"] in seen)
            got = 0
            for t in keep:
                if t["id"] in saved or t["id"] in self.downloading:
                    continue
                # About 20 KB per second of audio. A song that won't fit is not fetched:
                # it would only be deleted again, and fetched again next time.
                if used + (parse_dur(t.get("duration")) or 240) * 20000 > cap:
                    break
                try:
                    path = self.ytm.download(t["id"], storage.music_dir())
                except Exception:
                    continue
                used += size({"file": path})
                got += 1
                self.events.put((self._auto_saved, (t, path)))
            return seen, got

        def done(res):
            self._offline_busy = False
            seen, got = res
            self._auto_cleanup(seen, cap)
            if got:
                self.status(f"Smart offline: {got} songs ready to play without internet")
        self.run_bg(work, done=done, fail=lambda e: setattr(self, "_offline_busy", False))

    def _auto_saved(self, t, path):
        if t["id"] not in self.saved:
            self.saved[t["id"]] = {"track": dict(t), "file": path, "auto": True,
                                   "added": time.time()}
            storage.save_saved(self.saved)

    def _auto_cleanup(self, keep_ids, cap):
        """Delete auto-downloads that left the mixes, then the oldest, until under the cap.
        Songs you downloaded yourself are never touched."""
        auto = [(k, v) for k, v in self.saved.items() if v.get("auto")]
        auto.sort(key=lambda kv: (kv[0] in keep_ids, kv[1].get("added", 0)))
        total = 0
        for _, v in auto:
            try:
                total += os.path.getsize(v["file"])
            except OSError:
                pass
        for k, v in auto:
            if k in keep_ids and total <= cap:
                continue
            if self.current and self.current["id"] == k:
                continue
            try:
                n = os.path.getsize(v["file"])
                os.remove(v["file"])
            except OSError:
                n = 0
            total -= n
            self.saved.pop(k, None)
        storage.save_saved(self.saved)

    # ---------- album art ----------
    def _load_art(self, t):
        url = t.get("thumb")
        if not url:
            self.art_label.config(image=self.blank_art)
            self._apply_glass(glass.default_backdrop())
            self._npf_art()
            return
        if url in self.art_cache and url in self.art_small and url in self.art_big:
            self.art_label.config(image=self.art_cache[url])
            self._apply_glass(self.art_small[url])
            self._npf_art()
            return

        tries = big_art_urls(t)

        def fetch():
            # The thumb is ~60 px, so the card used to show a tiny, blurry cover.
            # Get the biggest one there is (the full player draws it up to 840 px at
            # 150%), falling back step by step.
            img = None
            for u in tries:
                try:
                    data = urllib.request.urlopen(u, timeout=10).read()
                    im = Image.open(io.BytesIO(data)).convert("RGB")
                except Exception:
                    continue
                if img is None or min(im.size) > min(img.size):
                    img = im
                if min(img.size) >= 600:
                    break
            if img is None:
                raise OSError("cover not available")
            img = coverlib.square(img)   # video thumbs are 4:3 / 16:9 with bars: keep the square
            big = img.copy()
            cap = max(600, px(560))      # the biggest the full player draws it
            big.thumbnail((cap, cap), Image.LANCZOS)
            card = img.copy()
            card.thumbnail((ART, ART))  # resize once, cache the result
            return card, glass.backdrop(img), big  # blur off the UI thread

        def show(res):
            img, small, big = res
            photo = ImageTk.PhotoImage(img)
            # LRU: the big covers are up to 840 px each, so only the last few stay.
            for d, v, cap in ((self.art_cache, photo, 40), (self.art_small, small, 40), (self.art_big, big, 6)):
                d[url] = v
                d.move_to_end(url)
                while len(d) > cap:
                    d.popitem(last=False)
            if self.current is t:
                self.art_label.config(image=photo)
                self._apply_glass(small)
                self._npf_art()
        self.run_bg(fetch, done=show, fail=lambda e: None)

    # ---------- playlists ----------
    def _save_playlist(self, name, tracks):
        """Save (or replace) a playlist. It moves to the end, so "Recent" shows it first."""
        name = name.strip()
        self.playlists.pop(name, None)
        self.playlists[name] = list(tracks)
        storage.save_playlists(self.playlists)
        self._lib_render(keep_selection=True)
        if name in self._offline_names():
            self.root.after(500, lambda: self.download_playlist(name, quiet=True))
        return name

    def _keep_online(self, info, download=False):
        name = info["title"].strip() or "Playlist"
        if name in self.playlists and self.playlists[name] != info["tracks"]:
            base, n = name, 2
            while f"{base} ({n})" in self.playlists:
                n += 1
            name = f"{base} ({n})"
        self._save_playlist(name, info["tracks"])
        self.status(f"Saved \u201c{name}\u201d to your Library ({library.songs(len(info['tracks']))})")
        if download:
            self.download_playlist(name)

    def add_to_playlist(self, tracks=None, name=None):
        """Add songs to a playlist (a new one when no name is given)."""
        if tracks is None:
            i = self.res_list.selected() if self.page == "search" and self.view == "tracks" else None
            tracks = [self.results[i]] if i is not None else []
            if self.view == "playlists" and self.page == "search":
                return self._with_playlist(self._selected_playlist(), self._keep_online)
        if not tracks:
            return
        if name is None:
            name = self._ask("New playlist", "Name your playlist:",
                             tracks[0]["title"] if len(tracks) == 1 else "")
            if not name or not name.strip():
                return
            name = name.strip()
        have = list(self.playlists.get(name, []))
        ids = {x["id"] for x in have}
        new = [t for t in tracks if t["id"] not in ids]
        if not new:
            return self.status(f"Already in {name}")
        # Adding songs keeps the playlist's place: only the songs change.
        self.playlists[name] = have + new
        for t in new:                # a playlist add says "I want this again"
            try:
                self.taste.added(t)
            except Exception:
                pass
        storage.save_playlists(self.playlists)
        if name in self._offline_names():
            self.download_playlist(name, quiet=True)
        self._lib_render(keep_selection=True)
        self.status(f"Added {library.songs(len(new))} to {name}" if len(new) != 1 else f"Added to {name}")

    def save_playlist(self):
        if not self.queue:
            return self.status("Up next is empty")
        name = self._ask("Save Up next", "Save Up next as a playlist called:")
        if name and name.strip():
            name = self._save_playlist(name, self.queue)
            self.status(f"Saved playlist {name}")

    def rename_playlist(self, name):
        new = self._ask("Rename playlist", "New name:", name)
        if not new or not new.strip() or new.strip() == name:
            return
        new = new.strip()
        if new in self.playlists:
            return self.status(f"There's already a playlist called {new}")
        self.playlists = {(new if k == name else k): v for k, v in self.playlists.items()}
        storage.save_playlists(self.playlists)
        if name in self._offline_names():
            self._mark_offline(name, False)
            self._mark_offline(new, True)
        if self.coll and self.coll["key"] == "pl:" + name:
            self.coll["key"] = "pl:" + new
        self._lib_render(keep_selection=True)
        self.status(f"Renamed to {new}")

    def delete_playlist(self, name):
        if not self._confirm("Delete playlist", f"Delete \u201c{name}\u201d?\n\n"
                             "Downloaded songs stay until you remove them."):
            return
        self.playlists.pop(name, None)
        storage.save_playlists(self.playlists)
        self._mark_offline(name, False)
        if self.coll and self.coll["key"] == "pl:" + name and self.page == "collection":
                self.show_library(keep=True)
        else:
            self._lib_render()
        self.status(f"Deleted playlist {name}")

    def remove_from_playlist(self, name, t):
        if name not in self.playlists:
            return
        self.playlists[name] = [x for x in self.playlists[name] if x["id"] != t["id"]]
        storage.save_playlists(self.playlists)
        self._lib_render(keep_selection=True)
        self.status(f"Removed from {name}: {t['title']}")

    # ---------- downloaded playlists ----------
    def _offline_names(self):
        return [n for n in self.settings.get("offline_playlists", []) if n in self.playlists]

    def _mark_offline(self, name, on):
        names = [n for n in self.settings.get("offline_playlists", []) if n != name]
        if on:
            names.append(name)
        self.settings["offline_playlists"] = names
        storage.save_settings(self.settings)

    def download_playlist(self, name, quiet=False):
        """Keep every song of a playlist on this PC, one after another, skipping saved ones."""
        tracks = self.playlists.get(name)
        if tracks is None:
            return
        self._mark_offline(name, True)
        if name in self.pl_jobs:
            return
        todo, seen, kept = [], set(), False
        for t in tracks:
            hit = self.saved.get(t["id"])
            if hit and hit.get("auto"):      # Smart offline got it: now it's kept for good
                hit["auto"] = False
                kept = True
            if t["id"] in seen or t["id"] in self.saved or t["id"] in self.downloading:
                continue
            seen.add(t["id"])
            todo.append(t)
        if kept:
            storage.save_saved(self.saved)
        if not todo:
            if not quiet:
                self.status(f"\u201c{name}\u201d is downloaded")
            return self._lib_render(keep_selection=True)
        if not self.online:
            return self.status(f"You're offline. \u201c{name}\u201d downloads when you're back online")
        self.pl_jobs[name] = True
        for t in todo:
            self.downloading.add(t["id"])
        self.status(f"Downloading {library.songs(len(todo))} from \u201c{name}\u201d\u2026")
        self._lib_render(keep_selection=True)
        folder = storage.music_dir()

        def work():
            failed = 0
            for t in todo:
                try:
                    path = self.ytm.download(t["id"], folder)
                    self.events.put((self._pl_song_saved, (name, t, path)))
                except Exception:
                    failed += 1
                    self.events.put((self.downloading.discard, (t["id"],)))
            return failed

        def done(failed):
            self.pl_jobs.pop(name, None)
            for t in todo:
                self.downloading.discard(t["id"])
            self.status(f"\u201c{name}\u201d is downloaded" if not failed else
                        f"Couldn't download {library.songs(failed)} from \u201c{name}\u201d")
            self._lib_render(keep_selection=True)

        def fail(e):
            self.pl_jobs.pop(name, None)
            self._error(e)
        self.run_bg(work, done=done, fail=fail)

    def _pl_song_saved(self, name, t, path):
        self.downloading.discard(t["id"])
        if t["id"] not in self.saved:
            self.saved[t["id"]] = {"track": dict(t), "file": path, "added": time.time()}
            storage.save_saved(self.saved)
        tracks = self.playlists.get(name, [])
        label, have, total = library.download_state(tracks, self.saved, True, True)
        self.status(f"Downloading \u201c{name}\u201d  {have}/{total}")
        self._lib_render(keep_selection=True)

    def remove_playlist_download(self, name, ask=True):
        if ask and not self._confirm(
                "Remove download", f"Remove the download of \u201c{name}\u201d?\n\n"
                "It stays in your Library, but its songs won't play without internet.", ok="Remove"):
            return
        self._mark_offline(name, False)
        keep = {t["id"] for n in self._offline_names() for t in self.playlists.get(n, [])}
        playing = self.current["id"] if self.current else None
        for t in self.playlists.get(name, []):
            if t["id"] in keep or t["id"] == playing:
                continue
            hit = self.saved.pop(t["id"], None)
            if hit:
                try:
                    os.remove(hit["file"])
                except OSError:
                    pass
        storage.save_saved(self.saved)
        self._lib_render(keep_selection=True)
        self.status(f"Removed the download of {name}")

    def _toggle_playlist_download(self, name):
        label, have, total = library.download_state(
            self.playlists.get(name, []), self.saved, name in self._offline_names(), name in self.pl_jobs)
        if name in self.pl_jobs:
            return self.status(f"Downloading \u201c{name}\u201d  {have}/{total}")
        if label == "Downloaded":
            return self.remove_playlist_download(name)
        self.download_playlist(name)

    def _resume_playlist_downloads(self):
        """Finish playlists that gained songs or were cut off (app closed, offline)."""
        if not self.online:
            return
        for name in self._offline_names():
            if any(t["id"] not in self.saved for t in self.playlists.get(name, [])):
                self.download_playlist(name, quiet=True)


    def show_settings(self):
        if getattr(self, "_settings_win", None) and self._settings_win.winfo_exists():
            self._settings_win.lift()
            return
        p = self.pal
        win = self._settings_win = tk.Toplevel(self.root, bg=p["PANEL"])
        win.title("Ember settings")
        win.transient(self.root)
        win.resizable(False, True)
        sf = ScrollFrame(win, bg=p["PANEL"])
        sf.pack(fill="both", expand=True)
        body = ttk.Frame(sf.inner, style="Panel.TFrame", padding=px(18))
        body.pack(fill="both", expand=True)
        st = self.settings

        def head(text):
            ttk.Label(body, text=text, style="Head.TLabel").pack(anchor="w", pady=px((10, 2)))

        def note(text):
            ttk.Label(body, text=text, style="Dim.TLabel", wraplength=px(380),
                      justify="left").pack(anchor="w", pady=px((0, 4)))

        def check(text, key, then=None, default=False):
            var = tk.BooleanVar(value=bool(st.get(key, default)))

            def flip():
                st[key] = var.get()
                storage.save_settings(st)
                if then:
                    then()
            ttk.Checkbutton(body, text=text, variable=var, command=flip).pack(anchor="w", pady=px(2))
            return var

        head("Appearance")
        tvar = tk.StringVar(value=self.theme)
        for key, name in theme.THEMES:
            ttk.Radiobutton(body, text=name, value=key, variable=tvar,
                            command=lambda k=key: (self.set_theme(k), self._settings_recolor())
                            ).pack(anchor="w", pady=px(2))
        note("Glass tints the panels with the playing song's cover. Both keep every text readable.")

        head("Playback")

        def norm_changed():
            if not st["normalize"]:
                self.player.set_gain(0.0)
            elif self.current:
                self.player.set_gain(self._gain_now(self.current["id"]))
        check("Even out volume between songs (uses YouTube's loudness)", "normalize", norm_changed, default=True)
        check("Gapless playback", "gapless", self._drop_gapless, default=True)
        row = ttk.Frame(body, style="Panel.TFrame")
        row.pack(anchor="w", fill="x", pady=px((4, 0)))
        xf_lbl = ttk.Label(row, style="Panel.TLabel", width=18)
        xf_lbl.pack(side="left")
        xf = tk.DoubleVar(value=float(st.get("crossfade", 0) or 0))

        def set_xf(v):
            n = int(round(float(v) / 100 * 8))
            st["crossfade"] = n
            xf_lbl.config(text=f"Crossfade: {n} s" if n else "Crossfade: off")
            storage.save_settings(st)
        xf.set(float(st.get("crossfade", 0) or 0) / 8 * 100)
        set_xf(xf.get())
        self._xf_slider = NeonSlider(row, xf, ACCENT, TRACK, p["PANEL"], length=200, command=set_xf)
        self._xf_slider.pack(side="left")

        head("Smart offline")
        check("Keep today's Daily Mix and On repeat downloaded", "auto_offline",
              lambda: st["auto_offline"] and self.root.after(500, self._auto_offline_now))
        cap_row = ttk.Frame(body, style="Panel.TFrame")
        cap_row.pack(anchor="w", pady=px((2, 0)))
        ttk.Label(cap_row, text="Use up to", style="Panel.TLabel").pack(side="left")
        cap = tk.StringVar(value=str(st.get("offline_cap_mb", 500)))
        sp = tk.Spinbox(cap_row, from_=100, to=10000, increment=100, width=6, textvariable=cap,
                        bg=p["CARD"], fg=p["FG"], buttonbackground=p["CARD"], insertbackground=p["FG"],
                        highlightthickness=0, relief="flat", font=fonts.ui(10))
        sp.pack(side="left", padx=px(6))
        self._cap_spin = sp
        ttk.Label(cap_row, text="MB. Songs you download yourself never count.",
                  style="Dim.TLabel").pack(side="left")

        def set_cap(*_):
            try:
                st["offline_cap_mb"] = max(50, int(cap.get()))
                storage.save_settings(st)
            except ValueError:
                pass
        cap.trace_add("write", set_cap)

        head("Connections")
        check("Show what I'm listening to on Discord", "discord", self._presence, default=True)
        if not discord_rpc.DISCORD_CLIENT_ID:
            note("Rich Presence needs Ember's Discord app ID, which this build doesn't have yet.")

        conf, info = lastfm.load(), lastfm.status()
        lf_status = ttk.Label(body, style="Dim.TLabel", wraplength=px(380), justify="left")

        def show_status():
            i = lastfm.status()
            lf_status.config(text=(f"Scrobbling as {i['user']}" if i["linked"] and i["on"]
                                   else f"Linked to {i['user']}, paused" if i["linked"]
                                   else "Not linked. Use your own API key from "
                                        "last.fm/api/account/create")
                             + (f"  \u00b7  {i['pending']} waiting to send" if i["pending"] else ""))
        on = tk.BooleanVar(value=info["on"])

        def flip_on():
            lastfm.set_on(on.get())
            self._lfm_on = lastfm.enabled()
            show_status()
        ttk.Checkbutton(body, text="Scrobble to Last.fm", variable=on,
                        command=flip_on).pack(anchor="w", pady=px(2))
        grid = ttk.Frame(body, style="Panel.TFrame")
        grid.pack(anchor="w", pady=px((4, 2)))
        fields = {}
        for r, (key, label, hide, val) in enumerate((
                ("key", "API key", False, conf.get("key", "")),
                ("secret", "Shared secret", True, conf.get("secret", "")),
                ("user", "Username", False, conf.get("user", "")),
                ("password", "Password", True, ""))):
            ttk.Label(grid, text=label, style="Panel.TLabel").grid(row=r, column=0, sticky="w",
                                                                   padx=px((0, 8)), pady=px(2))
            e = ttk.Entry(grid, width=34, show="\u2022" if hide else "")
            e.insert(0, val)
            e.grid(row=r, column=1, sticky="w", pady=px(2))
            fields[key] = e
        btns = ttk.Frame(body, style="Panel.TFrame")
        btns.pack(anchor="w", pady=px((4, 2)))

        def link():
            vals = {k: e.get() for k, e in fields.items()}
            if not all(vals.values()):
                return lf_status.config(text="Fill in all four fields to link Last.fm")
            lf_status.config(text="Linking\u2026")

            def ok(user):
                fields["password"].delete(0, "end")
                on.set(True)
                self._lfm_on = lastfm.enabled()
                show_status()
                self.status(f"Last.fm linked: {user}")
            self.run_bg(lastfm.login, (vals["key"], vals["secret"], vals["user"], vals["password"]),
                        done=ok, fail=lambda e: lf_status.config(text=f"Last.fm: {str(e)[:120]}"))

        def unlink():
            lastfm.logout()
            on.set(False)
            self._lfm_on = False
            show_status()
        ttk.Button(btns, text="Link account", style="Accent.TButton", command=link).pack(side="left")
        ttk.Button(btns, text="Unlink", command=unlink).pack(side="left", padx=px(6))
        lf_status.pack(anchor="w", pady=px((2, 0)))
        show_status()
        note("Only a session key is kept. Your password is sent to Last.fm once and never saved.")

        head("About")
        ttk.Label(body, text=f"Ember {VERSION}  \u00b7  free and open source (GPL-3.0)",
                  style="Panel.TLabel").pack(anchor="w")
        note("Not affiliated with YouTube or Google. Your settings, playlists and history stay "
             "on this computer.")
        about = ttk.Frame(body, style="Panel.TFrame")
        about.pack(anchor="w", pady=px((4, 2)))
        ttk.Button(about, text="Shortcuts", command=self.show_help).pack(side="left")
        ttk.Button(about, text="Report a problem",
                   command=lambda: webbrowser.open(ISSUES)).pack(side="left", padx=px(6))
        ttk.Button(about, text="Open log", command=lambda: self._open_path(
            crashlog.LOG if os.path.exists(crashlog.LOG) else storage.DATA)).pack(side="left")
        ttk.Button(about, text="Data folder", command=lambda: self._open_path(storage.DATA)
                   ).pack(side="left", padx=px((6, 0)))
        ttk.Button(body, text="Done", style="Accent.TButton", command=win.destroy
                   ).pack(anchor="e", pady=px((14, 0)))
        win.bind("<Escape>", lambda e: win.destroy())
        self._settings_sf = sf
        win.update_idletasks()
        w = body.winfo_reqwidth() + px(16)
        h = min(body.winfo_reqheight() + px(4), self.root.winfo_screenheight() - px(140))
        win.geometry(f"{w}x{h}")
        self._center(win, third=True)

    def _settings_recolor(self):
        """The settings window follows a theme switch made inside it."""
        win = getattr(self, "_settings_win", None)
        if not win or not win.winfo_exists():
            return
        p = self.pal
        win.config(bg=p["PANEL"])
        self._settings_sf.recolor(p["PANEL"])
        self._xf_slider.recolor(p["PANEL"], TRACK)
        self._cap_spin.config(bg=p["CARD"], fg=p["FG"], buttonbackground=p["CARD"], insertbackground=p["FG"])


    def _auto_offline_now(self):
        if not getattr(self, "_offline_busy", False):
            self.status("Smart offline: getting your mixes ready\u2026")
            self._auto_offline_once()

    # ---------- window placement ----------
    def _place_window(self, frame=None):
        """Open fully inside the work area of a monitor that exists (not under the
        taskbar, title bar never above the top), centred unless a saved spot is valid."""
        got = winplace.parse(self.settings.get("geometry")) or (px(980), px(600), None, None)
        w, h, x, y = got
        if w < 200 or h < 150:     # a minimised window's size was saved once: start fresh
            w, h, x, y = px(980), px(600), None, None
        works, primary = winplace.monitors(self.root)
        frame = frame or (px(8), px(31))
        w, h, x, y = winplace.place(w, h, x, y, works, primary, frame=frame,
                                    min_size=(px(760), px(480)))
        self.root.geometry(winplace.geometry(w, h, x, y))
        if frame == (px(8), px(31)):
            # Once it's on screen, measure the real border and title bar and fix up.
            self.root.after(200, self._check_placement)

    def _check_placement(self):
        try:
            self.root.update_idletasks()
            if self.root.state() != "normal":
                return
            border = max(0, self.root.winfo_rootx() - self.root.winfo_x())
            title = max(0, self.root.winfo_rooty() - self.root.winfo_y())
            w, h = self.root.winfo_width(), self.root.winfo_height()
            x, y = self.root.winfo_x(), self.root.winfo_y()
            works, primary = winplace.monitors(self.root)
            nw, nh, nx, ny = winplace.place(w, h, x, y, works, primary,
                                            frame=(border, max(title, 1)),
                                            min_size=(px(760), px(480)))
            if (nw, nh, nx, ny) != (w, h, x, y):
                self.root.geometry(winplace.geometry(nw, nh, nx, ny))
        except tk.TclError:
            pass
        finally:
            if self.settings.get("zoomed"):
                try:
                    if os.name == "nt":
                        self.root.state("zoomed")
                    else:
                        self.root.attributes("-zoomed", True)
                except tk.TclError:
                    pass

    def _is_zoomed(self):
        try:
            if self.root.state() == "zoomed":
                return True
            return os.name != "nt" and bool(self.root.attributes("-zoomed"))
        except tk.TclError:
            return False

    # ---------- lifecycle ----------
    def _session(self):
        return dict(volume=int(self.vol_var.get()), shuffle=self.shuffle, repeat=self.repeat,
                    queue=self.queue[-200:])

    def _keep_session(self):
        """Save the queue and volume now and then, so a crash or power cut keeps them."""
        self.root.after(30000, self._keep_session)
        now = self._session()
        if now != self._session_saved:
            self.settings.update(now)
            try:
                storage.save_settings(self.settings)
                self._session_saved = now
            except OSError:
                pass

    def quit(self):
        if getattr(self, "net", None):
            self.net.stop()
        zoomed = self._is_zoomed()
        if not zoomed and not self.fullscreen and self.root.state() == "normal":
            # Only a normal window's spot is worth keeping: a maximised one reports
            # -8,-8 (off the top) and a minimised one a tiny size.
            self.settings["geometry"] = self.root.geometry()
        self.settings.update(self._session(), glass=self.glass_on, theme=self.theme,
                             zoomed=zoomed, scale=dpi.SCALE)
        try:
            storage.save_settings(self.settings)
        finally:
            self.presence.clear()
            if self.media:
                try:
                    self.media.clear()
                except Exception:
                    pass
            self.player.close()
            self.root.destroy()

    def run(self):
        self.root.mainloop()
