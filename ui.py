"""Tkinter UI. All network work runs in background threads; results come back
to the Tk thread through a queue polled every 50 ms, so the window never freezes.

v1.3.12: arranged like the Android app. Three places (Home, Search, Library) in a
clean top bar; Home merges Daily Mix, Senvor's Picks, New Finds and the other
shelves; actions live in right-click and ⋯ menus (double-click plays); the
player bar is the miniplayer, and Up next / Lyrics open in a side panel only
when you ask for them. Buttons are icons with tooltips, never icon + word.

App is put together from one class per area, each in its own ui_*.py file.
"""
import gc
import os
import queue
import sys
import threading
import time
import tkinter as tk
from collections import OrderedDict
from tkinter import ttk

from PIL import Image, ImageTk

import covers as coverlib
import crashlog
import discord_rpc
import dpi
import fonts
import glass
import lastfm
import mediacontrols
import mediakeys
import netwatch
import storage
import theme
import updater
from dpi import px
from player import Player
from taste import Taste
from ui_base import APP_ID, BG, MAC, PANEL
from ui_library import LibraryMixin
from ui_look import LookMixin
from ui_pages import PagesMixin
from ui_playback import PlaybackMixin
from ui_player import PlayerMixin
from ui_settings import SettingsMixin
from widgets import Bubble, Corners, IconButton, Switch
from ytm import YTM


class App(LookMixin, PagesMixin, LibraryMixin, PlayerMixin, PlaybackMixin, SettingsMixin):
    def __init__(self):
        gc.disable()        # from here on _collect() does it, on this thread only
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
        self.art_px = px(56) if dpi.init(self.root) else 56   # cover in the player bar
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
        self._dark_title(self.root)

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
        self._finding = None       # the request whose song ended while Auto play looks for more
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
        self._presence()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(50, self._pump)
        self.root.after(500, self._tick)
        self._collected = 0
        self.root.after(5000, self._collect)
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

    def _collect(self):
        """Python's garbage collector, run here instead of wherever it happens to start.
        On a cover-loading thread it could delete one of Tk's pictures; that waits for this
        thread, which may be waiting for that one's lock: Ember froze for good."""
        self.root.after(5000, self._collect)
        self._collected += 1
        gc.collect(2 if self._collected % 60 == 0 else 1)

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
        t.say(text, p["CARD_HI"], p["FG"], p["PANEL"], max(px(240), self.page_host.winfo_width() - px(80)))
        t.place(in_=self.page_host, relx=0.5, rely=1.0, y=-px(14), anchor="s")
        t.lift()
        if self._toast_job:
            self.root.after_cancel(self._toast_job)
        self._toast_job = self.root.after(3800 if len(text) < 60 else 6000, t.place_forget)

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
        host = self.page_host = ttk.Frame(r, style="Glass.TFrame", padding=1)     # 1: its rim shows
        host.grid(row=1, column=0, sticky="nsew", padx=px((14, 14)), pady=px((10, 6)))
        host.columnconfigure(0, weight=1)
        host.rowconfigure(0, weight=1)
        self.toast = Bubble(r, font=fonts.ui(10))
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
        self.corners = [Corners(w, px(12)) for w in (top, host, self.side, self.bar)]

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
        self._page_at = time.monotonic()
        self.toast.place_forget()
        if key != "search" and self.root.focus_get() is self.search_entry:
            self.root.focus_set()       # or Space would still type into the hidden box
        self._round_panels()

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

    # ---------- keys ----------
    def _keys(self):
        r = self.root

        def not_typing(fn):
            def h(e):
                if isinstance(e.widget, (tk.Entry, ttk.Entry, tk.Text, tk.Spinbox)) \
                        and e.widget is not getattr(self, "lyr_text", None):
                    return
                if isinstance(e.widget, (ttk.Button, Switch)):
                    return              # reached with Tab: Space presses it
                fn()
                return "break"
            return h
        # A click on a button leaves the keyboard with the window, so Space still plays / pauses.
        r.bind_class("TButton", "<Button-1>",
                     "%W instate !disabled { focus [winfo toplevel %W]; %W state pressed }")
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
        for k in "srltqnf":     # Tk reads Ctrl+S with Caps Lock on as another shortcut
            r.bind(f"<Control-{k.upper()}>", r.bind(f"<Control-{k}>"))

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
