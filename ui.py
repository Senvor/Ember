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
from player import Player
from taste import Taste
from version import VERSION
from ytm import YTM

BG, PANEL, CARD = "#121212", "#1b1b1b", "#242424"
FG, DIM, ACCENT = "#eaeaea", "#9a9a9a", "#ff6a1a"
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
                             on_error=lambda c: self.events.put((self._play_failed, (c,))))
        self.player.set_volume(self.settings["volume"])

        self.results = []
        self.queue = list(self.settings.get("queue", []))
        self.index = -1
        self.current = None
        self.art_cache = {}
        self.seeking = False
        self.saved = storage.load_saved()   # downloaded songs, play offline
        self.downloading = set()

        self.shuffle = self.settings.get("shuffle", False)
        self.repeat = self.settings.get("repeat", "off")  # off / all / one
        self.glass_on = self.settings.get("glass", True)
        self._bd_small = glass.default_backdrop()
        self._bd_size = None
        self._bd_job = None
        self.art_small = {}
        self._panel = PANEL
        self._style()
        self._build()
        self._apply_glass()
        self.root.bind("<Configure>", self._on_resize)
        self._keys()
        mediakeys.start(lambda name: self.events.put((self._media_key, (name,))))
        self._refresh_queue()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(50, self._pump)
        self.root.after(500, self._tick)
        self.root.after(1500, self._warm_up)
        self.root.after(4000, lambda: self.run_bg(updater.check, done=self._got_update,
                                                  fail=lambda e: None))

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
        try:
            while True:
                fn, args = self.events.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(50, self._pump)

    def _error(self, e):
        msg = str(e).splitlines()[0][:120] if str(e) else e.__class__.__name__
        if "getaddrinfo" in msg or "urlopen" in msg or "Connection" in msg:
            msg = "No internet connection"
        elif "player response" in msg or "Sign in to confirm" in msg:
            msg = "YouTube blocked the stream. Run update.bat to update yt-dlp"
        self.status(msg)

    def status(self, text):
        self.status_var.set(text)

    # ---------- look ----------
    def _style(self, PANEL=PANEL, CARD=CARD, ROW="#1f1f1f", SEL="#2a2a2a",
               EDGE=PANEL, BG=BG):
        """All widget colours. Called again with glass tints on every song change."""
        s = ttk.Style(self.root)
        if s.theme_use() != "clam":
            s.theme_use("clam")
        self._row, self._edge, self._card = ROW, EDGE if EDGE != PANEL else "#3a3a3a", CARD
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
                    font=fonts.display(12), padding=px((0, 1, 0, 3)))
        s.configure("Logo.TLabel", background=PANEL, foreground=FG,
                    font=fonts.display(16))
        s.configure("TButton", background=CARD, foreground=FG, padding=px((10, 5)),
                    relief="flat", bordercolor=CARD, lightcolor=CARD, darkcolor=CARD)
        s.map("TButton", background=[("active", SEL)],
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
        s.configure("Tab.TButton", background=PANEL, foreground=DIM, padding=px((12, 4)),
                    font=fonts.semi(9), **flat)
        s.map("Tab.TButton", background=[("active", CARD)], foreground=[("active", FG)],
              lightcolor=[("active", CARD)], darkcolor=[("active", CARD)])
        s.configure("TabOn.TButton", background=ACCENT, foreground="#000000",
                    padding=px((12, 4)), font=fonts.semi(9),
                    bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT)
        s.map("TabOn.TButton", background=[("active", "#ff8a3d")])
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
        s.configure("Horizontal.TScale", background=ACCENT, troughcolor="#3a3a3a",
                    sliderthickness=px(10), sliderlength=px(10), borderwidth=0,
                    bordercolor="#3a3a3a", lightcolor="#3a3a3a", darkcolor="#3a3a3a",
                    troughrelief="flat")
        s.configure("Vertical.TScrollbar", background=EDGE, troughcolor=PANEL,
                    arrowcolor=PANEL, gripcount=0, arrowsize=8, relief="flat", **flat)
        s.map("Vertical.TScrollbar", background=[("active", "#555555")])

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
        if e.widget is self.root and self.glass_on:
            if self._bd_job:
                self.root.after_cancel(self._bd_job)
            self._bd_job = self.root.after(200, self._render_backdrop)

    def _restyle_tables(self):
        for t in (getattr(self, "res_tree", None), getattr(self, "q_tree", None)):
            if t:
                t.tag_configure("odd", background=self._row)
        if hasattr(self, "status_lbl"):
            self.status_lbl.config(bg=self._panel)
            self.seek.recolor(self._panel, self._edge)
            self.vol.recolor(self._panel, self._edge)
            self.eq.config(bg=self._card)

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
        left = ttk.Frame(r, style="Glass.TFrame", padding=px(10))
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
                         ("saved", "Saved")):
            b = ttk.Button(top, text=txt, style="Tab.TButton",
                           command=lambda k=key: self.show_tab(k))
            b.pack(side="left", padx=px((0, 4)))
            self.tabs[key] = b
        self.tabs["search"].config(style="TabOn.TButton")
        self.update_btn = ttk.Button(top, text="", style="Accent.TButton",
                                     command=self.do_update)
        ttk.Button(top, text="Help", style="Tab.TButton",
                   command=self.show_help).pack(side="right")
        ttk.Label(top, text=f"v{VERSION}", style="Dim.TLabel").pack(side="right",
                                                                    padx=px((0, 4)))
        self.glass_btn = ttk.Button(top, text="Glass", style="Tab.TButton",
                                    command=self.toggle_glass)
        self.glass_btn.pack(side="right", padx=px((0, 8)))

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
        for i, (txt, sty, cmd) in enumerate([
                ("Play", "Accent.TButton", self.play_result),
                ("Play all", "Small.TButton", self.play_all),
                ("+ Queue", "Small.TButton", self.add_selected),
                ("+ Playlist", "Small.TButton", self.add_to_playlist)]):
            ttk.Button(btns, text=txt, style=sty, width=len(txt) + 2,
                       command=cmd).pack(side="left", padx=(0 if i == 0 else 6, 0))
        # Beside the heading so it never gets cut off on a narrow window.
        self.dl_btn = ttk.Button(left, text="Download", style="Small.TButton",
                                 width=10, command=self.download_selected)
        self.dl_btn.grid(row=1, column=1, columnspan=2, sticky="e", pady=px((12, 4)))

        # Right: now playing + queue
        right = ttk.Frame(r, style="Glass.TFrame", padding=px(10))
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
        card.rowconfigure(0, weight=1)
        card.rowconfigure(2, weight=1)

        qhead = ttk.Frame(right, style="Panel.TFrame")
        qhead.grid(row=1, column=0, sticky="ew", pady=px((10, 4)))
        ttk.Label(qhead, text="Up next", style="Head.TLabel").pack(side="left")
        for txt, cmd in (("Clear", self.clear_queue), ("Down", lambda: self.move(1)),
                         ("Up", lambda: self.move(-1)), ("Remove", self.remove)):
            ttk.Button(qhead, text=txt, style="Small.TButton",
                       command=cmd).pack(side="right", padx=px((4, 0)))
        q_frame, self.q_tree = self._tree(right, ("title", "artist"))
        q_frame.grid(row=2, column=0, sticky="nsew")
        self.q_tree.bind("<Double-1>", lambda e: self.play_queue_item())
        pl = ttk.Frame(right, style="Panel.TFrame")
        pl.grid(row=3, column=0, sticky="w", pady=px((6, 0)))
        ttk.Button(pl, text="Save queue as playlist", command=self.save_playlist).pack(side="left")
        ttk.Button(pl, text="Open playlist", command=self.open_playlist).pack(side="left", padx=px(6))

        # Bottom: player bar
        bar = ttk.Frame(r, style="Glass.TFrame", padding=px((10, 8)))
        bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=px(14), pady=px((6, 14)))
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
        self.seek = NeonSlider(bar, self.seek_var, ACCENT, "#3a3a3a", PANEL,
                               on_press=lambda: setattr(self, "seeking", True),
                               on_release=self._seek_release)
        self.seek.grid(row=0, column=6, sticky="ew")
        self.dur_lbl = ttk.Label(bar, text="0:00", style="Time.TLabel", width=6)
        self.dur_lbl.grid(row=0, column=7, padx=px((6, 12)))
        ttk.Label(bar, text="VOL", style="Time.TLabel").grid(row=0, column=8)
        self.vol_var = tk.DoubleVar(value=self.settings["volume"])
        self.vol = NeonSlider(bar, self.vol_var, ACCENT, "#3a3a3a", PANEL, length=110,
                              command=lambda v: self.player.set_volume(v))
        self.vol.grid(row=0, column=9, padx=px(4))
        # thin neon line along the top of the player bar
        self.neon = tk.Frame(bar, height=1, bg=ACCENT)
        self.neon.place(x=0, y=0, relwidth=1)
        self._mode_buttons()

        self.status_var = tk.StringVar(value="Ready")
        self.status_lbl = tk.Label(bar, textvariable=self.status_var, bg=PANEL, fg=DIM,
                                   anchor="w", font=(fonts.UI, 9))
        self.status_lbl.grid(row=1, column=0, columnspan=10, sticky="ew", pady=px((6, 0)))

    def _tree(self, parent, cols):
        frame = ttk.Frame(parent, style="Panel.TFrame")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        t = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        names = {"title": "Title", "artist": "Artist", "dur": "Time"}
        for c in cols:
            t.heading(c, text=names[c], anchor="w")
            t.column(c, anchor="w", width=px(80 if c == "dur" else 160),
                     stretch=c != "dur")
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
                               highlightthickness=1, highlightbackground="#3a3a3a",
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
            mark = "\u2713 " if t["id"] in self.saved else ""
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
            if not self.taste.has_history():
                self.status("Trending in India for now. Play some songs and "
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
        self.q_tree.delete(*self.q_tree.get_children())
        for i, t in enumerate(self.queue):
            mark = "\u25b6 " if i == self.index else ""
            self.q_tree.insert("", "end", iid=str(i), tags=("odd",) if i % 2 else (),
                               values=(mark + t["title"], t["artist"]))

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
    def play_index(self, i, retry=False):
        if not 0 <= i < len(self.queue):
            return
        self.index = i
        t = self.queue[i]
        self._note_skip()
        self.current = t
        self.counted = False
        self._refresh_queue()
        self.np_title.config(text=t["title"])
        self.np_artist.config(text=t["artist"])
        self.play_btn.config(text="\u2016")
        self.status(f"Loading {t['title']}\u2026")
        self._load_art(t)
        tid = t["id"]
        local = self.saved.get(tid)
        if local and os.path.isfile(local["file"]):  # downloaded: no internet needed
            self._retried = True
            self.player.play(local["file"])
            self.status(f"Playing {t['title']}  (saved)")
            self.root.after(5000, lambda: self._prefetch_next(tid))
            return

        def done(hit):
            if self.current and self.current["id"] == tid:
                url, headers = hit
                self._retried = retry
                self.player.play(url, headers)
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
        if (nxt < len(self.queue) and self.queue[nxt]["id"] not in self.saved
                and not self.ytm.has_stream(self.queue[nxt]["id"])):
            self.run_bg(self.ytm.stream_url, (self.queue[nxt]["id"],), fail=lambda e: None)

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
            self.play_btn.config(text="\u25b6")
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
        self.play_btn.config(text="\u25b6" if self.player.paused else "\u2016")

    def next(self):
        if self.index + 1 < len(self.queue):
            self.play_index(self.index + 1)
        elif self.repeat == "all" and self.queue:
            self.play_index(0)
        elif self.current:
            # Queue ran out: ask YouTube Music for related songs.
            self.status("Finding more songs\u2026")
            self.run_bg(self.ytm.related, (self.current["id"],), done=self._autoplay,
                        fail=lambda e: self._autoplay([]))

    def _autoplay(self, tracks):
        known = {t["id"] for t in self.queue}
        new = [t for t in tracks if t["id"] not in known]
        if not new:
            self.status("Queue finished")
            self.play_btn.config(text="\u25b6")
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
        ttk.Label(body, text=f"Version {VERSION}  \u00b7  free and open source (MIT)",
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
        self.seeking = False

    def _tick(self):
        # Two updates a second keeps CPU near zero.
        try:
            pos, dur = self.player.position(), self.player.duration()
            self.eq.step(bool(self.current) and bool(pos) and not self.player.paused)
            p, d = fmt(pos), fmt(dur)
            if p != self.pos_lbl.cget("text"):  # skip redraws when nothing changed
                self.pos_lbl.config(text=p)
            if d != self.dur_lbl.cget("text"):
                self.dur_lbl.config(text=d)
            if dur and not self.seeking:
                self.seek_var.set(pos / dur * 100)
            # 30 seconds in (or most of a short song) counts as a play.
            if self.current and not self.counted and pos and (
                    pos > 30 or (dur and pos > dur * 0.6)):
                self.counted = True
                self.taste.played(self.current)
        except Exception:
            pass
        self.root.after(500, self._tick)

    # ---------- album art ----------
    def _load_art(self, t):
        url = t.get("thumb")
        if not url:
            self.art_label.config(image=self.blank_art)
            self._apply_glass(glass.default_backdrop())
            return
        if url in self.art_cache:
            self.art_label.config(image=self.art_cache[url])
            self._apply_glass(self.art_small[url])
            return

        def fetch():
            data = urllib.request.urlopen(url, timeout=10).read()
            img = Image.open(io.BytesIO(data)).convert("RGB")
            img.thumbnail((ART, ART))  # resize once, cache the result
            return img, glass.backdrop(img)  # blur off the UI thread

        def show(res):
            img, small = res
            photo = ImageTk.PhotoImage(img)
            if len(self.art_cache) > 50:
                self.art_cache.clear()
                self.art_small.clear()
            self.art_cache[url] = photo
            self.art_small[url] = small
            if self.current is t:
                self.art_label.config(image=photo)
                self._apply_glass(small)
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
        lb = tk.Listbox(win, bg=PANEL, fg=FG, selectbackground="#2e2e2e",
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

    # ---------- lifecycle ----------
    def quit(self):
        self.settings.update(volume=int(self.vol_var.get()), glass=self.glass_on,
                             geometry=self.root.geometry(), scale=dpi.SCALE,
                             shuffle=self.shuffle, repeat=self.repeat,
                             queue=self.queue[-200:])
        try:
            storage.save_settings(self.settings)
        finally:
            self.player.close()
            self.root.destroy()

    def run(self):
        self.root.mainloop()
