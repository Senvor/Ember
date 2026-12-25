"""The Library tab: likes, playlists, downloads, imports and smart offline.
Part of the App class in ui.py."""
import os
import time
import tkinter as tk
from tkinter import filedialog, ttk

import library
import playlistfile
import spotify
import storage
import widgets
from dpi import px
from ui_base import cover_of, parse_dur
from ui_list import TrackList
from widgets import CoverTile, ScrollFrame


class LibraryMixin:
    # ---------- Library ----------
    def _build_library(self):
        f = self.pages["library"] = ttk.Frame(self.page_host, style="Panel.TFrame", padding=px((10, 16, 6, 6)))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)
        self.lib_filter = ""
        self.lib_rows = []
        head = ttk.Frame(f, style="Panel.TFrame")
        inset = px((8, 12))         # headings line up with the covers in the list
        head.grid(row=0, column=0, sticky="ew", padx=inset)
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
        chips.grid(row=1, column=0, sticky="w", padx=inset, pady=px((8, 8)))
        self.lib_clear = self.icon_btn(chips, "close", lambda: self.show_library(""), "Show everything",
                                       size=30, glyph=12)
        self.lib_chip_btns = {}
        for key, txt in library.FILTERS:
            b = ttk.Button(chips, text=txt, style="Tab.TButton",
                           command=lambda k=key: self.show_library("" if self.lib_filter == k else k))
            b.pack(side="left", padx=px((0, 6)))
            self.lib_chip_btns[key] = b
        self.lib_list = TrackList(self, f, cover=44, row=60)
        self.lib_list.frame.grid(row=2, column=0, sticky="nsew")
        self.lib_list.on_activate = self._lib_activate
        self.lib_list.on_play = self._lib_play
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
            self.lib_list.focus()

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
            return {"title": r["title"], "head": True}
        img = None
        if r["kind"] in ("liked", "saved", "queue"):
            img = ("tile", r["kind"])
        elif r["kind"] == "pl":
            img = ("mosaic", [cover_of(t) for t in r["tracks"][:8]], "pl:" + r["title"])
        elif r["kind"] == "ar":
            img = ("url", cover_of(r["tracks"][0]) if r["tracks"] else "", "circle")
        elif r["kind"] == "song":
            img = ("url", cover_of(r["track"]))
        item = {"title": r["title"], "sub": r["sub"], "time": r.get("dur", ""), "img": img,
                "saved": r.get("glyph") == library.DONE_GLYPH, "open": r["kind"] != "song"}
        if r["kind"] == "song":
            tid = r["track"]["id"]
            item.update(liked=self.taste.is_liked(tid), saved=tid in self.saved, tags=["playing"]
                        if self.current and self.current["id"] == tid else [])
        return item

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
                first = next((i for i, r in enumerate(self.lib_rows) if r["kind"] != "head"), None)
                if first is not None:
                    self.lib_list.select(first)
        empty = {library.ARTISTS: ("person", "No artists yet",
                                   "Like, download or save songs and their artists gather here"),
                 library.DOWNLOADED: ("download", "Nothing downloaded yet",
                                      "You're offline, so only downloaded songs would play" if not self.online else
                                      "Download a song from its menu, or a whole playlist from its page")}
        real = [r for r in self.lib_rows if r["kind"] != "head"]
        icon, title, text = empty.get(self.lib_filter, ("library", "No playlists yet",
                                                        "Save Up next, import from Spotify, or use Add to playlist"))
        self.lib_list.empty = (icon, title, text)
        if not real and not self._lib_grid():
            self.lib_list.set([])
        few = len(real) < 4 and self.lib_filter in ("", library.PLAYLISTS) and not self.playlists
        if real and few or not real and self._lib_grid():
            self.lib_note.config(text=f"{title}. {text}")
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
        n, cover, gap = self._tile_layout(w)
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
            tile.art = self._tile_art(self._lib_row_item(r)["img"], cover, tile)
            tile.load()
            self.lib_tiles.append(tile)

    def _lib_activate(self, i):
        r = self.lib_rows[i] if i < len(self.lib_rows) else None
        if r:
            self._lib_open_row(r)

    def _lib_play(self, i):
        """The play button on a row's cover."""
        r = self.lib_rows[i]
        if r["kind"] == "queue":
            return self.toggle()        # Up next is what plays already
        self._play_row(r)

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
            if name.strip() in self.playlists and not self._confirm(
                    "Replace playlist", f"There's already a playlist called \u201c{name.strip()}\u201d. "
                    "Replace its songs with Up next?", ok="Replace"):
                return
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
        if name in self.settings.get("offline_playlists", []):
            self._mark_offline(new, True)
            job = self.pl_jobs.pop(name, None)
            if job:                    # it's downloading: carry on under the new name
                job["name"] = new
                self.pl_jobs[new] = job
            self._mark_offline(name, False)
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
        job = self.pl_jobs[name] = {"name": name}     # the name follows a rename
        for t in todo:
            self.downloading.add(t["id"])
        self.status(f"Downloading {library.songs(len(todo))} from \u201c{name}\u201d\u2026")
        self._lib_render(keep_selection=True)
        folder = storage.music_dir()

        def work():
            failed = 0
            for t in todo:
                if job["name"] not in self.settings.get("offline_playlists", []):
                    break              # its download was removed, or the playlist deleted
                try:
                    path = self.ytm.download(t["id"], folder)
                    self.events.put((self._pl_song_saved, (job["name"], t, path)))
                except Exception:
                    failed += 1
                    self.events.put((self.downloading.discard, (t["id"],)))
            return failed

        def done(failed):
            name = job["name"]
            self.pl_jobs.pop(name, None)
            for t in todo:
                self.downloading.discard(t["id"])
            if name not in self._offline_names():
                return self._lib_render(keep_selection=True)
            if not failed and any(t["id"] not in self.saved for t in self.playlists[name]):
                return self.download_playlist(name, quiet=True)   # songs added meanwhile
            self.status(f"\u201c{name}\u201d is downloaded" if not failed else
                        f"Couldn't download {library.songs(failed)} from \u201c{name}\u201d")
            self._lib_render(keep_selection=True)

        def fail(e):
            self.pl_jobs.pop(job["name"], None)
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

    def _auto_offline_now(self):
        if not getattr(self, "_offline_busy", False):
            self.status("Smart offline: getting your mixes ready\u2026")
            self._auto_offline_once()
