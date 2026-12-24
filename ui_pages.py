"""The Home and Search pages, and the page of a playlist, mix or artist.
Part of the App class in ui.py."""
import random
import time
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk

import fonts
import library
import theme
import widgets
from dpi import px
from ui_base import ACCENT, LYRIC, MOODS, TrackList, cover_of, greeting
from widgets import CoverTile, ScrollFrame, ellipsize


class PagesMixin:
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

        def failed(e):
            if self._mix_req is token:
                self.res_head.config(text=f"Couldn't search for \u201c{q}\u201d")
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
            self.res_tree.focus_set()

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
            self._focus_results()
        if not lists:
            self.res_head.config(text="No playlists found")

    def _show_results(self, tracks):
        self.view = "tracks"
        self.results = tracks
        self.res_tree.column("dur", width=px(54), minwidth=px(28))
        self.res_list.set(self._track_items(tracks))
        if tracks:
            self.res_tree.selection_set("0")
            self._focus_results()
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
