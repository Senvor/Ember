"""Everything that shows the song: player bar, side panel, full player, lyrics, art.
Part of the App class in ui.py."""
import io
import random
import time
import tkinter as tk
import urllib.request
from tkinter import ttk

from PIL import Image, ImageTk

import covers as coverlib
import fonts
import glass
import lyrics
import theme
from dpi import px
from ui_base import (
    ACCENT, BG, DIM, FG, LYRIC, LYRIC_PAST, MAC, PANEL, TRACK, TrackList, art_key,
    big_art_urls, cover_of)
from widgets import Equalizer, IconButton, NeonSlider, ellipsize


class PlayerMixin:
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
        self.blank_art = self.covers.tile("blank", self.art_px)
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

    def _set_np_title(self):
        """One line each in the miniplayer, cut with \u2026 to the room it has."""
        t = self.current
        if not t:
            return
        w = getattr(self, "_mini_w", px(200))
        self.np_title.config(text=ellipsize(t["title"], fonts.semi(10), w))
        self.np_artist.config(text=ellipsize(t["artist"], fonts.ui(9), w + px(30)))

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
        url = art_key(self.current)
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
            self._lyrics_follow(self.player.position() or 0)   # open at the line being sung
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
            self._seek_to(self.lyr["lines"][line][0])
            self._lyr_line = -2  # force a redraw on the next tick

    # ---------- album art ----------
    def _new_art(self, t, photo, small):
        """A cover landed. During a burst of skips it waits: the redraw would slow the
        presses down so much that each one counts as a skip of its own."""
        if self.current is not t:
            return
        if self._play_job or time.monotonic() - self._play_at < self._skip_ms / 1000.0:
            return self.root.after(100, self._new_art, t, photo, small)
        self.art_label.config(image=photo)
        self._apply_glass(small)
        self._npf_art()

    def _load_art(self, t):
        url = art_key(t)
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
            for u in tries if self.current is t else ():    # skipped past already: no download
                try:
                    data = urllib.request.urlopen(u, timeout=10).read()
                    im = Image.open(io.BytesIO(data)).convert("RGB")
                except Exception:
                    continue
                if img is None or min(im.size) > min(img.size):
                    img = im
                if min(img.size) >= 600:
                    break
            if img is None:      # offline: the small one the lists keep on disk
                img = self.covers.on_disk([cover_of(t, 120), cover_of(t)])
            if img is None:
                raise OSError("cover not available")
            img = coverlib.square(img)   # video thumbs are 4:3 / 16:9 with bars: keep the square
            big = img.copy()
            cap = max(600, px(560))      # the biggest the full player draws it
            big.thumbnail((cap, cap), Image.LANCZOS)
            card = img.copy()
            card.thumbnail((self.art_px, self.art_px))  # resize once, cache the result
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
            self._new_art(t, photo, small)

        def none(_e):            # never leave the last song's cover up
            self._new_art(t, self.blank_art, glass.default_backdrop())
        self.run_bg(fetch, done=show, fail=none)
