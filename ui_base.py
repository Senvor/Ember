"""What every part of the window shares: colours, small helpers and the song list."""
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import fonts
from dpi import px
from widgets import menu_events
from ytm import art_url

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


def art_key(t):
    """What a song's big cover is kept under: its thumb, or the video's own picture."""
    return (t or {}).get("thumb") or cover_of(t)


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
