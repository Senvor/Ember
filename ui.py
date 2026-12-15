"""Tkinter UI. All network work runs in background threads; results come back
to the Tk thread through a queue polled every 50 ms, so the window never freezes.
"""
import io
import os
import queue
import threading
import tkinter as tk
import urllib.request
import webbrowser
from tkinter import ttk, simpledialog, messagebox

from PIL import Image, ImageTk

import crashlog
import dpi
import mediakeys
import random
import sys
import subprocess
import fonts
from dpi import px
import glass
from widgets import Equalizer, NeonSlider
import storage
import updater
import time
import lyrics
import spotify
import lastfm
import netwatch
import discord_rpc
from player import Player
from taste import Taste
from version import VERSION
from ytm import YTM, art_url

# v1.3.10: surfaces spaced further apart and DIM lighter, so secondary text clears
# WCAG AA (4.5:1) on every panel and card, and cards stand out from the background.
# Layered near-black, like Spotify / YT Music: page, surface, cards, pressed.
BG, PANEL, CARD = "#121212", "#181818", "#1f1f1f"
CARD_HI, PRESSED = "#282828", "#2a2a2a"
# Text: primary white, secondary grey (4.5:1 on every surface), tertiary (3:1).
FG, DIM, FAINT = "#ffffff", "#b3b3b3", "#7a7a7a"
ACCENT = "#ff6a1a"   # Ember orange: primary actions, active state, progress
# Slider tracks and scrollbar thumbs: light enough to read on dark glass
# (at least 3:1 against any panel colour, WCAG AA for controls).
TRACK, THUMB = "#767676", "#6a6a6a"
LYRIC, LYRIC_PAST = "#d6d6d6", "#b3b3b3"
ART = 120
ISSUES = "https://github.com/Senvor/Ember/issues/new/choose"


def fmt(sec):
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


