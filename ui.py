"""Tkinter UI. All network work runs in background threads; results come back
to the Tk thread through a queue polled every 50 ms, so the window never freezes.
"""
import io
import os
import queue
import threading
import tkinter as tk
import urllib.request
from tkinter import ttk, simpledialog, messagebox

from PIL import Image, ImageTk

import storage
from player import Player
from ytm import YTM

BG, PANEL, CARD = "#121212", "#1b1b1b", "#242424"
FG, DIM, ACCENT = "#eaeaea", "#9a9a9a", "#ff6a1a"
FONT = ("Segoe UI", 10)
ART = 120


def fmt(sec):
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Ember")
        try:
            icon = os.path.join(storage.BASE, "assets", "logo-64.png")
            self._icon = tk.PhotoImage(file=icon)
            self.root.iconphoto(True, self._icon)
        except tk.TclError:
            pass  # missing icon is fine
        self.settings = storage.load_settings()
        self.playlists = storage.load_playlists()
        self.root.geometry(self.settings["geometry"])
        self.root.minsize(760, 480)
        self.root.configure(bg=BG)

        self.ytm = YTM()
        self.events = queue.Queue()
        self.player = Player(on_end=lambda: self.events.put((self.next, ())))
        self.player.set_volume(self.settings["volume"])

        self.results = []
        self.queue = list(self.settings.get("queue", []))
        self.index = -1
        self.current = None
        self.art_cache = {}
        self.seeking = False

        self._style()
        self._build()
        self._keys()
        self._refresh_queue()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(50, self._pump)
        self.root.after(500, self._tick)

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
    def _style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, font=FONT, borderwidth=0)
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("Card.TFrame", background=CARD)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Panel.TLabel", background=PANEL)
        s.configure("Card.TLabel", background=CARD)
        s.configure("Dim.TLabel", background=PANEL, foreground=DIM)
        s.configure("CardDim.TLabel", background=CARD, foreground=DIM)
        s.configure("Title.TLabel", background=CARD, font=("Segoe UI Semibold", 12))
        s.configure("Head.TLabel", background=PANEL, foreground=DIM,
                    font=("Segoe UI Semibold", 9))
        s.configure("TButton", background=CARD, foreground=FG, padding=(10, 5),
                    relief="flat", focusthickness=0)
        s.map("TButton", background=[("active", "#333333")])
        s.configure("Accent.TButton", background=ACCENT, foreground="#000000",
                    font=("Segoe UI Semibold", 11), padding=(14, 6))
        s.map("Accent.TButton", background=[("active", "#ff8a3d")])
        s.configure("TEntry", fieldbackground=CARD, foreground=FG,
                    insertcolor=FG, padding=6)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                    foreground=FG, rowheight=26, borderwidth=0)
        s.map("Treeview", background=[("selected", "#2e2e2e")],
              foreground=[("selected", ACCENT)])
        s.configure("Treeview.Heading", background=PANEL, foreground=DIM,
                    relief="flat", font=("Segoe UI Semibold", 9))
        s.map("Treeview.Heading", background=[("active", PANEL)])
        s.configure("Horizontal.TScale", background=PANEL, troughcolor="#3a3a3a")
        s.configure("Vertical.TScrollbar", background=PANEL, troughcolor=PANEL,
                    arrowcolor=DIM)

    def _build(self):
        r = self.root
        r.columnconfigure(0, weight=3)
        r.columnconfigure(1, weight=2)
        r.rowconfigure(0, weight=1)

        # Left: search + results
        left = ttk.Frame(r, style="Panel.TFrame", padding=10)
        left.grid(row=0, column=0, sticky="nsew", padx=(10, 5), pady=(10, 5))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(left, textvariable=self.search_var)
        self.search_entry.grid(row=0, column=0, sticky="ew")
        self.search_entry.bind("<Return>", lambda e: self.search())
        ttk.Button(left, text="Search", command=self.search).grid(row=0, column=1, padx=(6, 0))
        ttk.Label(left, text="RESULTS", style="Head.TLabel").grid(
            row=1, column=0, sticky="w", pady=(10, 4))
        res_frame, self.res_tree = self._tree(left, ("title", "artist", "dur"))
        res_frame.grid(row=2, column=0, columnspan=2, sticky="nsew")
        self.res_tree.bind("<Double-1>", lambda e: self.play_result())
        self.res_tree.bind("<Return>", lambda e: self.play_result())
        btns = ttk.Frame(left, style="Panel.TFrame")
        btns.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(btns, text="Play", command=self.play_result).pack(side="left")
        ttk.Button(btns, text="Add to queue", command=self.add_selected).pack(side="left", padx=6)
        ttk.Button(btns, text="Add to playlist", command=self.add_to_playlist).pack(side="left")

        # Right: now playing + queue
        right = ttk.Frame(r, style="Panel.TFrame", padding=10)
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 10), pady=(10, 5))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        card = ttk.Frame(right, style="Card.TFrame", padding=10)
        card.grid(row=0, column=0, sticky="ew")
        card.columnconfigure(1, weight=1)
        # Blank placeholder so the label is sized in pixels, not characters.
        self.blank_art = tk.PhotoImage(width=ART, height=ART)
        self.art_label = tk.Label(card, bg="#333333", image=self.blank_art, bd=0)
        self.art_label.grid(row=0, column=0, rowspan=2)
        self.np_title = ttk.Label(card, text="Nothing playing", style="Title.TLabel",
                                  wraplength=200)
        self.np_title.grid(row=0, column=1, sticky="sw", padx=10)
        self.np_artist = ttk.Label(card, text="Search for a song", style="CardDim.TLabel",
                                   wraplength=200)
        self.np_artist.grid(row=1, column=1, sticky="nw", padx=10)

        qhead = ttk.Frame(right, style="Panel.TFrame")
        qhead.grid(row=1, column=0, sticky="ew", pady=(10, 4))
        ttk.Label(qhead, text="QUEUE", style="Head.TLabel").pack(side="left")
        for txt, cmd in (("Clear", self.clear_queue), ("Down", lambda: self.move(1)),
                         ("Up", lambda: self.move(-1)), ("Remove", self.remove)):
            ttk.Button(qhead, text=txt, command=cmd).pack(side="right", padx=(4, 0))
        q_frame, self.q_tree = self._tree(right, ("title", "artist"))
        q_frame.grid(row=2, column=0, sticky="nsew")
        self.q_tree.bind("<Double-1>", lambda e: self.play_queue_item())
        pl = ttk.Frame(right, style="Panel.TFrame")
        pl.grid(row=3, column=0, sticky="w", pady=(6, 0))
        ttk.Button(pl, text="Save queue as playlist", command=self.save_playlist).pack(side="left")
        ttk.Button(pl, text="Open playlist", command=self.open_playlist).pack(side="left", padx=6)

        # Bottom: player bar
        bar = ttk.Frame(r, style="Panel.TFrame", padding=(10, 8))
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(5, 10))
        bar.columnconfigure(4, weight=1)
        ttk.Button(bar, text="\u23ee", width=3, command=self.prev).grid(row=0, column=0)
        self.play_btn = ttk.Button(bar, text="\u25b6", width=3, style="Accent.TButton",
                                   command=self.toggle)
        self.play_btn.grid(row=0, column=1, padx=6)
        ttk.Button(bar, text="\u23ed", width=3, command=self.next).grid(row=0, column=2)
        self.pos_lbl = ttk.Label(bar, text="0:00", style="Dim.TLabel", width=6, anchor="e")
        self.pos_lbl.grid(row=0, column=3, padx=(12, 6))
        self.seek_var = tk.DoubleVar()
        self.seek = ttk.Scale(bar, from_=0, to=100, variable=self.seek_var)
        self.seek.grid(row=0, column=4, sticky="ew")
        self.seek.bind("<ButtonPress-1>", lambda e: setattr(self, "seeking", True))
        self.seek.bind("<ButtonRelease-1>", self._seek_release)
        self.dur_lbl = ttk.Label(bar, text="0:00", style="Dim.TLabel", width=6)
        self.dur_lbl.grid(row=0, column=5, padx=(6, 12))
        ttk.Label(bar, text="\U0001f50a", style="Dim.TLabel").grid(row=0, column=6)
        self.vol_var = tk.DoubleVar(value=self.settings["volume"])
        ttk.Scale(bar, from_=0, to=100, length=110, variable=self.vol_var,
                  command=lambda v: self.player.set_volume(float(v))).grid(row=0, column=7, padx=4)

        self.status_var = tk.StringVar(value="Ready")
        tk.Label(r, textvariable=self.status_var, bg=BG, fg=DIM, anchor="w",
                 font=("Segoe UI", 9)).grid(row=2, column=0, columnspan=2, sticky="ew",
                                             padx=12, pady=(0, 6))

    def _tree(self, parent, cols):
        frame = ttk.Frame(parent, style="Panel.TFrame")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        t = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        names = {"title": "Title", "artist": "Artist", "dur": "Time"}
        for c in cols:
            t.heading(c, text=names[c], anchor="w")
            t.column(c, anchor="w", width=60 if c == "dur" else 160,
                     stretch=c != "dur")
        sb = ttk.Scrollbar(frame, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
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
        r.bind("<Control-f>", lambda e: (self.search_entry.focus_set(),
                                         self.search_entry.select_range(0, "end")))

    # ---------- search ----------
    def search(self):
        q = self.search_var.get().strip()
        if not q:
            return
        self.status(f"Searching \u201c{q}\u201d\u2026")
        self.run_bg(self.ytm.search, (q,), done=self._show_results)

    def _show_results(self, tracks):
        self.results = tracks
        self.res_tree.delete(*self.res_tree.get_children())
        for i, t in enumerate(tracks):
            self.res_tree.insert("", "end", iid=str(i),
                                 values=(t["title"], t["artist"], t["duration"]))
        if tracks:
            self.res_tree.selection_set("0")
            self.res_tree.focus_set()
        self.status(f"{len(tracks)} songs" if tracks else "No results")

    def _selected_result(self):
        sel = self.res_tree.selection()
        return self.results[int(sel[0])] if sel else None

    # ---------- queue ----------
    def _refresh_queue(self):
        self.q_tree.delete(*self.q_tree.get_children())
        for i, t in enumerate(self.queue):
            mark = "\u25b6 " if i == self.index else ""
            self.q_tree.insert("", "end", iid=str(i), values=(mark + t["title"], t["artist"]))

    def add_selected(self):
        t = self._selected_result()
        if t:
            self.queue.append(t)
            self._refresh_queue()
            self.status(f"Queued: {t['title']}")

    def play_result(self):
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
        self.current = t
        self._refresh_queue()
        self.np_title.config(text=t["title"])
        self.np_artist.config(text=t["artist"])
        self.play_btn.config(text="\u23f8")
        self.status(f"Loading {t['title']}\u2026")
        self._load_art(t)
        tid = t["id"]

        def done(url):
            if self.current and self.current["id"] == tid:
                self.player.play(url)
                self.status(f"Playing {t['title']}")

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

    def toggle(self):
        if self.current is None:
            if self.queue:
                self.play_index(max(self.index, 0))
            return
        self.player.toggle()
        self.play_btn.config(text="\u25b6" if self.player.paused else "\u23f8")

    def next(self):
        if self.index + 1 < len(self.queue):
            self.play_index(self.index + 1)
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

    def prev(self):
        if self.player.position() > 3 or self.index <= 0:
            self.player.seek(0)
        else:
            self.play_index(self.index - 1)

    def _seek_release(self, e):
        dur = self.player.duration()
        if dur:
            self.player.seek(self.seek_var.get() / 100 * dur)
        self.seeking = False

    def _tick(self):
        # Two updates a second keeps CPU near zero.
        try:
            pos, dur = self.player.position(), self.player.duration()
            self.pos_lbl.config(text=fmt(pos))
            self.dur_lbl.config(text=fmt(dur))
            if dur and not self.seeking:
                self.seek_var.set(pos / dur * 100)
        except Exception:
            pass
        self.root.after(500, self._tick)

    # ---------- album art ----------
    def _load_art(self, t):
        url = t.get("thumb")
        if not url:
            self.art_label.config(image=self.blank_art)
            return
        if url in self.art_cache:
            self.art_label.config(image=self.art_cache[url])
            return

        def fetch():
            data = urllib.request.urlopen(url, timeout=10).read()
            img = Image.open(io.BytesIO(data)).convert("RGB")
            img.thumbnail((ART, ART))  # resize once, cache the result
            return img

        def show(img):
            photo = ImageTk.PhotoImage(img)
            if len(self.art_cache) > 50:
                self.art_cache.clear()
            self.art_cache[url] = photo
            if self.current is t:
                self.art_label.config(image=photo)
        self.run_bg(fetch, done=show, fail=lambda e: None)

    # ---------- playlists ----------
    def add_to_playlist(self):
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
        win.geometry("280x320")
        lb = tk.Listbox(win, bg=PANEL, fg=FG, selectbackground="#2e2e2e",
                        selectforeground=ACCENT, borderwidth=0, highlightthickness=0,
                        font=FONT)
        for n in self.playlists:
            lb.insert("end", f"{n}  ({len(self.playlists[n])})")
        lb.pack(fill="both", expand=True, padx=8, pady=8)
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
        row.pack(pady=(0, 8))
        ttk.Button(row, text="Play", command=lambda: load(True)).pack(side="left")
        ttk.Button(row, text="Load", command=lambda: load(False)).pack(side="left", padx=4)
        ttk.Button(row, text="Delete", command=delete).pack(side="left")
        lb.bind("<Double-1>", lambda e: load(True))

    # ---------- lifecycle ----------
    def quit(self):
        self.settings.update(volume=int(self.vol_var.get()),
                             geometry=self.root.geometry(),
                             queue=self.queue[-200:])
        try:
            storage.save_settings(self.settings)
        finally:
            self.player.close()
            self.root.destroy()

    def run(self):
        self.root.mainloop()
