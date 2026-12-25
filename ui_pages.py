"""The Home and Search pages, and the page of a playlist, mix or artist.
Part of the App class in ui.py."""
import random
import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

import fonts
import library
import skin
import theme
import widgets
from dpi import px
from ui_base import LYRIC, MOODS, cover_of, greeting
from ui_list import TrackList
from widgets import CoverTile, RoundBox, ScrollFrame, ellipsize

# A colour for each mood's card on the Search page
MOOD_COLORS = dict(zip(MOODS, ("#1f6f78", "#6b4aa0", "#35548f", "#b0402c", "#b03a78", "#3d7a4a", "#b8741a", "#8a3f5f")))


class SearchBox(tk.Canvas):
    """The search field: a rounded box with a magnifier, a hint while it's empty and a
    button to clear it. The text itself is an ordinary entry, .entry."""

    def __init__(self, parent, var, bg, hint, on_clear):
        super().__init__(parent, height=px(48), bg=bg, bd=0, highlightthickness=0, cursor="xterm")
        self.var = var
        self.ring, self.box = RoundBox(self, px(24)), RoundBox(self, px(22))
        self.icon = self.create_image(px(26), px(24))
        self.entry = ttk.Entry(self, textvariable=var, style="Search.TEntry", font=fonts.ui(12))
        self.win = self.create_window(px(48), px(24), window=self.entry, anchor="w")
        self.hint = tk.Label(self.entry, text=hint, bd=0, padx=0, pady=0, font=fonts.ui(12), cursor="xterm")
        # The cross is part of the drawing: a button's square corners would cut the round end.
        self.cross = [self.create_image(0, px(24), tags="clear", state="hidden") for _ in range(2)]
        self.over = False
        widgets.Tooltip(self, "Clear", tag="clear")
        self.hint.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.bind("<Button-1>", lambda e: None if self._on_cross(e) else self.entry.focus_set())
        self.bind("<ButtonRelease-1>", lambda e: self._on_cross(e) and on_clear())
        self.bind("<Motion>", lambda e: self._hover(self._on_cross(e)))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.focused = False
        self.entry.bind("<FocusIn>", lambda e: self._focus(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._focus(False), add="+")
        self.bind("<Configure>", lambda e: self.redraw())
        var.trace_add("write", lambda *a: self.redraw())
        self.recolor(bg)

    def _on_cross(self, e):
        return bool(self.var.get()) and e.x > self.winfo_width() - px(48)

    def _hover(self, on):
        if on != self.over:
            self.over = on
            self.config(cursor="hand2" if on else "xterm")
            self.redraw()

    def _focus(self, on):
        self.focused = on
        self.redraw()

    def recolor(self, bg):
        c = widgets.COLORS
        self.config(bg=bg)
        self.hint.config(bg=c["card"], fg=c["dim"])
        self.redraw()

    def redraw(self):
        w, h, c = self.winfo_width(), px(48), widgets.COLORS
        if w < px(100):
            return
        self.ring.put(0, 0, w, h, c["accent"] if self.focused else c["card"])
        self.box.put(px(2), px(2), w - px(2), h - px(2), c["card"])
        self._ph = skin.icon_photo(self, "search", px(20), c["fg"] if self.focused else c["dim"], box=px(28))
        self.itemconfigure(self.icon, image=self._ph)
        self.itemconfigure(self.win, width=w - px(48 + 54))
        full = bool(self.var.get())
        disc = px(32)
        self._cross_ph = (skin.box_photo(self, disc, disc, disc / 2, "#ffffff", 0.12 if self.over else 0.0),
                          skin.icon_photo(self, "close", px(14), c["fg"] if self.over else c["dim"], box=px(20)))
        for item, ph in zip(self.cross, self._cross_ph):
            self.coords(item, w - px(25), px(24))
            self.itemconfigure(item, image=ph, state="normal" if full else "hidden")
        if full:
            self.hint.place_forget()
        else:
            self.hint.place(x=px(3), rely=0.5, y=-1, anchor="w")


class Suggest(tk.Canvas):
    """The list of suggestions that drops down from the search box."""
    ROW = 38

    def __init__(self, parent, on_pick):
        super().__init__(parent, bd=0, highlightthickness=0, cursor="hand2")
        self.items, self.sel, self.on_pick, self.pal = [], None, on_pick, {}
        self.box, self.mark = RoundBox(self, px(14)), RoundBox(self, px(8))
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Motion>", lambda e: self.pick(self._at(e.y)))
        self.bind("<ButtonRelease-1>", lambda e: (self.pick(self._at(e.y)), self.on_pick()))

    def _at(self, y):
        i = (y - px(8)) // px(self.ROW)
        return max(0, min(len(self.items) - 1, int(i))) if self.items else None

    def recolor(self, p):
        self.pal = p
        self.config(bg=p["PANEL"])
        self.redraw()

    def set(self, items):
        self.items, self.sel = [fonts.safe(i) for i in items], None
        self.config(height=len(items) * px(self.ROW) + px(16))
        self.redraw()

    def pick(self, i):
        if i != self.sel:
            self.sel = i
            self.redraw()

    def redraw(self):
        w, p = self.winfo_width(), self.pal
        self.delete("row")
        if not p or w < px(60):
            return
        self.box.put(0, 0, w, len(self.items) * px(self.ROW) + px(16), p["CARD"])
        self.mark.hide()
        self._ph = skin.icon_photo(self, "search", px(15), p["DIM"], box=px(20))
        for i, text in enumerate(self.items):
            y = px(8) + i * px(self.ROW)
            if i == self.sel:
                self.mark.put(px(8), y, w - px(8), y + px(self.ROW), theme.mix(p["CARD_HI"], "#ffffff", 0.05))
            self.create_image(px(26), y + px(self.ROW) // 2, image=self._ph, tags="row")
            self.create_text(px(48), y + px(self.ROW) // 2, anchor="w", fill=p["FG"], font=fonts.ui(11), tags="row",
                             text=ellipsize(text, fonts.ui(11), w - px(70)))


class MoodCard(widgets.Moves, tk.Canvas):
    """A coloured card on the empty Search page; opens a playlist for that mood."""
    H = 84

    def __init__(self, parent, mood, bg, command):
        super().__init__(parent, height=px(self.H), width=px(120), bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        self.mood, self.hov, self.tw, self._ph = mood, 0.0, {}, None
        self.img = self.create_image(0, 0, anchor="nw")
        self.create_text(px(16), px(14), anchor="nw", text=mood, fill="#ffffff", font=fonts.semi(13))
        self.bind("<Enter>", lambda e: self._go("hov", 1.0, 140))
        self.bind("<Leave>", lambda e: self._go("hov", 0.0, 160))
        self.bind("<ButtonRelease-1>", lambda e: command())
        self.bind("<Configure>", lambda e: self.redraw())

    def recolor(self, bg):
        self.config(bg=bg)
        self.redraw()

    def redraw(self):
        w, h, c = self.winfo_width(), px(self.H), MOOD_COLORS[self.mood]
        if w < px(60):
            return
        hov = round(self.hov * 5) / 5
        a = theme.mix(c, "#ffffff", 0.12 * hov)

        def make():
            im = shade(w, h, a, theme.mix(a, "#000000", 0.45), across=True).convert("RGBA")
            note = skin.icon_mask("note", h, px(64)).rotate(-18, resample=Image.BICUBIC)
            im.paste((255, 255, 255, 255), (w - int(h * 0.82), px(14)), note.point(lambda v: int(v * 0.22)))
            im.putalpha(skin.round_mask(w, h, px(12)))
            return im
        self._ph = skin.photo(self, ("mood", self.mood, w, h, a), make)
        self.itemconfigure(self.img, image=self._ph)


def shade(w, h, a, b, across=False, power=1.0):
    """A smooth blend from colour a to colour b, downwards (or across)."""
    n = 256
    ramp = Image.linear_gradient("L").resize((1, n))        # 0 at the top, 255 at the bottom
    if power != 1.0:
        ramp = ramp.point(lambda v: int(255 * (v / 255) ** power))
    if across:
        ramp = ramp.transpose(Image.ROTATE_90)
    return Image.composite(Image.new("RGB", (w, h), b), Image.new("RGB", (w, h), a),
                           ramp.resize((w, h), Image.BILINEAR))


class PagesMixin:
    # ---------- search page ----------
    def _build_search(self):
        f = self.pages["search"] = ttk.Frame(self.page_host, style="Panel.TFrame", padding=px((10, 16, 6, 6)))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(3, weight=1)
        inset = px((8, 12))         # headings line up with the covers in the list
        ttk.Label(f, text="Search", style="Big.TLabel").grid(row=0, column=0, sticky="w", padx=inset)
        self.search_var = tk.StringVar()
        self.search_box = SearchBox(f, self.search_var, self.pal["PANEL"], "Songs, artists or playlists",
                                    self._search_clear)
        self.search_box.grid(row=1, column=0, sticky="ew", padx=inset, pady=px((10, 0)))
        self.search_entry = self.search_box.entry
        self.search_entry.bind("<Return>", self._enter)
        self.search_entry.bind("<KP_Enter>", self._enter)
        self._suggest_box(f)
        # Songs or Playlists: what the search box looks for.
        self.search_mode = "songs"
        self.view = "tracks"
        self.pl_results = []
        chips = ttk.Frame(f, style="Panel.TFrame")
        chips.grid(row=2, column=0, sticky="ew", padx=inset, pady=px((12, 8)))
        self.mode_btns = {}
        for key, txt in (("songs", "Songs"), ("playlists", "Playlists")):
            b = ttk.Button(chips, text=txt, style="Tab.TButton",
                           command=lambda k=key: self.set_search_mode(k))
            b.pack(side="left", padx=px((0, 6)))
            self.mode_btns[key] = b
        self.mode_btns["songs"].config(style="TabOn.TButton")
        self.res_head = ttk.Label(chips, text="", style="Sub.TLabel")
        self.res_head.pack(side="left", padx=px((8, 0)))
        self.res_list = TrackList(self, f)
        self.res_list.frame.grid(row=3, column=0, sticky="nsew")
        self.res_list.on_activate = self._res_activate
        self.res_list.on_play = self._res_play
        self.res_list.on_menu = self._res_menu
        # Before the first search: moods to start from.
        self.browse = ttk.Frame(f, style="Panel.TFrame")
        self.browse.grid(row=3, column=0, sticky="nsew", padx=px((8, 12)))
        ttk.Label(self.browse, text="Browse by mood", style="Section.TLabel").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=px((6, 10)))
        for i, m in enumerate(MOODS):
            card = MoodCard(self.browse, m, self.pal["PANEL"], lambda m=m: self.open_mood(m))
            card.grid(row=1 + i // 4, column=i % 4, sticky="ew", padx=(0 if i % 4 == 0 else px(12), 0), pady=(0, px(12)))
            self.tint(card, "PANEL")
        for i in range(4):
            self.browse.columnconfigure(i, weight=1, uniform="mood")

    def _search_clear(self):
        """The cross in the search box: an empty box and the moods again."""
        self._mix_req = object()        # a search still running is no longer wanted
        self.search_var.set("")
        self._sugg_hide()
        self.results, self.pl_results = [], []
        self.res_head.config(text="")
        self.res_list.empty = None
        self.res_list.set([])
        self.browse.grid()
        self.search_entry.focus_set()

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
        self.sugg = Suggest(parent, self._sugg_pick)
        self.sugg.recolor(self.pal)
        e = self.search_entry
        e.bind("<KeyRelease>", self._typed, add="+")
        e.bind("<Down>", lambda ev: self._sugg_move(1))
        e.bind("<Up>", lambda ev: self._sugg_move(-1))
        e.bind("<Escape>", lambda ev: self._sugg_hide())
        e.bind("<FocusOut>", lambda ev: self.root.after(150, self._sugg_hide), add="+")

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
        if not items:
            self._sugg_hide()
            return
        self.sugg.set(items)
        self.sugg.place(in_=self.search_box, x=0, rely=1, relwidth=1, y=px(6))
        tk.Misc.lift(self.sugg)

    def _sugg_hide(self):
        self.sugg.place_forget()

    def _sugg_open(self):
        return bool(self.sugg.winfo_ismapped() and self.sugg.items)

    def _sugg_move(self, step):
        n = len(self.sugg.items)
        if not self._sugg_open():
            if step > 0 and self.res_list.items:        # down from the box: into the results
                self.res_list.focus()
                return "break"
            return None
        cur = self.sugg.sel
        i = cur + step if cur is not None else (0 if step > 0 else n - 1)
        self.sugg.pick(max(0, min(n - 1, i)))
        return "break"

    def _sugg_pick(self):
        if self.sugg.sel is None:
            return
        self.search_var.set(self.sugg.items[self.sugg.sel])
        self.search_entry.icursor("end")
        self.search()

    def _enter(self, ev=None):
        if self._sugg_open() and self.sugg.sel is not None:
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
        self.browse.grid_remove()
        self.res_list.empty = None
        self.res_list.loading()
        self.res_head.config(text=f"Searching \u201c{q}\u201d\u2026")
        self.status(f"Searching \u201c{q}\u201d\u2026")
        self._mix_req = token = object()

        def failed(e):
            if self._mix_req is token:
                self.res_head.config(text=f"Couldn't search for \u201c{q}\u201d")
                self.res_list.empty = ("offline", "Couldn't search", "Check your connection and try again")
                self.res_list.set([])
                self._error(e)
        if self.search_mode == "playlists":
            def got(lists):
                if self._mix_req is token:
                    self.res_head.config(text=f"Playlists for \u201c{q}\u201d")
                    self._show_playlists(lists)
            return self.run_bg(self.ytm.search_playlists, (q,), done=got, fail=failed)

        def done(tracks):
            if self._mix_req is token:
                self.res_head.config(text=f"Songs for \u201c{q}\u201d")
                self._show_results(tracks)
        self.run_bg(self.ytm.search, (q,), done=done, fail=failed)

    def _focus_results(self):
        """Keys go to the results, unless you went elsewhere or are typing the next search."""
        if self.page == "search" and self.res_head.cget("text").endswith(
                f"\u201c{self.search_var.get().strip()}\u201d"):
            self.res_list.focus()

    def _show_playlists(self, lists):
        self.view = "playlists"
        self.pl_results = lists
        self.results = []
        self.res_list.empty = ("search", "No playlists found", "Try other words, or look for songs instead")
        self.res_list.set([{"title": p["title"], "sub": p["author"], "open": True,
                            "time": (p["count"] + " songs") if p.get("count") else "",
                            "img": ("url", p.get("thumb"))} for p in lists])
        if lists:
            self.res_list.select(0)
            self._focus_results()
        else:
            self.res_head.config(text="No playlists found")

    def _show_results(self, tracks):
        self.view = "tracks"
        self.results = tracks
        self.res_list.empty = ("search", "No results", "Check the spelling, or try fewer words")
        self.res_list.set(self._track_items(tracks))
        if tracks:
            self.res_list.select(0)
            self._focus_results()
        else:
            self.res_head.config(text="No results")

    def _track_items(self, tracks, offline_dim=False):
        cur = self.current["id"] if self.current else None
        out = []
        for t in tracks:
            tid = t["id"]
            tags = ["playing"] if tid == cur else []
            if offline_dim and not self.online and tid not in self.saved:
                tags.append("off")
            out.append({"title": t.get("title", ""), "sub": t.get("artist", ""), "time": t.get("duration", ""),
                        "liked": self.taste.is_liked(tid), "saved": tid in self.saved,
                        "downloading": tid in self.downloading and tid not in self.saved,
                        "img": ("url", cover_of(t, 120)), "tags": tags})
        return out

    def _res_activate(self, i):
        if self.view == "playlists":
            return self.open_online_playlist(self.pl_results[i])
        if 0 <= i < len(self.results):
            self.play_list(self.results, i)

    def _res_play(self, i):
        if self.view == "playlists":
            return self._with_playlist(self.pl_results[i], lambda info: self.play_list(info["tracks"], 0))
        self._res_activate(i)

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
        if not self.current:
            self._presence()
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

        coll = {"kind": "online", "key": "online:" + p["id"], "eyebrow": "PLAYLIST", "title": p["title"],
                "sub": p.get("author") or "YouTube Music", "tracks": [], "thumb": p.get("thumb"), "loading": True}
        self.open_collection(coll)

        def done(info):
            coll.update(title=info["title"], tracks=info["tracks"], info=info,
                        sub=f"{info['author']} \u00b7 {library.songs(len(info['tracks']))}")
            self._coll_loaded(coll)
        self.run_bg(self.ytm.playlist, (p["id"],), done=done, fail=lambda e: self._coll_loaded(coll, e))

    def _coll_loaded(self, coll, error=None):
        """The songs of a page that opened before they were here (or why they aren't)."""
        coll["loading"], coll["failed"] = False, error is not None
        if self.coll is coll and self.page == "collection":
            self._coll_render()
            self._coll_tint()
        if error is not None:
            self._error(error)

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
        self.daily = tk.Canvas(inner, height=px(168), bd=0, highlightthickness=0, cursor="hand2")
        self.tint(self.daily, "PANEL")
        self.daily.grid(row=2, column=0, sticky="ew", padx=pad, pady=px((16, 0)))
        self._daily_text, self._daily_faded = "Mixing your songs\u2026", []
        self.daily_play = widgets.IconButton(self.daily, "play", lambda: self._play_shelf("daily"),
                                             tip="Play Daily Mix", size=56, glyph=20, filled=True, dot=48)
        self.daily_shuf = widgets.IconButton(self.daily, "shuffle", lambda: self._play_shelf("daily", shuffle=True),
                                             tip="Shuffle Daily Mix", size=48, glyph=20, fg=LYRIC)
        self.daily_more = widgets.IconButton(self.daily, "more", lambda: self._shelf_menu("daily", self.daily_more),
                                             tip="More", size=48, glyph=18, fg=LYRIC)
        self.daily.bind("<ButtonRelease-1>", lambda e: self.open_shelf("daily"))
        self.daily.bind("<Configure>", lambda e: self._daily_draw())
        # shelves
        self.home_data = {"daily": {"title": "Daily Mix", "sub": "Made for today", "tracks": [],
                                    "loading": False, "failed": False}}
        self.shelves = {}
        for i, (key, title, sub, kind) in enumerate(self.SHELVES):
            f = ttk.Frame(inner, style="Panel.TFrame")
            # tiles have a margin of their own (their hover card), so the shelf starts that much earlier
            f.grid(row=3 + i, column=0, sticky="ew", padx=pad - px(CoverTile.PAD), pady=px((24, 0)))
            f.columnconfigure(0, weight=1)
            hd = ttk.Frame(f, style="Panel.TFrame")
            hd.grid(row=0, column=0, sticky="ew", padx=px(CoverTile.PAD))
            hd.columnconfigure(0, weight=1)
            sl = ttk.Label(hd, text=sub, style="Sub.TLabel")
            tl = ttk.Label(hd, text=title, style="Section.TLabel")
            sl.grid(row=0, column=0, sticky="w")
            tl.grid(row=1, column=0, sticky="w")
            right = ttk.Frame(hd, style="Panel.TFrame")
            right.grid(row=0, column=1, rowspan=2, sticky="se")
            more = ttk.Button(right, text="Show all", style="Link.TButton",
                              command=lambda k=key: self.open_shelf(k))
            if kind == "tracks":
                more.pack(side="left")
            # Play all: icon only, on the title's line, at the right edge (v1.3.12)
            pa = self.icon_btn(right, "play", lambda k=key: self._play_shelf(k), "Play all",
                               size=48, glyph=16, tonal=True, dot=36)
            pa.pack(side="left", padx=px((4, 0)))
            body = ttk.Frame(f, style="Panel.TFrame")
            body.grid(row=1, column=0, sticky="ew", pady=px((2, 0)))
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
        if force and self.online:     # offline there'd be nothing to replace them with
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
            self._daily_text = (f"{library.songs(n)} \u00b7 from your plays" if n and self.taste.has_history()
                                else f"{library.songs(n)} \u00b7 popular songs to start you off" if n
                                else "Couldn't make your mix. Check your connection and refresh"
                                if d["failed"] or not d["loading"] else "Mixing your songs\u2026")
            self._daily_covers(d["tracks"])
            self._daily_draw()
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

    def _daily_covers(self, tracks):
        """A few of the mix's covers, for the right side of its card."""
        urls = list(dict.fromkeys(u for u in (cover_of(t) for t in tracks[4:16]) if u))[:4]
        got = {}

        def one(url, img):
            got[url] = img
            if len(got) == len(urls) and all(got.values()):
                self._daily_faded = [(u, got[u]) for u in urls]
                self._daily_draw()
        self._daily_faded = []
        for u in urls:
            self.covers.source(u, lambda img, u=u: one(u, img))

    def _daily_draw(self):
        """Home's big card: a warm glow, the mix's cover, its name and its buttons."""
        cv, p = self.daily, self.pal
        W, H = cv.winfo_width(), px(168)
        if W < px(200):
            return
        left, right = theme.mix(p["CARD_LOW"], p["ACCENT"], 0.26), p["CARD_LOW"]
        faded = self._daily_faded if W >= px(700) else []
        key = ("daily", W, H, left, right, tuple(u for u, _ in faded))
        if key != getattr(self, "_daily_key", None):
            self._daily_key = key
            im = shade(W, H, left, right, across=True, power=0.7)
            if faded:       # covers fading in towards the right edge
                side, x0 = H, W - int(H * 2.6)
                strip = Image.new("RGB", (W - x0, H))
                for i, (_, cover) in enumerate(faded[:3]):
                    strip.paste(cover.resize((side, side), Image.LANCZOS), (int(i * side * 0.87), 0))
                ramp = Image.linear_gradient("L").rotate(90).resize(strip.size)
                im.paste(strip, (x0, 0), ramp.point(lambda v: int(v * 0.42)))
            self._daily_im = im
            out = im.convert("RGBA")
            out.putalpha(skin.round_mask(W, H, px(16)))
            self._daily_ph = ImageTk.PhotoImage(out, master=self.root)
        cv.delete("all")
        cv.create_image(0, 0, image=self._daily_ph, anchor="nw")
        size = px(132)
        ph = self.covers.mosaic([cover_of(t) for t in self.home_data["daily"]["tracks"][:8]] if
                                hasattr(self, "home_data") else [], size, lambda _: self._daily_draw(), key="daily-mix")
        self._daily_art = ph or self.covers.tile("blank", size)
        cv.create_image(px(18), px(18), image=self._daily_art, anchor="nw")
        x, room = px(18) + size + px(20), W - px(18) - size - px(40)
        cv.create_text(x, px(24), anchor="nw", text="DAILY MIX", fill=p["GOLD"], font=fonts.mono(8))
        cv.create_text(x, px(38), anchor="nw", fill="#ffffff", font=fonts.display(20),
                       text=ellipsize("Made for today", fonts.display(20), room))
        cv.create_text(x, px(76), anchor="nw", fill=LYRIC, font=fonts.ui(10),
                       text=ellipsize(self._daily_text, fonts.ui(10), room))
        bx = x - px(4)
        for b in (self.daily_play, self.daily_shuf, self.daily_more):
            y = px(126) - b.S // 2
            cv.create_window(bx, y, window=b, anchor="nw")
            b.set_under((self._daily_key, bx), self._daily_im.crop((bx, y, bx + b.S, y + b.S)))
            bx += b.S + px(4)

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
        # the shelves in view now, the ones further down a moment later
        for job in getattr(self, "_shelf_jobs", ()):
            self.root.after_cancel(job)
        self._shelf_jobs, later = [], 0
        view = self.home.canvas
        low = view.canvasy(view.winfo_height())
        for key in self.shelves:
            if not self.home_data[key]["tracks"]:
                continue
            if self.shelves[key]["tiles"] and self.shelves[key]["frame"].winfo_y() > low:
                later += 90
                self._shelf_jobs.append(self.root.after(later, self._shelf_tiles, key))
            else:
                self._shelf_tiles(key)

    def _tile_layout(self, w):
        """How many tiles fit a row, and the cover size that fills it exactly."""
        gap, pad = px(4), px(CoverTile.PAD)
        n = max(2, int((w + gap) // (px(150) + 2 * pad + gap)))
        cover = int((w - gap * (n - 1)) / n - 2 * pad)
        return n, max(px(96), min(px(190), cover)), gap

    def _shelf_tiles(self, key):
        sh, d = self.shelves[key], self.home_data[key]
        try:
            w = self.home.canvas.winfo_width() - 2 * (px(18) - px(CoverTile.PAD))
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
            tile.art = self._tile_art(("url", url, shape), cover, tile)
            tile.load()
            sh["tiles"].append(tile)

    def _tile_art(self, img, cover, tile):
        """art(bg) for a CoverTile. img: like a list row's, ("url", url, shape), ("mosaic", urls, key)
        or ("tile", name). A blank tile stands in until the cover is here."""
        cc, kind = self.covers, img[0]
        shape = img[2] if kind == "url" and len(img) > 2 else "round"

        def art(bg):
            if kind == "tile":
                return cc.tile(img[1], cover, bg=bg)
            if kind == "mosaic":
                ph = cc.mosaic(img[1], cover, tile.load, key=img[2], bg=bg)
            else:
                ph = cc.get(img[1], cover, tile.load, shape=shape, bg=bg)
            return ph or cc.tile("blank", cover, shape, bg)
        return art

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
        coll = {"kind": "artist", "key": "artist:" + a["id"], "eyebrow": "ARTIST", "title": a["name"],
                "sub": "Top songs", "tracks": [], "thumb": a.get("thumb"), "circle": True, "loading": True}
        self.open_collection(coll)

        def done(res):
            coll.update(tracks=res[0], sub=f"Top songs \u00b7 {library.songs(len(res[0]))}")
            self._coll_loaded(coll)
        self.run_bg(self.ytm.artist, (a["id"],), done=done, fail=lambda e: self._coll_loaded(coll, e))

    # ---------- collection page (a playlist, mix, artist, Liked Songs...) ----------
    def _build_collection(self):
        f = self.pages["collection"] = ttk.Frame(self.page_host, style="Panel.TFrame")
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        self.coll = None
        self.back_stack = []
        lst = self.coll_list = TrackList(self, f, inset=10)
        lst.frame.grid(row=0, column=0, sticky="nsew")
        # The header sits in the list itself, so it scrolls away and leaves room for songs.
        top = ttk.Frame(lst.canvas, style="Panel.TFrame")
        top.columnconfigure(0, weight=1)
        hc = self.coll_head = tk.Canvas(top, height=px(180), bd=0, highlightthickness=0)
        hc.grid(row=0, column=0, sticky="ew")
        hc.bind("<Configure>", lambda e: self._coll_header())
        self._coll_color = None
        self._coll_top = self.pal["PANEL"]
        # Back is a 48 px circle: hit-tested by distance, not by what is drawn there.
        self._coll_back = (0, 0, 0)
        self._coll_back_hov = False

        def on_back(e):
            cx, cy, r = self._coll_back
            return (e.x - cx) ** 2 + (e.y - cy) ** 2 <= r * r

        def hover(on):
            if on == self._coll_back_hov:
                return
            self._coll_back_hov = on
            self._coll_back_draw()
            hc.config(cursor="hand2" if on else "")
        hc.bind("<Motion>", lambda e: hover(on_back(e)), add="+")
        hc.bind("<Leave>", lambda e: hover(False), add="+")
        hc.bind("<ButtonRelease-1>", lambda e: on_back(e) and self.go_back(), add="+")
        widgets.Tooltip(hc, "Back", tag="back")

        def play():
            if self.coll:
                self.play_list(self.coll["tracks"], 0)
        row = ttk.Frame(top, style="Panel.TFrame", padding=px((18, 8, 18, 8)))
        row.grid(row=1, column=0, sticky="ew")
        self.coll_play = self.icon_btn(row, "play", play, "Play", size=56, glyph=20, filled=True, dot=52)
        self.coll_play.pack(side="left")
        self.coll_shuf = self.icon_btn(row, "shuffle",
                                       lambda: self.coll and self.play_list(self.coll["tracks"], 0, shuffle=True),
                                       "Shuffle", size=48, glyph=22)
        self.coll_shuf.pack(side="left", padx=px((10, 0)))
        self.coll_dl = self.icon_btn(row, "download", self._coll_download, lambda: self._coll_dl_tip(),
                                     size=48, glyph=22)
        self.coll_save = self.icon_btn(row, "library_add", self._coll_save, "Save to your Library",
                                       size=48, glyph=20)
        self.coll_more = self.icon_btn(row, "more", self._coll_menu, "More", size=48, glyph=20)
        lst.set_top(top, self._coll_scrolled)
        for w in (top, hc, row, *row.winfo_children()):
            for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                w.bind(ev, lst._wheel)
        lst.on_activate = lambda i: self.coll and self.play_list(self.coll["tracks"], i)
        lst.on_play = lst.on_activate
        lst.on_menu = self._coll_row_menu
        # Once the header is gone, a slim bar keeps Back, Play and the name at hand.
        bar = self.coll_bar = tk.Frame(f, bd=0)
        self.coll_bar_back = widgets.IconButton(bar, "back", self.go_back, tip="Back", size=48, glyph=20, fg="#ffffff")
        self.coll_bar_back.pack(side="left", padx=px((6, 0)), pady=px(2))
        self.coll_bar_play = widgets.IconButton(bar, "play", play, tip="Play", size=48, glyph=15, filled=True, dot=36)
        self.coll_bar_play.pack(side="left")
        self.coll_bar_title = tk.Label(bar, bd=0, fg="#ffffff", font=fonts.semi(12), anchor="w")
        self.coll_bar_title.pack(side="left", fill="x", expand=True, padx=px((8, 16)))
        self._coll_bar_on = False

    def _coll_edge(self):
        """The colour along the top edge of the playlist page, for its round corners."""
        if self._coll_bar_on:
            return self._coll_bar_bg()
        H = max(1, self.coll_head.winfo_height())
        y = max(0.0, min(1.0, self.coll_list.canvas.canvasy(0) / H))
        return theme.mix(self._coll_top, self.pal["PANEL"], round(y ** 0.9 * 24) / 24)

    def _coll_bar_bg(self):
        return theme.mix(self._coll_top, self.pal["PANEL"], 0.35)

    def _coll_scrolled(self, y):
        if self.page != "collection":
            return
        on = y > self.coll_head.winfo_height() > 1
        if on != self._coll_bar_on:
            self._coll_bar_on = on
            if on:
                self.coll_bar.place(x=0, y=0, relwidth=1)
                self.coll_bar.lift()
            else:
                self.coll_bar.place_forget()
        edge = self._coll_edge()
        if edge != getattr(self, "_coll_edge_was", None):
            self._coll_edge_was = edge
            self._round_panels()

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
        self._coll_tint()
        self.coll_list.focus()

    def _coll_tint(self):
        """Colour the header from the page's cover."""
        coll, tracks = self.coll, self.coll["tracks"]
        url = coll.get("thumb") or (cover_of(tracks[0]) if tracks else "")
        if url and not coll.get("tile"):
            self.covers.backdrop(url, lambda c: self.coll is coll and self._set_coll_color(c))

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
        H = px(176) if self.root.winfo_height() < px(760) else px(232)
        hc.config(height=H, bg=p["PANEL"])
        top = self._coll_top = self._coll_color or theme.mix(p["CARD_HI"], p["PANEL"], 0.3)
        key = (W, H, top, p["PANEL"])
        if getattr(self, "_coll_grad_key", None) != key:
            self._coll_grad_key = key
            self._coll_grad = ImageTk.PhotoImage(shade(W, H, top, p["PANEL"], power=0.9), master=self.root)
        hc.delete("all")
        hc.create_image(0, 0, image=self._coll_grad, anchor="nw")
        size = H - px(58)
        x0, y0 = px(18), px(54)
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
        self._coll_back = (px(32), px(28), px(24))
        self._coll_back_draw()
        bg = self._coll_bar_bg()
        self.coll_bar.config(bg=bg)
        self.coll_bar_title.config(bg=bg, text=c["title"])
        self.coll_bar_back.recolor(bg)
        self.coll_bar_play.recolor(bg)
        self._coll_edge_was = None
        self._coll_scrolled(self.coll_list.canvas.canvasy(0))

    def _coll_back_draw(self):
        hc = self.coll_head
        cx, cy, _ = self._coll_back
        d = px(36)
        self._coll_back_ph = (skin.box_photo(hc, d, d, d / 2, "#000000", 0.5 if self._coll_back_hov else 0.25),
                              skin.icon_photo(hc, "back", px(18), "#ffffff", box=px(24)))
        hc.delete("back")
        for ph in self._coll_back_ph:
            hc.create_image(cx, cy, image=ph, tags="back")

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
        lst = self.coll_list
        if c.get("loading"):
            lst.loading()
        else:
            lst.empty = {"liked": ("heart", "No liked songs yet", "Press the heart on a song you love and it shows up here"),
                         "queue": ("queue", "Nothing in Up next", "Play something, or add songs from their menu"),
                         "saved": ("download", "Nothing downloaded yet", "Downloaded songs play without internet")
                         }.get(c["key"], ("offline", "Couldn't load this page", "Check your connection and open it again")
                               if c.get("failed") else
                               ("note", "No songs here yet", "Add some from a song's menu: Add to playlist"))
            lst.set(self._track_items(tracks, offline_dim=True), keep=keep)
        for b in (self.coll_dl, self.coll_save, self.coll_more):
            b.pack_forget()
        is_pl = c["key"].startswith("pl:")
        if is_pl:
            self.coll_dl.pack(side="left", padx=px((4, 0)))
            self._coll_dl_state()
        if c["kind"] == "online" and c.get("info"):
            self.coll_save.pack(side="left", padx=px((4, 0)))
        self.coll_more.pack(side="left", padx=px((4, 0)))
        on = bool(library.offline_playable(tracks, self.saved, self.online))
        self.coll_play.set_enabled(on)
        self.coll_bar_play.set_enabled(on)
        self.coll_shuf.set_enabled(on and len(tracks) > 1)
        self.coll_more.set_enabled(not c.get("loading"))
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
        if not c or c.get("loading"):
            return
        tracks = c["tracks"]
        acts = [("Play", lambda: self.play_list(tracks, 0)),
                ("Shuffle", lambda: self.play_list(tracks, 0, shuffle=True)),
                ("Add to queue", lambda: self.enqueue(tracks))]
        if c["kind"] != "lib" or not c["key"].startswith("pl:"):
            acts.append(("Save as playlist\u2026", lambda: self.add_to_playlist(tracks)))
        if c["kind"] == "online" and c.get("info"):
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