class App:
    def __init__(self):
        if os.name == "nt":  # own taskbar entry, so Windows shows Ember's icon
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Senvor.Ember")
            except Exception:
                pass
        dpi.enable()
        self.root = tk.Tk()
        self.root.title("Ember")
        crashlog.tk_errors(self.root)
        global ART
        ART = px(120) if dpi.init(self.root) else 120
        fonts.load(self.root)
        self._set_icon()
        self.settings = storage.load_settings()
        self.playlists = storage.load_playlists()
        old = self.settings.get("scale", 1.0)
        if old != dpi.SCALE:  # opened on a display with different scaling
            self.settings["geometry"] = dpi.scale_geometry(self.settings["geometry"],
                                                           old, dpi.SCALE)
            self.settings["scale"] = dpi.SCALE
        self.root.geometry(self.settings["geometry"])
        self.root.minsize(px(760), px(480))
        self.root.configure(bg=BG)

        self.ytm = YTM()
        self.taste = Taste(self.ytm)
        self.counted = False  # has the current song been counted as a play
        self.events = queue.Queue()
        self.player = Player(on_end=lambda: self.events.put((self._track_ended, ())),
                             on_error=lambda c: self.events.put((self._play_failed, (c,))),
                             on_advance=lambda: self.events.put((self._advanced, ())))
        self.player.set_volume(self.settings["volume"])
        self.presence = discord_rpc.Presence()
        self.lyr = None            # lyrics of the current song
        self._lyr_line = -1
        self._lyr_for = None
        self._queued = None        # queue index lined up in mpv for gapless play
        self._fade_started = False
        self._listen = 0.0         # seconds of the current song actually heard
        self._last_tick = time.monotonic()
        self._started_at = 0
        self._scrobbled = False
        self._lfm_on = False
        self.np_view = "queue"

        self.results = []
        self.queue = list(self.settings.get("queue", []))
        self.index = -1
        self.current = None
        self.art_cache = {}
        self.seeking = False
        self.saved = storage.load_saved()   # downloaded songs, play offline
        self.online = True                   # kept up to date by netwatch
        self.downloading = set()

        self.shuffle = self.settings.get("shuffle", False)
        self.repeat = self.settings.get("repeat", "off")  # off / all / one
        self.glass_on = self.settings.get("glass", True)
        self._bd_small = glass.default_backdrop()
        self._bd_size = None
        self._bd_job = None
        self.art_small = {}
        self.art_big = {}           # url -> PIL cover (~544 px) for the full-window player
        self._panel = PANEL
        self._style()
        self._build()
        self._apply_glass()
        self.root.bind("<Configure>", self._on_resize)
        self._fit_job = None
        self.root.after(200, self._fit)
        self._keys()
        mediakeys.start(lambda name: self.events.put((self._media_key, (name,))))
        self._refresh_queue()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(50, self._pump)
        self.root.after(500, self._tick)
        self.root.after(1500, self._warm_up)
        self.root.after(4000, lambda: self.run_bg(updater.check, done=self._got_update,
                                                  fail=lambda e: None))
        self.root.after(8000, lambda: self.run_bg(lastfm.flush, fail=lambda e: None))
        self.root.after(60000, self._auto_offline)
        # Internet watch: changes come back through the events queue, onto the Tk thread.
        self._net_banner = None
        self._net_job = None
        self.net = netwatch.NetWatch(lambda up: self.events.put((self._net_changed, (up,))))
        self.root.after(3000, self.net.start)

    def _set_icon(self):
        assets = os.path.join(storage.RES, "assets")
        if os.name == "nt":
            # Only the .ico: it holds every size Windows asks for (16-256 px),
            # so the taskbar never stretches a small one. Adding iconphoto on
            # top would replace it with resized copies and look blurry.
            try:
                self.root.iconbitmap(default=os.path.join(assets, "logo.ico"))
                return
            except Exception:
                pass
        try:
            self._icons = []
            for n in (256, 128, 64, 48, 32, 16):
                p = os.path.join(assets, "icons", f"icon-{n}.png")
                if os.path.exists(p):
                    self._icons.append(ImageTk.PhotoImage(Image.open(p)))
            self.root.iconphoto(True, *self._icons)
        except Exception:
            pass  # missing icon is fine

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
            self.root.after(50, self._pump)

    def _error(self, e):
        msg = str(e).splitlines()[0][:120] if str(e) else e.__class__.__name__
        if "getaddrinfo" in msg or "urlopen" in msg or "Connection" in msg:
            msg = "No internet connection"
            if getattr(self, "net", None):
                self.net.check_now()
        elif "player response" in msg or "Sign in to confirm" in msg:
            msg = "YouTube blocked the stream. Run update.bat to update yt-dlp"
        self.status(msg)

    def status(self, text):
        self.status_var.set(text)

    # ---------- look ----------
    def _style(self, PANEL=PANEL, CARD=CARD, ROW="#1f1f1f", SEL=PRESSED,
               EDGE=PANEL, BG=BG):
        """All widget colours. Called again with glass tints on every song change."""
        s = ttk.Style(self.root)
        if s.theme_use() != "clam":
            s.theme_use("clam")
        self._row, self._edge, self._card = ROW, EDGE if EDGE != PANEL else "#4a4a4a", CARD
        flat = dict(bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL)
        s.configure(".", background=BG, foreground=FG, font=(fonts.UI, 10), borderwidth=0,
                    focuscolor=PANEL)
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("Glass.TFrame", background=PANEL, borderwidth=1, relief="solid",
                    bordercolor=EDGE, lightcolor=EDGE, darkcolor=EDGE)
        s.configure("Card.TFrame", background=CARD)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Panel.TLabel", background=PANEL)
        s.configure("Card.TLabel", background=CARD)
        s.configure("Dim.TLabel", background=PANEL, foreground=DIM)
        s.configure("Time.TLabel", background=PANEL, foreground=DIM, font=fonts.mono(10))
        s.configure("CardDim.TLabel", background=CARD, foreground=DIM)
        s.configure("CardAccent.TLabel", background=CARD, foreground=ACCENT,
                    font=fonts.mono(8))
        s.configure("Title.TLabel", background=CARD, font=fonts.semi(14))
        # a little room under headings so p, g and y never get clipped
        s.configure("Head.TLabel", background=PANEL, foreground=FG,
                    font=fonts.display(15), padding=px((0, 2, 0, 4)))
        s.configure("Logo.TLabel", background=PANEL, foreground=FG,
                    font=fonts.display(16))
        # width=0: buttons as wide as their text. The clam theme's default (-11, at
        # least 11 characters) pushed Settings, Glass and the version off the top bar
        # and "Remove" / "+ Playlist" / "Like" off their rows at the default window size.
        s.configure("TButton", background=CARD_HI, foreground=FG, padding=px((10, 5)), width=0,
                    relief="flat", bordercolor=CARD_HI, lightcolor=CARD_HI, darkcolor=CARD_HI)
        s.map("TButton", background=[("active", "#3a3a3a")],
              lightcolor=[("active", SEL)], darkcolor=[("active", SEL)])
        s.configure("Small.TButton", padding=px((8, 3)), font=(fonts.UI, 9))
        s.configure("SmallOn.TButton", padding=px((8, 3)), font=fonts.semi(9),
                    foreground=ACCENT)
        s.configure("Big.TButton", background=ACCENT, foreground="#000000",
                    font=fonts.semi(11), padding=px((14, 6)),
                    bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT)
        s.map("Big.TButton", background=[("active", "#ff8a3d")],
              lightcolor=[("active", "#ff8a3d")], darkcolor=[("active", "#ff8a3d")])
        s.configure("Accent.TButton", background=ACCENT, foreground="#000000",
                    font=fonts.semi(10), padding=px((12, 5)),
                    bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT)
        s.map("Accent.TButton", background=[("active", "#ff8a3d")],
              lightcolor=[("active", "#ff8a3d")], darkcolor=[("active", "#ff8a3d")])
        # Pill tabs: Search / Daily Mix / New Finds
        # Pill tabs, Spotify style: a filled grey pill, inverted (white, black text) when on.
        pill = CARD_HI
        s.configure("Tab.TButton", background=pill, foreground=FG, padding=px((14, 5)),
                    font=fonts.semi(9), bordercolor=pill, lightcolor=pill, darkcolor=pill)
        s.map("Tab.TButton", background=[("active", "#3a3a3a")], foreground=[("active", FG)],
              lightcolor=[("active", "#3a3a3a")], darkcolor=[("active", "#3a3a3a")])
        s.configure("TabOn.TButton", background="#ffffff", foreground="#000000",
                    padding=px((14, 5)), font=fonts.semi(9),
                    bordercolor="#ffffff", lightcolor="#ffffff", darkcolor="#ffffff")
        s.map("TabOn.TButton", background=[("active", "#e6e6e6")],
              lightcolor=[("active", "#e6e6e6")], darkcolor=[("active", "#e6e6e6")])
        s.configure("TEntry", fieldbackground=CARD, foreground=FG, insertcolor=FG,
                    padding=px(7), bordercolor=CARD, lightcolor=CARD, darkcolor=CARD)
        s.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", CARD)])
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                    foreground=FG, rowheight=px(28), **flat)
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])  # no border
        s.map("Treeview", background=[("selected", SEL)],
              foreground=[("selected", ACCENT)])
        s.configure("Treeview.Heading", background=PANEL, foreground=DIM,
                    relief="flat", font=fonts.semi(9), padding=px((4, 4)), **flat)
        s.map("Treeview.Heading", background=[("active", PANEL)])
        s.configure("Horizontal.TScale", background=ACCENT, troughcolor="#4a4a4a",
                    sliderthickness=px(10), sliderlength=px(10), borderwidth=0,
                    bordercolor="#4a4a4a", lightcolor="#4a4a4a", darkcolor="#4a4a4a",
                    troughrelief="flat")
        s.configure("Vertical.TScrollbar", background=THUMB, troughcolor=PANEL,
                    arrowcolor=PANEL, gripcount=0, arrowsize=8, relief="flat", **flat)
        s.map("Vertical.TScrollbar", background=[("active", "#8a8a8a")])
        s.configure("Heart.TLabel", background=CARD, foreground=ACCENT, font=fonts.semi(16))
        s.configure("HeartOff.TLabel", background=CARD, foreground="#b0b0b0", font=fonts.semi(16))
        s.configure("TCheckbutton", background=PANEL, foreground=FG, font=(fonts.UI, 10),
                    indicatorbackground=CARD, indicatorforeground="#000000",
                    indicatorcolor=CARD, upperbordercolor=TRACK, lowerbordercolor=TRACK)
        s.map("TCheckbutton", background=[("active", PANEL)],
              indicatorcolor=[("selected", ACCENT), ("!selected", CARD)])
        s.configure("Panel.TLabel", background=PANEL, foreground=FG)

    # ---------- glass ----------
    def toggle_glass(self):
        self.glass_on = not self.glass_on
        self.settings["glass"] = self.glass_on
        self._apply_glass()

    def _apply_glass(self, small=None):
        if small is not None:
            self._bd_small = small
        if self.glass_on:
            t = glass.tints(self._bd_small)
            self._style(**t)
            self._panel = t["PANEL"]
            self._bd_size = None
            self._render_backdrop()
        else:
            self._style()
            self._panel = PANEL
            self._bd_photo = None
            self.backdrop.config(image="", bg=BG)
        self._restyle_tables()
        self.glass_btn.config(text="Glass on" if self.glass_on else "Glass off")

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
        """Small windows: squeeze the layout instead of cutting things off
        (the seek bar vanished, the title ran under the heart, Like and Remove
        fell off their rows at the minimum size)."""
        self._fit_job = None
        try:
            bw = self.bar.winfo_width()
            compact = bw < px(900)
            for b in (self.shuffle_btn, self.repeat_btn):
                b.config(width=0 if compact else 10)
            if compact:
                self.vol_lbl.grid_remove()
            else:
                self.vol_lbl.grid()
            # Now playing card: wrap the title in the space it really has.
            cw = self.np_card.winfo_width()
            if cw > 1:
                wrap = max(px(110), cw - ART - px(90))
                self.np_title.config(wraplength=wrap)
                self.np_artist.config(wraplength=wrap)
                self._np_wrap = wrap
                self._set_np_title()
            pl_narrow = self.right_panel.winfo_width() < px(400)
            for b, (full, short) in self.pl_btns.items():
                b.config(text=short if pl_narrow else full)
            # Up next actions: Up/Down go first (drag a song to move it instead).
            narrow = self.right_panel.winfo_width() < px(420)
            for k in ("Up", "Down"):
                if narrow:
                    self.q_btns[k].pack_forget()
                elif not self.q_btns[k].winfo_ismapped():
                    self.q_btns[k].pack(side="right", padx=px((4, 0)), before=self.q_btns["Remove"])
            # Result buttons: flow onto a second row rather than off the edge.
            avail = self.left_panel.winfo_width() - px(24)
            widths = [b.winfo_reqwidth() + px(6) for b in self.res_btns]
            cols, used = 0, 0
            for w in widths:
                if used + w > avail and cols:
                    break
                used += w
                cols += 1
            cols = max(1, cols)
            if cols != self._res_cols:
                self._res_cols = cols
                for i, b in enumerate(self.res_btns):
                    b.grid(row=i // cols, column=i % cols,
                           padx=(0 if i % cols == 0 else px(6), 0), pady=(0, px(4)), sticky="w")
        except (tk.TclError, AttributeError):
            pass

    def _restyle_tables(self):
        for t in (getattr(self, "res_tree", None), getattr(self, "q_tree", None)):
            if t:
                t.tag_configure("odd", background=self._row)
        if hasattr(self, "status_lbl"):
            self.status_lbl.config(bg=self._panel)
            self.seek.recolor(self._panel, TRACK)
            self.vol.recolor(self._panel, TRACK)
            self.eq.config(bg=self._card)
        if hasattr(self, "lyr_text"):
            self.lyr_text.config(bg=self._panel)
        if getattr(self, "npf", None) is not None:
            self._npf_colors()

    def _build(self):
        r = self.root
        # Glass backdrop: one label behind everything, holding the blurred art.
        self.backdrop = tk.Label(r, bd=0, bg=BG)
        self.backdrop.place(x=0, y=0, relwidth=1, relheight=1)
        self.backdrop.lower()
        r.columnconfigure(0, weight=3)
        r.columnconfigure(1, weight=2)
        r.rowconfigure(1, weight=1)

        # Left: search + results
        left = self.left_panel = ttk.Frame(r, style="Glass.TFrame", padding=px(10))
        left.grid(row=1, column=0, sticky="nsew", padx=px((14, 6)), pady=px((10, 6)))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)
        top = ttk.Frame(r, style="Glass.TFrame", padding=px((12, 8)))
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=px(14), pady=px((14, 0)))
        try:
            img = Image.open(os.path.join(storage.RES, "assets", "logo-256.png"))
            self._logo = ImageTk.PhotoImage(img.resize((px(24), px(24)), Image.LANCZOS))
            ttk.Label(top, image=self._logo, style="Panel.TLabel").pack(side="left")
        except Exception:
            pass
        ttk.Label(top, text="Ember", style="Logo.TLabel").pack(side="left", padx=px((6, 16)))
        self.tabs = {}
        self.tab = "search"
        self._mix_req = None
        for key, txt in (("search", "Search"), ("daily", "Daily Mix"), ("new", "New Finds"), ("picks", "Senvor's Picks"),
                         ("saved", "Saved"), ("liked", "Liked")):
            b = ttk.Button(top, text=txt, style="Tab.TButton",
                           command=lambda k=key: self.show_tab(k))
            b.pack(side="left", padx=px((0, 4)))
            self.tabs[key] = b
        self.tabs["search"].config(style="TabOn.TButton")
        self.update_btn = ttk.Button(top, text="", style="Accent.TButton",
                                     command=self.do_update)
        ttk.Button(top, text="Help", style="Tab.TButton",
                   command=self.show_help).pack(side="right")
        ttk.Button(top, text="\u2699", style="Tab.TButton", width=3,
                   command=self.show_settings).pack(side="right", padx=px((0, 4)))
        self.glass_btn = ttk.Button(top, text="Glass", style="Tab.TButton",
                                    command=self.toggle_glass)
        self.glass_btn.pack(side="right", padx=px((0, 8)))
        # Packed last on the right, so on a narrow window it's the version that
        # gives way, not the Glass switch.
        self.ver_lbl = ttk.Label(top, text=f"v{VERSION}", style="Dim.TLabel")
        self.ver_lbl.pack(side="right", padx=px((0, 4)), before=self.glass_btn)

        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(left, textvariable=self.search_var)
        self.search_entry.grid(row=0, column=0, sticky="ew")
        self.search_entry.bind("<Return>", self._enter)
        self._suggest_box(left)
        # Songs or Playlists: what the search box looks for.
        self.search_mode = "songs"
        self.view = "tracks"        # what the results list holds right now
        self.pl_results = []
        self.mode_btn = ttk.Button(left, text="Songs", style="Small.TButton", width=10,
                                   command=self.toggle_search_mode)
        self.mode_btn.grid(row=0, column=1, padx=px((6, 0)))
        self.search_btn = ttk.Button(left, text="Search", style="Accent.TButton",
                                     command=self.search)
        self.search_btn.grid(row=0, column=2, padx=px((6, 0)))
        self.res_head = ttk.Label(left, text="Results", style="Head.TLabel")
        self.res_head.grid(row=1, column=0, sticky="w", pady=px((12, 4)))
        res_frame, self.res_tree = self._tree(left, ("title", "artist", "dur"))
        res_frame.grid(row=2, column=0, columnspan=3, sticky="nsew")
        self.res_tree.bind("<Double-1>", lambda e: self.play_result())
        self.res_tree.bind("<Return>", lambda e: self.play_result())
        btns = ttk.Frame(left, style="Panel.TFrame")
        btns.grid(row=3, column=0, columnspan=3, sticky="w", pady=px((8, 0)))
        self.res_btns_frame, self.res_btns, self._res_cols = btns, [], None
        for i, (txt, sty, cmd) in enumerate([
                ("Play", "Accent.TButton", self.play_result),
                ("Play all", "Small.TButton", self.play_all),
                ("+ Queue", "Small.TButton", self.add_selected),
                ("+ Playlist", "Small.TButton", self.add_to_playlist),
                ("\u2665 Like", "Small.TButton", self.like_selected)]):
            b = ttk.Button(btns, text=txt, style=sty, command=cmd)
            b.grid(row=0, column=i, padx=(0 if i == 0 else px(6), 0), pady=(0, px(4)), sticky="w")
            self.res_btns.append(b)
        # Beside the heading so it never gets cut off on a narrow window.
        self.dl_btn = ttk.Button(left, text="Download", style="Small.TButton",
                                 width=10, command=self.download_selected)
        self.dl_btn.grid(row=1, column=1, columnspan=2, sticky="e", pady=px((12, 4)))

        # Right: now playing + queue
        right = self.right_panel = ttk.Frame(r, style="Glass.TFrame", padding=px(10))
        right.grid(row=1, column=1, sticky="nsew", padx=px((6, 14)), pady=px((10, 6)))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        card = ttk.Frame(right, style="Card.TFrame", padding=px(10))
        card.grid(row=0, column=0, sticky="ew")
        card.columnconfigure(1, weight=1)
        # Blank placeholder so the label is sized in pixels, not characters.
        self.blank_art = tk.PhotoImage(width=ART, height=ART)
        self.art_label = tk.Label(card, bg="#333333", image=self.blank_art, bd=0)
        self.art_label.grid(row=0, column=0, rowspan=3)
        np_row = ttk.Frame(card, style="Card.TFrame")
        np_row.grid(row=0, column=1, sticky="sw", padx=px(12))
        ttk.Label(np_row, text="NOW PLAYING", style="CardAccent.TLabel").pack(side="left")
        self.eq = Equalizer(np_row, ACCENT, CARD)
        self.eq.pack(side="left", padx=px((8, 0)))
        self.np_title = ttk.Label(card, text="Nothing playing", style="Title.TLabel",
                                  wraplength=px(220))
        self.np_title.grid(row=1, column=1, sticky="w", padx=px(12), pady=px((2, 0)))
        self.np_artist = ttk.Label(card, text="Search for a song", style="CardDim.TLabel",
                                   wraplength=px(220))
        self.np_artist.grid(row=2, column=1, sticky="nw", padx=px(12))
        self.heart = ttk.Label(card, text="\u2661", style="HeartOff.TLabel", cursor="hand2")
        self.heart.grid(row=0, column=2, rowspan=3, sticky="e", padx=px((0, 4)))
        self.heart.bind("<Button-1>", lambda e: self.toggle_like())
        card.rowconfigure(0, weight=1)
        card.rowconfigure(2, weight=1)

        # "Up next" and "Lyrics" slide up into the space under Now Playing.
        qhead = ttk.Frame(right, style="Panel.TFrame")
        qhead.grid(row=1, column=0, sticky="ew", pady=px((10, 4)))
        self.view_btns = {}
        for key, txt in (("queue", "Up next"), ("lyrics", "Lyrics")):
            b = ttk.Button(qhead, text=txt, style="Tab.TButton",
                           command=lambda k=key: self.show_np_view(k))
            b.pack(side="left", padx=px((0, 4)))
            self.view_btns[key] = b
        self.q_actions = ttk.Frame(qhead, style="Panel.TFrame")
        self.q_actions.pack(side="right")
        self.q_btns = {}
        for txt, cmd in (("Clear", self.clear_queue), ("Down", lambda: self.move(1)),
                         ("Up", lambda: self.move(-1)), ("Remove", self.remove)):
            b = self.q_btns[txt] = ttk.Button(self.q_actions, text=txt, style="Small.TButton",
                                              command=cmd)
            b.pack(side="right", padx=px((4, 0)))
        self.np_body = ttk.Frame(right, style="Panel.TFrame")
        self.np_body.grid(row=2, column=0, sticky="nsew")
        q_frame, self.q_tree = self._tree(self.np_body, ("title", "artist"))
        self.q_frame = q_frame
        self.q_tree.tag_configure("current", foreground=ACCENT)
        self.q_tree.bind("<Double-1>", lambda e: self.play_queue_item())
        self.q_tree.bind("<Return>", lambda e: self.play_queue_item())
        self.q_tree.bind("<Delete>", lambda e: self.remove())
        # drag a song to move it in the queue
        self.q_tree.bind("<ButtonPress-1>", self._q_press, add="+")
        self.q_tree.bind("<B1-Motion>", self._q_drag, add="+")
        self.q_tree.bind("<ButtonRelease-1>", lambda e: setattr(self, "_q_from", None), add="+")
        self._q_from = None
        self.lyr_frame = tk.Frame(self.np_body, bg=PANEL, bd=0)
        self.lyr_text = tk.Text(self.lyr_frame, bg=PANEL, fg=LYRIC, bd=0, highlightthickness=0,
                                wrap="word", cursor="hand2", font=(fonts.UI, 11),
                                padx=px(6), pady=px(6), spacing1=px(3), spacing3=px(3),
                                selectbackground=PANEL, inactiveselectbackground=PANEL)
        self.lyr_text.tag_configure("cur", foreground=ACCENT, font=fonts.semi(12))
        self.lyr_text.tag_configure("past", foreground=LYRIC_PAST)
        self.lyr_text.tag_configure("note", foreground=DIM, font=(fonts.UI, 9))
        self.lyr_text.pack(fill="both", expand=True)
        self.lyr_text.bind("<Button-1>", self._lyric_click)
        self.lyr_text.config(state="disabled")
        q_frame.place(x=0, rely=0, relwidth=1, relheight=1)
        self.view_btns["queue"].config(style="TabOn.TButton")
        pl = ttk.Frame(right, style="Panel.TFrame")
        pl.grid(row=3, column=0, sticky="w", pady=px((6, 0)))
        b1 = ttk.Button(pl, text="Save queue", command=self.save_playlist)
        b1.pack(side="left")
        b2 = ttk.Button(pl, text="Playlists", command=self.open_playlist)
        b2.pack(side="left", padx=px(6))
        b3 = ttk.Button(pl, text="Import Spotify", command=self.import_spotify)
        b3.pack(side="left")
        self.pl_btns = {b1: ("Save queue", "Save"), b2: ("Playlists", "Playlists"),
                        b3: ("Import Spotify", "Spotify")}

        # Bottom: player bar
        bar = ttk.Frame(r, style="Glass.TFrame", padding=px((10, 8)))
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=px(14), pady=px((6, 14)))
        self.bar = bar
        bar.columnconfigure(6, weight=1)
        ttk.Button(bar, text="|\u25c0", width=3, command=self.prev).grid(row=0, column=0)
        self.play_btn = ttk.Button(bar, text="\u25b6", width=3, style="Big.TButton",
                                   command=self.toggle)
        self.play_btn.grid(row=0, column=1, padx=px(6))
        ttk.Button(bar, text="\u25b6|", width=3, command=self.next).grid(row=0, column=2)
        self.shuffle_btn = ttk.Button(bar, text="Shuffle", style="Small.TButton", width=10,
                                      command=self.toggle_shuffle)
        self.shuffle_btn.grid(row=0, column=3, padx=px((10, 0)))
        self.repeat_btn = ttk.Button(bar, text="Repeat", style="Small.TButton", width=10,
                                     command=self.cycle_repeat)
        self.repeat_btn.grid(row=0, column=4, padx=px((4, 0)))
        self.pos_lbl = ttk.Label(bar, text="0:00", style="Time.TLabel", width=6, anchor="e")
        self.pos_lbl.grid(row=0, column=5, padx=px((12, 6)))
        self.seek_var = tk.DoubleVar()
        self.seek = NeonSlider(bar, self.seek_var, ACCENT, TRACK, PANEL,
                               on_press=lambda: setattr(self, "seeking", True),
                               on_release=self._seek_release)
        self.seek.grid(row=0, column=6, sticky="ew")
        self.dur_lbl = ttk.Label(bar, text="0:00", style="Time.TLabel", width=6)
        self.dur_lbl.grid(row=0, column=7, padx=px((6, 12)))
        self.vol_lbl = ttk.Label(bar, text="VOL", style="Time.TLabel")
        self.vol_lbl.grid(row=0, column=8)
        self.vol_var = tk.DoubleVar(value=self.settings["volume"])
        self.vol = NeonSlider(bar, self.vol_var, ACCENT, TRACK, PANEL, length=110,
                              command=lambda v: self.player.set_volume(v))
        self.vol.grid(row=0, column=9, padx=px(4))
        # Open the full-window player (also: click the cover or title, or drag them up).
        self.expand_btn = ttk.Button(bar, text="\u25b4", width=3, style="Small.TButton",
                                     command=self.toggle_np_full)
        self.expand_btn.grid(row=0, column=10, padx=px((6, 0)))
        # thin neon line along the top of the player bar
        self.neon = tk.Frame(bar, height=1, bg=ACCENT)
        self.neon.place(x=0, y=0, relwidth=1)
        self._mode_buttons()

        self.status_var = tk.StringVar(value="Ready")
        self.status_lbl = tk.Label(bar, textvariable=self.status_var, bg=PANEL, fg=DIM,
                                   anchor="w", font=(fonts.UI, 9))
        self.status_lbl.grid(row=1, column=0, columnspan=11, sticky="ew", pady=px((6, 0)))
        # The now-playing card and the bar's empty space work like a miniplayer:
        # click (or drag up) to expand to the full-window player.
        self.np_card = card
        for w in (self.art_label, self.np_title, self.np_artist, card, bar, self.status_lbl):
            w.bind("<ButtonPress-1>", self._mini_press, add="+")
            w.bind("<B1-Motion>", self._mini_drag, add="+")
            w.bind("<ButtonRelease-1>", self._mini_release, add="+")
        for w in (self.art_label, self.np_title, self.np_artist):
            w.configure(cursor="hand2")
        self._build_np_full()

    def _tree(self, parent, cols):
        frame = ttk.Frame(parent, style="Panel.TFrame")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        t = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        names = {"title": "Title", "artist": "Artist", "dur": "Time"}
        for c in cols:
            t.heading(c, text=names[c], anchor="w")
            t.column(c, anchor="w", width=px(58 if c == "dur" else 160),
                     minwidth=px(58 if c == "dur" else 60), stretch=c != "dur")
        t.tag_configure("odd", background=self._row)
        sb = ttk.Scrollbar(frame, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns", padx=px((4, 0)))
        return frame, t

    def _keys(self):
        r = self.root

        def not_typing(fn):
            def h(e):
                if e.widget is self.search_entry:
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
        r.bind("<F1>", lambda e: self.show_help())
        r.bind("<Escape>", lambda e: self.npf_open and self.close_np_full())
        r.bind("<Control-n>", lambda e: self.toggle_np_full())
        for key, fn in (("<XF86AudioPlay>", self.toggle), ("<XF86AudioNext>", self.next),
                        ("<XF86AudioPrev>", self.prev)):
            try:
                r.bind(key, lambda e, f=fn: f())
            except tk.TclError:
                pass  # this system has no such key
        r.bind("<Control-f>", lambda e: (self.search_entry.focus_set(),
                                         self.search_entry.select_range(0, "end")))

    # ---------- search suggestions ----------
    def _suggest_box(self, parent):
        """A drop-down of YouTube Music suggestions under the search box, filled while typing."""
        self._sugg_after = None
        self.sugg = tk.Listbox(parent, bg=CARD, fg=FG, selectbackground=ACCENT,
                               selectforeground="#000000", activestyle="none",
                               highlightthickness=1, highlightbackground="#4a4a4a",
                               borderwidth=0, relief="flat", font=(fonts.UI, 10), height=0)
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
        self._tab_on("search")
        self.res_head.config(text=f"Results for \u201c{q}\u201d")
        self.status(f"Searching \u201c{q}\u201d\u2026")
        self._mix_req = token = object()
        if self.search_mode == "playlists":
            self.res_head.config(text=f"Playlists for \u201c{q}\u201d")

            def got(lists):
                if self._mix_req is token and self.tab == "search":
                    self._show_playlists(lists)
            return self.run_bg(self.ytm.search_playlists, (q,), done=got)

        def done(tracks):
            if self._mix_req is token and self.tab == "search":
                self._show_results(tracks)
        self.run_bg(self.ytm.search, (q,), done=done)

    def toggle_search_mode(self):
        self.search_mode = "playlists" if self.search_mode == "songs" else "songs"
        self.mode_btn.config(text="Playlists" if self.search_mode == "playlists" else "Songs")
        if self.search_var.get().strip():
            self.search()
        else:
            self.status("Search finds playlists now" if self.search_mode == "playlists"
                        else "Search finds songs now")

    # ---------- online playlists ----------
    def _show_playlists(self, lists):
        self.view = "playlists"
        self.pl_results = lists
        self.results = []
        self.res_tree.delete(*self.res_tree.get_children())
        for i, p in enumerate(lists):
            self.res_tree.insert("", "end", iid=str(i), tags=("odd",) if i % 2 else (),
                                 values=("\u25a4 " + p["title"], p["author"], p["count"]))
        if lists:
            self.res_tree.selection_set("0")
            self.res_tree.focus_set()
        self.status(f"{len(lists)} playlists. Double-click one to open it" if lists
                    else "No playlists found")

    def _selected_playlist(self):
        sel = self.res_tree.selection()
        return self.pl_results[int(sel[0])] if sel and self.view == "playlists" else None

    def _with_playlist(self, then):
        """Fetch the selected online playlist's songs, then call then(info)."""
        p = self._selected_playlist()
        if not p:
            return
        self.status(f"Loading \u201c{p['title']}\u201d\u2026")
        self.run_bg(self.ytm.playlist, (p["id"],), done=then)

    def open_online_playlist(self):
        def done(info):
            if self.tab != "search":
                return
            self.res_head.config(text=f"{info['title']} \u00b7 {info['author']}")
            self._show_results(info["tracks"])
            self.status(f"{len(info['tracks'])} songs. Play all, or + Playlist to keep one")
        self._with_playlist(done)

    def _show_results(self, tracks):
        self.view = "tracks"
        self.results = tracks
        self.res_tree.delete(*self.res_tree.get_children())
        for i, t in enumerate(tracks):
            mark = ("\u2665 " if self.taste.is_liked(t["id"]) else "") + \
                ("\u2713 " if t["id"] in self.saved else "")
            self.res_tree.insert("", "end", iid=str(i), tags=("odd",) if i % 2 else (),
                                 values=(mark + t["title"], t["artist"], t["duration"]))
        if tracks:
            self.res_tree.selection_set("0")
            self.res_tree.focus_set()
        self.status(f"{len(tracks)} songs" if tracks else "No results")

    def _tab_on(self, key):
        self.tab = key
        for k, b in self.tabs.items():
            b.config(style="TabOn.TButton" if k == key else "Tab.TButton")
        self.dl_btn.config(text="Delete" if key == "saved" else "Download")

    def show_tab(self, key):
        if key == "search":
            self._tab_on("search")
            self.search_entry.focus_set()
        elif key == "saved":
            self.show_saved()
        elif key == "liked":
            self.show_liked()
        elif key == "picks":
            self.show_picks()
        else:
            self.show_mix(key)

    def show_picks(self):
        """The creator's hand-picked shelf, read live from picks.json in the repo."""
        self._tab_on("picks")
        self.res_head.config(text="Senvor's Picks")
        self.res_tree.delete(*self.res_tree.get_children())
        self.results = []
        self.status("Loading Senvor's Picks\u2026")
        self._mix_req = token = object()

        def done(res):
            if self._mix_req is not token or self.tab != "picks":
                return
            title, sub, tracks = res
            self.res_head.config(text=f"{title} \u00b7 {sub}" if sub else title)
            self._show_results(tracks)
        self.run_bg(self.ytm.creator_picks, done=done)

    def show_mix(self, kind):
        self._tab_on(kind)
        name = "Daily Mix" if kind == "daily" else "New Finds"
        sub = ("from your plays" if kind == "daily"
               else "artists new to you")
        self.res_head.config(text=f"{name} \u00b7 {sub}")
        self.res_tree.delete(*self.res_tree.get_children())
        self.results = []           # so Play all never plays the old list
        self.status(f"Making your {name}\u2026")
        fn = self.taste.daily_mix if kind == "daily" else self.taste.new_finds
        self._mix_req = token = object()

        def done(tracks):
            if self._mix_req is not token or self.tab != kind:
                return              # user switched tabs while this was loading
            self._show_results(tracks)
            if not tracks:
                # Used to just say "No results", which looked like a bug.
                self.status(f"Couldn't make your {name} right now. Check your internet "
                            "connection and open the tab again")
            elif not self.taste.has_history():
                # The starter mix comes from the UK charts (taste._trending), not India.
                self.status("Popular songs for now. Play some songs and "
                            "your mixes will learn your taste")
        self.run_bg(fn, done=done)

    def play_all(self):
        if self.view == "playlists":
            def go(info):
                if info["tracks"]:
                    self.queue = list(info["tracks"])
                    self.play_index(0)
            return self._with_playlist(go)
        if not self.results:
            return
        self.queue = list(self.results)
        self.play_index(0)

    def _selected_result(self):
        sel = self.res_tree.selection()
        if not sel or self.view != "tracks":
            return None
        return self.results[int(sel[0])]

    # ---------- downloads ----------
    def show_saved(self):
        self._tab_on("saved")
        self.res_head.config(text="Saved \u00b7 offline")
        tracks = [v["track"] for v in self.saved.values()]
        self._show_results(tracks)
        self.status(f"{len(tracks)} saved songs in {storage.music_dir()}" if tracks
                    else "Nothing saved yet. Pick a song and press Download")

    def download_selected(self):
        if self.view == "playlists":
            return self.status("Open the playlist first, then download songs from it")
        t = self._selected_result()
        if not t:
            return
        if self.tab == "saved":
            return self.delete_saved(t)
        tid = t["id"]
        if tid in self.saved:
            if self.saved[tid].get("auto"):  # smart offline got it: now it's yours to keep
                self.saved[tid]["auto"] = False
                storage.save_saved(self.saved)
                return self.status(f"Kept for good: {t['title']}")
            return self.status(f"Already saved: {t['title']}")
        if tid in self.downloading:
            return self.status(f"Already downloading: {t['title']}")
        self.downloading.add(tid)
        self.status(f"Downloading {t['title']}\u2026")
        last = [0]

        def progress(p):  # called on the worker thread
            pct = int(p * 100)
            if pct >= last[0] + 10:
                last[0] = pct
                self.events.put((self.status, (f"Downloading {t['title']}  {pct}%",)))

        def done(path):
            self.downloading.discard(tid)
            self.saved[tid] = {"track": dict(t), "file": path}
            storage.save_saved(self.saved)
            self.status(f"Saved: {t['title']}")
            if self.tab in ("search", "daily", "new"):
                self._show_results(self.results)  # show the tick

        def fail(e):
            self.downloading.discard(tid)
            self._error(e)
        self.run_bg(self.ytm.download, (tid, storage.music_dir(), progress),
                    done=done, fail=fail)

    def delete_saved(self, t):
        if not messagebox.askyesno("Delete download",
                                   f"Delete {t['title']} from this PC?", parent=self.root):
            return
        hit = self.saved.pop(t["id"], None)
        if hit:
            try:
                os.remove(hit["file"])
            except OSError:
                pass
            storage.save_saved(self.saved)
        self.show_saved()
        self.status(f"Deleted: {t['title']}")

    # ---------- queue ----------
    def _refresh_queue(self):
        self._drop_gapless()  # the order may have changed: line up the next song again
        self.q_tree.delete(*self.q_tree.get_children())
        for i, t in enumerate(self.queue):
            mark = "\u25b6 " if i == self.index else ""
            tags = ("odd",) if i % 2 else ()
            if i == self.index:
                tags += ("current",)
            self.q_tree.insert("", "end", iid=str(i), tags=tags,
                               values=(mark + t["title"], t["artist"]))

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

    def add_selected(self):
        if self.view == "playlists":
            def go(info):
                self.queue.extend(info["tracks"])
                self._refresh_queue()
                self.status(f"Queued {len(info['tracks'])} songs from {info['title']}")
            return self._with_playlist(go)
        t = self._selected_result()
        if t:
            self.queue.append(t)
            self._refresh_queue()
            self.status(f"Queued: {t['title']}")

    def play_result(self):
        if self.view == "playlists":
            return self.open_online_playlist()
        t = self._selected_result()
        if not t:
            return
        # Insert right after the current song and play it.
        pos = self.index + 1
        self.queue.insert(pos, t)
        self.play_index(pos)

    def play_queue_item(self):
        sel = self.q_tree.selection()
        if sel:
            self.play_index(int(sel[0]))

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
        self.np_artist.config(text=t["artist"])
        self._npf_texts()
        self._set_play("\u2016")
        self._show_heart()
        self._load_art(t)
        self.lyr, self._lyr_line, self._lyr_for = None, -1, None
        if self.np_view == "lyrics":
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

    def play_index(self, i, retry=False, fade=False):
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
        self.index = i
        t = self.queue[i]
        self._note_skip()
        self._start_track(t)
        self.status(f"Loading {t['title']}\u2026")
        tid = t["id"]
        xf = int(self.settings.get("crossfade", 0) or 0) if fade else 0
        gain = self._gain_now(tid)
        local = self.saved.get(tid)
        if local and os.path.isfile(local["file"]):  # downloaded: no internet needed
            self._retried = True
            self._load(local["file"], None, xf, gain)
            self.status(f"Playing {t['title']}  (saved)")
            self.root.after(5000, lambda: self._prefetch_next(tid))
            return

        def done(hit):
            if self.current and self.current["id"] == tid:
                url, headers = hit
                self._retried = retry
                self._load(url, headers, xf, gain)
                self.status(f"Playing {t['title']}")
                self.root.after(5000, lambda: self._prefetch_next(tid))

        def fail(e):
            if not retry and "403" in str(e):  # expired URL, get a fresh one
                self.ytm._stream_cache.pop(tid, None)
                self.play_index(i, retry=True)
            elif "unavailable" in str(e).lower() or "private" in str(e).lower():
                self.status(f"Unavailable, skipping: {t['title']}")
                self.next()
            else:
                self._error(e)
        self.run_bg(self.ytm.stream_url, (tid, retry), done=done, fail=fail)

    def _advanced(self):
        """mpv went straight into the song we lined up (gapless)."""
        i = self._queued
        self._queued = None
        if i is None or not 0 <= i < len(self.queue):
            return self.next()
        self.counted = True  # the last song finished: never a skip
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
        self.update_info = found
        tag, url = found
        if not url or not updater.can_self_update():
            self.update_btn.config(text=f"Get {tag}")
            self.update_btn.pack(side="right", padx=px((0, 10)))
            return

        def ready(new):
            self.update_file = new
            self.update_btn.config(state="normal", text=f"Restart to update")
            self.update_btn.pack(side="right", padx=px((0, 10)))
            self.status(f"Ember {tag} is ready. Click Restart to update.")
        self.run_bg(updater.download, (url, None), done=ready, fail=lambda e: None)

    def do_update(self):
        tag, url = self.update_info
        new = getattr(self, "update_file", None)
        if not new:
            webbrowser.open(updater.PAGE)
            return
        self.update_btn.config(state="disabled", text="Restarting\u2026")
        updater.install(new)
        self.quit()

    def _play_failed(self, code):
        """mpv couldn't open the stream (usually YouTube refused the URL)."""
        if not self.current:
            return
        if not getattr(self, "_retried", False):
            self.ytm._stream_cache.pop(self.current["id"], None)
            self.status("Stream refused, trying again\u2026")
            self.play_index(self.index, retry=True)
        else:
            self._set_play("\u25b6")
            self.status("YouTube refused the audio stream. Get the newest Ember "
                        "from Releases")

    def _note_skip(self):
        """Leaving a song in its first 15 seconds counts as a skip."""
        t = self.current
        if t and not self.counted:
            try:
                if self.player.position() < 15:
                    self.taste.skipped(t)
            except Exception:
                pass
        self.counted = True

    def toggle(self):
        if self.current is None:
            if self.queue:
                self.play_index(max(self.index, 0))
            return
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
            self.run_bg(self.ytm.related, (self.current["id"],), done=self._autoplay,
                        fail=lambda e: self._autoplay([]))

    def _offline_stop(self):
        """Offline with no saved song left to play: stop and say why."""
        if self.current and not self.player.paused and not self._is_saved(self.current):
            self.player.toggle()
        self._set_play("\u25b6")
        self.status("You're offline and no saved songs are left in the queue")

    # ---------- offline ----------
    HOME_TABS = ("search", "daily", "new", "picks")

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
                self.show_saved()
        elif up and not was:
            self._show_banner("Back online", off=False)
            self.root.after(2500, lambda: self.online and self._hide_banner())
            self.status("Back online")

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

    def _autoplay(self, tracks):
        known = {t["id"] for t in self.queue}
        new = [t for t in tracks if t["id"] not in known]
        if not new:
            self.status("Queue finished")
            self._set_play("\u25b6")
            return
        self.queue.extend(new)
        self.play_index(self.index + 1)

    def _track_ended(self):
        if self.repeat == "one" and self.current:
            self.play_index(self.index)
        else:
            self.next()

    def _media_key(self, name):
        if name == "toggle":
            self.toggle()
        elif name == "next":
            self.next()
        elif name == "prev":
            self.prev()
        elif name == "stop" and self.current and not self.player.paused:
            self.toggle()

    def _nudge_volume(self, d):
        v = max(0, min(100, int(self.vol_var.get()) + d))
        self.vol_var.set(v)
        self.player.set_volume(v)

    def _mode_buttons(self):
        self.shuffle_btn.config(text="Shuffle on" if self.shuffle else "Shuffle",
                                style="SmallOn.TButton" if self.shuffle else "Small.TButton")
        label = {"off": "Repeat", "all": "Repeat all", "one": "Repeat one"}[self.repeat]
        self.repeat_btn.config(text=label, style="Small.TButton" if self.repeat == "off"
                               else "SmallOn.TButton")

    def toggle_shuffle(self):
        """Shuffle mixes up the songs after the current one, so you can see
        what's coming in Up next."""
        self.shuffle = not self.shuffle
        if self.shuffle and self.index + 2 < len(self.queue):
            rest = self.queue[self.index + 1:]
            random.shuffle(rest)
            self.queue[self.index + 1:] = rest
            self._refresh_queue()
        self._mode_buttons()
        self.status("Shuffle on" if self.shuffle else "Shuffle off")

    def cycle_repeat(self):
        self.repeat = {"off": "all", "all": "one", "one": "off"}[self.repeat]
        self._mode_buttons()
        self.status({"off": "Repeat off", "all": "Repeating the queue",
                     "one": "Repeating this song"}[self.repeat])

    # ---------- help ----------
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
        if getattr(self, "_help", None) and self._help.winfo_exists():
            self._help.lift()
            return
        win = self._help = tk.Toplevel(self.root, bg=BG)
        win.title("About Ember")
        win.transient(self.root)
        win.resizable(False, False)
        body = ttk.Frame(win, style="Panel.TFrame", padding=px(18))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Ember", style="Logo.TLabel").pack(anchor="w")
        ttk.Label(body, text=f"Version {VERSION}  \u00b7  free and open source (GPL-3.0)",
                  style="Dim.TLabel").pack(anchor="w", pady=px((2, 12)))
        keys = (("Space", "play / pause"), ("Ctrl + \u2192 / \u2190", "next / previous"),
                ("Ctrl + \u2191 / \u2193", "volume"), ("Ctrl + S", "shuffle"),
                ("Ctrl + R", "repeat"), ("Ctrl + F", "search"),
                ("Media keys", "play / pause, next, previous"))
        grid = tk.Frame(body, bg=self._panel)
        grid.pack(anchor="w")
        for i, (k, what) in enumerate(keys):
            tk.Label(grid, text=k, bg=self._panel, fg=ACCENT, font=fonts.mono(10)
                     ).grid(row=i, column=0, sticky="w", padx=px((0, 14)))
            tk.Label(grid, text=what, bg=self._panel, fg=FG, font=(fonts.UI, 10)
                     ).grid(row=i, column=1, sticky="w")
        ttk.Label(body, text="Your settings, playlists and history stay on this PC.",
                  style="Dim.TLabel").pack(anchor="w", pady=px((12, 10)))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.pack(anchor="w")
        ttk.Button(row, text="Report a problem", style="Accent.TButton",
                   command=lambda: webbrowser.open(ISSUES)).pack(side="left")
        ttk.Button(row, text="Open log", command=lambda: self._open_path(
            crashlog.LOG if os.path.exists(crashlog.LOG) else storage.DATA)
        ).pack(side="left", padx=px(6))
        ttk.Button(row, text="Data folder", command=lambda: self._open_path(storage.DATA)
                   ).pack(side="left")
        ttk.Label(body, text="Not affiliated with YouTube or Google.",
                  style="Dim.TLabel").pack(anchor="w", pady=px((12, 0)))
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def prev(self):
        if self.player.position() > 3 or self.index <= 0:
            self.player.seek(0)
        else:
            self.play_index(self.index - 1)

    def _seek_release(self, e=None):
        dur = self.player.duration()
        if dur:
            self.player.seek(self.seek_var.get() / 100 * dur)
            self._fade_started = False
            self._drop_gapless()
            self.root.after(300, self._presence)
        self.seeking = False

    def _tick(self):
        # Two updates a second keeps CPU near zero (four while lyrics are open).
        now = time.monotonic()
        step, self._last_tick = now - self._last_tick, now
        try:
            pos, dur = self.player.position(), self.player.duration()
            playing = bool(self.current) and bool(pos) and not self.player.paused
            self.eq.step(playing)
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
            if self.lyr and self.np_view == "lyrics":
                self._lyrics_follow(pos)
        except Exception:
            pass
        self.root.after(250 if self.np_view == "lyrics" else 500, self._tick)

    def _set_np_title(self):
        """At most two lines in the card: a long title used to grow the card
        until the Up next list had no room left."""
        t = self.current
        if not t:
            return
        title = t["title"]
        wrap = getattr(self, "_np_wrap", px(220))
        limit = max(12, int(wrap / px(11)) * 2)
        if len(title) > limit:
            title = title[:limit - 1].rstrip() + "\u2026"
        self.np_title.config(text=title)

    # ---------- full-window Now Playing ----------
    def _set_play(self, text):
        self.play_btn.config(text=text)
        if getattr(self, "npf", None) is not None:
            self.npf_play.config(text=text)

    def _build_np_full(self):
        """A big cover with title and controls that slides up over the window
        (like the phone's full-screen player) and slides back down to close."""
        f = self.npf = tk.Frame(self.root, bd=0, highlightthickness=0)
        self.npf_open = False
        self.npf_off = 0.0       # current slide offset in px (0 = fully open)
        self._npf_job = None
        self._npf_drag = None
        self._npf_photo = None
        self._npf_size = 0
        head = tk.Frame(f, bd=0)
        head.pack(fill="x", padx=px(16), pady=px((12, 0)))
        self.npf_head = head
        ttk.Button(head, text="\u2304  Close", style="Tab.TButton",
                   command=self.close_np_full).pack(side="left")
        self.npf_label = tk.Label(head, text="NOW PLAYING", font=fonts.mono(9))
        self.npf_label.pack(side="left", expand=True)
        self.npf_hint = tk.Label(head, text="Esc  \u00b7  drag down to close",
                                 font=(fonts.UI, 9))
        self.npf_hint.pack(side="right")
        self.npf_cover = tk.Label(f, bd=0, cursor="fleur")
        self.npf_cover.pack(pady=px((10, 12)), expand=True)
        self.npf_title = tk.Label(f, text="", font=fonts.semi(18), wraplength=px(560),
                                  justify="center")
        self.npf_title.pack(padx=px(24))
        self.npf_artist = tk.Label(f, text="", font=(fonts.UI, 12), wraplength=px(560),
                                   justify="center")
        self.npf_artist.pack(padx=px(24), pady=px((2, 8)))
        self.npf_time = tk.Label(f, text="0:00  /  0:00", font=fonts.mono(10))
        self.npf_time.pack()
        ctl = tk.Frame(f, bd=0)
        ctl.pack(pady=px((8, 18)))
        self.npf_ctl = ctl
        ttk.Button(ctl, text="|\u25c0", width=4, command=self.prev).pack(side="left")
        self.npf_play = ttk.Button(ctl, text=self.play_btn.cget("text"), width=4,
                                   style="Big.TButton", command=self.toggle)
        self.npf_play.pack(side="left", padx=px(8))
        ttk.Button(ctl, text="\u25b6|", width=4, command=self.next).pack(side="left")
        self.npf_like = ttk.Button(ctl, text="\u2661 Like", style="Small.TButton",
                                   command=self.toggle_like)
        self.npf_like.pack(side="left", padx=px((14, 0)))
        # Drag the header or the cover down to close; it follows the mouse.
        for w in (head, self.npf_label, self.npf_hint, self.npf_cover, f):
            w.bind("<ButtonPress-1>", self._npf_press, add="+")
            w.bind("<B1-Motion>", self._npf_motion, add="+")
            w.bind("<ButtonRelease-1>", self._npf_release, add="+")
        f.bind("<Configure>", lambda e: self._npf_art(), add="+")
        self._npf_colors()

    def _npf_colors(self):
        bg = self._panel
        for w in (self.npf, self.npf_head, self.npf_ctl, self.npf_cover):
            w.config(bg=bg)
        self.npf_label.config(bg=bg, fg=ACCENT)
        self.npf_hint.config(bg=bg, fg=DIM)
        self.npf_title.config(bg=bg, fg=FG)
        self.npf_artist.config(bg=bg, fg=LYRIC)   # lighter than DIM: readable on tinted glass
        self.npf_time.config(bg=bg, fg=LYRIC)

    def _npf_texts(self):
        t = self.current
        self.npf_title.config(text=t["title"] if t else "Nothing playing")
        self.npf_artist.config(text=t["artist"] if t else "")

    def _npf_art(self):
        """Fit the big cover to the window; only rebuilt when its size changes."""
        if getattr(self, "npf", None) is None:
            return
        h = self.root.winfo_height() - self._npf_bar_h()
        w = self.root.winfo_width()
        size = int(max(px(120), min(w * 0.55, h - px(260), 560)))
        url = (self.current or {}).get("thumb")
        img = self.art_big.get(url) if url else None
        key = (url, size)
        if key == getattr(self, "_npf_key", None):
            return
        self._npf_key = key
        if img is None:
            self._npf_photo = tk.PhotoImage(width=size, height=size)
            self.npf_cover.config(image=self._npf_photo, bg="#333333")
            return
        self._npf_photo = ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))
        self.npf_cover.config(image=self._npf_photo, bg=self._panel)
        self.npf_title.config(wraplength=max(px(240), w - px(80)))
        self.npf_artist.config(wraplength=max(px(240), w - px(80)))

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

    def open_np_full(self):
        if not self.current:
            return self.status("Play something first, then open the player")
        if self.npf_open and not self._npf_job:
            return
        if not self.npf_open:
            self.npf_open = True
            self._npf_texts()
            self._npf_key = None
            self._npf_art()
            self._show_heart()
            self.npf_play.config(text=self.play_btn.cget("text"))
            self._npf_place(self._npf_closed_off())
            self.expand_btn.config(text="\u25be")
        self._npf_animate(0)

    def close_np_full(self):
        if not self.npf_open:
            return

        def gone():
            self.npf.place_forget()
            self.npf_open = False
            self.expand_btn.config(text="\u25b4")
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
                self.npf_open = True
                self._npf_texts()
                self._npf_key = None
                self._npf_art()
                self._show_heart()
                self.npf_play.config(text=self.play_btn.cget("text"))
                self.expand_btn.config(text="\u25be")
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
        elif e.widget in (self.art_label, self.np_title, self.np_artist, self.np_card):
            self.open_np_full()
        elif e.widget in (self.bar, self.status_lbl) and abs(y0 - e.y_root) < px(4):
            self.open_np_full()

    # ---------- now playing: up next / lyrics ----------
    NP_VIEW_MS = 300

    def show_np_view(self, key):
        """Slide "Up next" or "Lyrics" up into the space under Now Playing."""
        if key == self.np_view:
            return
        self.np_view = key
        for k, b in self.view_btns.items():
            b.config(style="TabOn.TButton" if k == key else "Tab.TButton")
        show = self.q_frame if key == "queue" else self.lyr_frame
        hide = self.lyr_frame if key == "queue" else self.q_frame
        if key == "queue":
            self.q_actions.pack(side="right")
        else:
            self.q_actions.pack_forget()
            if self.current and self._lyr_for != self.current["id"]:
                self._fetch_lyrics()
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
            # Time-based, critically-damped ease (the same feel as the phone's spring),
            # so it eases all the way in on a slow PC instead of popping in five steps.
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

    def _lyr_set(self, parts):
        t = self.lyr_text
        t.config(state="normal")
        t.delete("1.0", "end")
        for text, tag in parts:
            t.insert("end", text, tag)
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
            self._lyr_set(parts + [("\n" + note, "note")])
            self._lyr_line = -1
        self.run_bg(lyrics.get, (dict(t), self.ytm), done=done,
                    fail=lambda e: self._lyr_set([("Couldn't load lyrics.", "note")]))

    def _lyrics_follow(self, pos):
        if not self.lyr.get("synced"):
            return
        i = lyrics.line_at(self.lyr["lines"], pos + 0.25)
        if i == self._lyr_line:
            return
        t = self.lyr_text
        t.tag_remove("cur", "1.0", "end")
        t.tag_remove("past", "1.0", "end")
        if i > 0:
            t.tag_add("past", "1.0", f"{i + 1}.0")
        if i >= 0:
            t.tag_add("cur", f"{i + 1}.0", f"{i + 1}.end")
            self._lyrics_scroll(i)
        self._lyr_line = i

    def _lyrics_scroll(self, i):
        """Keep the sung line a little above the middle."""
        n = max(len(self.lyr["lines"]) if self.lyr else 1, 1)
        try:
            first, last = self.lyr_text.yview()
            shown = max(last - first, 0.05)
        except tk.TclError:
            shown = 0.3
        self.lyr_text.yview_moveto(max(0.0, (i + 0.5) / (n + 2) - shown * 0.4))

    def _lyric_click(self, e):
        """Tap a synced line to jump there."""
        if not self.lyr or not self.lyr.get("synced"):
            return
        line = int(self.lyr_text.index(f"@{e.x},{e.y}").split(".")[0]) - 1
        if 0 <= line < len(self.lyr["lines"]):
            self.player.seek(self.lyr["lines"][line][0])
            self._fade_started = False
            self._drop_gapless()
            self._lyr_line = -2  # force a redraw on the next tick

    # ---------- likes ----------
    def _show_heart(self):
        on = bool(self.current) and self.taste.is_liked(self.current["id"])
        self.heart.config(text="\u2665" if on else "\u2661",
                          style="Heart.TLabel" if on else "HeartOff.TLabel")
        if getattr(self, "npf", None) is not None:
            self.npf_like.config(text="\u2665 Liked" if on else "\u2661 Like",
                                 style="SmallOn.TButton" if on else "Small.TButton")

    def toggle_like(self, t=None):
        t = t or self.current
        if not t:
            return
        on = self.taste.toggle_like(t)
        self._show_heart()
        self.status(("Added to Liked Songs: " if on else "Removed from Liked Songs: ") + t["title"])
        if self.tab == "liked":
            self.show_liked()
        elif self.view == "tracks" and self.results:
            sel = self.res_tree.selection()
            self._show_results(self.results)
            if sel:
                self.res_tree.selection_set(sel)

    def like_selected(self):
        t = self._selected_result()
        if t:
            self.toggle_like(t)

    def show_liked(self):
        self._tab_on("liked")
        self.res_head.config(text="Liked Songs")
        tracks = self.taste.liked()
        self._show_results(tracks)
        self.status(f"{len(tracks)} liked songs" if tracks
                    else "No liked songs yet. Press \u2661 next to a playing song")

    # ---------- Discord ----------
    def _presence(self):
        if not self.settings.get("discord", True) or not self.current:
            return self.presence.clear()
        try:
            self.presence.show(self.current, self.player.position(), self.player.duration(),
                               self.player.paused)
        except Exception:
            pass

    # ---------- Spotify ----------
    def import_spotify(self):
        link = simpledialog.askstring(
            "Import from Spotify", "Paste a public Spotify playlist or album link:",
            parent=self.root)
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
            self.playlists[name] = found
            storage.save_playlists(self.playlists)
            self.status(f"Imported \u201c{name}\u201d: {len(found)} of {total} songs"
                        + (f", {len(missed)} not found on YouTube Music" if missed else ""))
        self.run_bg(work, done=done)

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
                if used >= cap:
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
        if url in self.art_cache:
            self.art_label.config(image=self.art_cache[url])
            self._apply_glass(self.art_small[url])
            self._npf_art()
            return

        big_url = art_url(t)

        def fetch():
            # The thumb is ~60 px, so the card used to show a tiny, blurry cover.
            # Get a big one (also used by the full-window player), falling back.
            img = None
            for u in (big_url, url):
                try:
                    data = urllib.request.urlopen(u, timeout=10).read()
                    img = Image.open(io.BytesIO(data)).convert("RGB")
                    break
                except Exception:
                    continue
            if img is None:
                raise OSError("cover not available")
            big = img.copy()
            big.thumbnail((544, 544))
            card = img.copy()
            card.thumbnail((ART, ART))  # resize once, cache the result
            return card, glass.backdrop(img), big  # blur off the UI thread

        def show(res):
            img, small, big = res
            photo = ImageTk.PhotoImage(img)
            if len(self.art_cache) > 50:
                self.art_cache.clear()
                self.art_small.clear()
                self.art_big.clear()
            self.art_cache[url] = photo
            self.art_small[url] = small
            self.art_big[url] = big
            if self.current is t:
                self.art_label.config(image=photo)
                self._apply_glass(small)
                self._npf_art()
        self.run_bg(fetch, done=show, fail=lambda e: None)

    # ---------- playlists ----------
    def add_to_playlist(self):
        if self.view == "playlists":
            def keep(info):
                name = info["title"].strip() or "Playlist"
                self.playlists[name] = list(info["tracks"])
                storage.save_playlists(self.playlists)
                self.status(f"Saved \u201c{name}\u201d to your playlists ({len(info['tracks'])} songs)")
            return self._with_playlist(keep)
        t = self._selected_result()
        if not t:
            return
        name = simpledialog.askstring("Add to playlist", "Playlist name:", parent=self.root)
        if name:
            self.playlists.setdefault(name.strip(), []).append(t)
            storage.save_playlists(self.playlists)
            self.status(f"Added to {name}")

    def save_playlist(self):
        if not self.queue:
            return
        name = simpledialog.askstring("Save playlist", "Playlist name:", parent=self.root)
        if name:
            self.playlists[name.strip()] = list(self.queue)
            storage.save_playlists(self.playlists)
            self.status(f"Saved playlist {name}")

    def open_playlist(self):
        if not self.playlists:
            messagebox.showinfo("Playlists", "No playlists yet.", parent=self.root)
            return
        win = tk.Toplevel(self.root, bg=PANEL)
        win.title("Playlists")
        win.geometry(f"{px(280)}x{px(320)}")
        lb = tk.Listbox(win, bg=PANEL, fg=FG, selectbackground="#383838",
                        selectforeground=ACCENT, borderwidth=0, highlightthickness=0,
                        font=(fonts.UI, 10))
        for n in self.playlists:
            lb.insert("end", f"{n}  ({len(self.playlists[n])})")
        lb.pack(fill="both", expand=True, padx=px(8), pady=px(8))
        names = list(self.playlists)

        def load(play):
            sel = lb.curselection()
            if not sel:
                return
            self.queue = list(self.playlists[names[sel[0]]])
            self.index = -1
            self._refresh_queue()
            win.destroy()
            if play:
                self.play_index(0)

        def delete():
            sel = lb.curselection()
            if sel:
                del self.playlists[names[sel[0]]]
                storage.save_playlists(self.playlists)
                win.destroy()
        row = ttk.Frame(win, style="Panel.TFrame")
        row.pack(pady=px((0, 8)))
        ttk.Button(row, text="Play", command=lambda: load(True)).pack(side="left")
        ttk.Button(row, text="Load", command=lambda: load(False)).pack(side="left", padx=px(4))
        ttk.Button(row, text="Delete", command=delete).pack(side="left")
        lb.bind("<Double-1>", lambda e: load(True))

    # ---------- settings ----------
    def show_settings(self):
        if getattr(self, "_settings_win", None) and self._settings_win.winfo_exists():
            self._settings_win.lift()
            return
        win = self._settings_win = tk.Toplevel(self.root, bg=PANEL)
        win.title("Ember settings")
        win.transient(self.root)
        win.resizable(False, False)
        body = ttk.Frame(win, style="Panel.TFrame", padding=px(16))
        body.pack(fill="both", expand=True)
        st = self.settings

        def head(text):
            ttk.Label(body, text=text, style="Head.TLabel").pack(anchor="w", pady=px((10, 2)))

        def note(text):
            ttk.Label(body, text=text, style="Dim.TLabel", wraplength=px(380),
                      justify="left").pack(anchor="w", pady=px((0, 4)))

        def check(text, key, then=None):
            var = tk.BooleanVar(value=bool(st.get(key)))

            def flip():
                st[key] = var.get()
                storage.save_settings(st)
                if then:
                    then()
            ttk.Checkbutton(body, text=text, variable=var, command=flip).pack(anchor="w", pady=px(2))
            return var

        head("Playback")

        def norm_changed():
            if not st["normalize"]:
                self.player.set_gain(0.0)
            elif self.current:
                self.player.set_gain(self._gain_now(self.current["id"]))
        check("Even out volume between songs (uses YouTube's loudness)", "normalize", norm_changed)
        check("Gapless playback", "gapless", self._drop_gapless)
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
        NeonSlider(row, xf, ACCENT, TRACK, PANEL, length=200, command=set_xf).pack(side="left")

        head("Smart offline")
        check("Keep today's Daily Mix and On repeat downloaded", "auto_offline",
              lambda: st["auto_offline"] and self.root.after(500, self._auto_offline_now))
        cap_row = ttk.Frame(body, style="Panel.TFrame")
        cap_row.pack(anchor="w", pady=px((2, 0)))
        ttk.Label(cap_row, text="Use up to", style="Panel.TLabel").pack(side="left")
        cap = tk.StringVar(value=str(st.get("offline_cap_mb", 500)))
        sp = tk.Spinbox(cap_row, from_=100, to=10000, increment=100, width=6, textvariable=cap,
                        bg=CARD, fg=FG, buttonbackground=CARD, insertbackground=FG,
                        highlightthickness=0, relief="flat", font=(fonts.UI, 10))
        sp.pack(side="left", padx=px(6))
        ttk.Label(cap_row, text="MB. Songs you download yourself never count.",
                  style="Dim.TLabel").pack(side="left")

        def set_cap(*_):
            try:
                st["offline_cap_mb"] = max(50, int(cap.get()))
                storage.save_settings(st)
            except ValueError:
                pass
        cap.trace_add("write", set_cap)

        head("Discord")
        check("Show what I'm listening to on Discord", "discord", self._presence)
        if not discord_rpc.DISCORD_CLIENT_ID:
            note("Rich Presence needs Ember's Discord app ID, which this build doesn't have yet.")

        head("Last.fm")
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
        ttk.Button(body, text="Done", command=win.destroy).pack(anchor="e", pady=px((10, 0)))
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - win.winfo_height()) // 3)
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _auto_offline_now(self):
        if not getattr(self, "_offline_busy", False):
            self.status("Smart offline: getting your mixes ready\u2026")
            self._auto_offline_once()

    # ---------- lifecycle ----------
    def quit(self):
        if getattr(self, "net", None):
            self.net.stop()
        self.settings.update(volume=int(self.vol_var.get()), glass=self.glass_on,
                             geometry=self.root.geometry(), scale=dpi.SCALE,
                             shuffle=self.shuffle, repeat=self.repeat,
                             queue=self.queue[-200:])
        try:
            storage.save_settings(self.settings)
        finally:
            self.presence.clear()
            self.player.close()
            self.root.destroy()

    def run(self):
        self.root.mainloop()
