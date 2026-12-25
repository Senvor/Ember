"""The song list: search results, playlists, the Library and Up next.

Drawn on one canvas, and only the rows on screen exist, so a list of a thousand songs
opens as fast as one of ten and loads only the covers you can see. A row shows the
cover, the title over the artist, small heart / downloaded marks and the time.
"""
import sys
import time
import tkinter as tk
from bisect import bisect_right
from tkinter import ttk
from types import SimpleNamespace

import covers
import fonts
import skin
from dpi import px
from widgets import BEAT, Beat, Glide, RoundBox, _mix, ellipsize, menu_events, text_width, wheel_px

ICON = {"liked": "heart", "saved": "check", "downloading": "download"}


class _Row:
    """The canvas items of one row on screen, used again for another song as the list scrolls."""

    def __init__(self, cv, radius):
        def img(anchor="center"):
            return cv.create_image(0, 0, anchor=anchor, state="hidden")

        def text(anchor):
            return cv.create_text(0, 0, anchor=anchor, state="hidden")
        self.box = RoundBox(cv, radius)
        self.cover, self.g1, self.g2 = img("nw"), img("nw"), img("nw")
        self.veil = img("nw")
        self.bars = [cv.create_rectangle(0, 0, 0, 0, width=0, state="hidden") for _ in range(3)]
        self.act = img()
        self.title, self.sub, self.time = text("w"), text("w"), text("e")
        self.marks = [img(), img()]
        self.more = img()
        self.all = [self.cover, self.g1, self.g2, self.veil, *self.bars, self.act, self.title, self.sub,
                    self.time, *self.marks, self.more]
        self.i = self.sig = self.art = None
        self.bouncing = False
        self.ph = {}            # the pictures on show: Tk drops one nobody holds


class TrackList:
    """Double-click or Enter plays, a click on the cover does too, and right-click (or the
    dots at the end of the row) opens the menu. Rows marked `open` open with one click.

    An item is a dict: title, sub, time, img, and optionally liked / saved / downloading,
    `head` (a small heading), `open`, and tags ("playing", "off" for a song that can't play)."""

    OVER = 2                    # rows kept ready above and below the view

    def __init__(self, app, parent, cover=40, row=56, bar=True, inset=0):
        self.app, self.cover, self.row_h, self.head_h = app, px(cover), px(row), px(38)
        self.inset = px(inset)                  # free space left and right of the rows
        self.pad = self.inset + px(8)           # where covers start
        self.edge = self.inset + (px(12) if bar else 0)
        f = self.frame = ttk.Frame(parent, style="Panel.TFrame")
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        cv = self.canvas = tk.Canvas(f, bd=0, highlightthickness=0, takefocus=1, bg=app.pal["PANEL"])
        cv.grid(row=0, column=0, sticky="nsew")
        self.sb = ttk.Scrollbar(f, orient="vertical", command=self._drag_bar) if bar else None
        cv.configure(yscrollcommand=self._scrolled)
        self.glide = Glide(cv, lambda: self.total)
        self.glide.moved = self._sync
        self.items, self.tops, self.total = [], [], 0
        self.rows, self.sel, self.hov, self.zone, self.focused = {}, None, None, None, False
        self.spare = []
        self.top, self.top_h, self.on_top = None, 0, None     # a header that scrolls away with the rows
        self.empty = None                       # (icon, title, text) shown when there are no items
        self._note, self._note_ph, self._bar_at = [], None, None
        self.c, self.gen, self.beat = self._colors(app.pal), 0, None
        self.on_activate = self.on_menu = self.on_play = self.on_move = None
        self._press_at, self._acted, self._dragging = None, 0.0, False
        self._bind()
        BEAT.show(self, self._beat)

    # ---------- colours ----------
    @staticmethod
    def _colors(p, bg=None):
        c = dict(bg=p["PANEL"], hover=p["HOVER"], sel=p["SEL"], ghost=p["CARD"], fg=p["FG"], dim=p["DIM"],
                 faint=p["FAINT"], accent=p["ACCENT"])
        if bg:      # on the full player's own colour
            c.update(bg=bg, hover=_mix(bg, "#ffffff", 0.08), sel=_mix(bg, "#ffffff", 0.13),
                     ghost=_mix(bg, "#ffffff", 0.08), dim="#d6d6d6", faint=_mix(bg, "#ffffff", 0.5))
        return c

    def restyle(self, p, bg=None):
        self.c = self._colors(p, bg)
        self.canvas.config(bg=self.c["bg"])
        self.gen += 1
        self._sync()
        self._show_note()

    # ---------- the header above the rows ----------
    def set_top(self, widget, on_top=None):
        """A widget (a child of .canvas) that sits above the first row and scrolls with it.
        on_top(y) is told how far the list is scrolled."""
        self.top, self.on_top = widget, on_top
        self._top_item = self.canvas.create_window(0, 0, window=widget, anchor="nw")

        def sized(e):
            if e.height != self.top_h and e.height > 1:
                self.top_h = e.height
                self._measure()
                self._sync()
        widget.bind("<Configure>", sized, add="+")

    # ---------- content ----------
    def set(self, items, keep=False):
        """Show these items. keep: same list, a few changes: stay where we are."""
        for it in items:        # no empty boxes for emoji the installed fonts lack
            for k in ("title", "sub"):
                it[k] = fonts.safe(it.get(k) or "")
        self.items = items
        if not keep:
            self.sel = None
            self.glide.stop()
        elif self.sel is not None and self.sel >= len(items):
            self.sel = len(items) - 1 if items else None
        self.hov = self.zone = None
        self._measure()
        if not keep:
            self.canvas.yview_moveto(0)
        self._sync()
        self._show_note()

    def loading(self, n=8):
        """Grey shapes where the songs will be."""
        self.set([{"ghost": True} for _ in range(n)])

    def _height(self, it):
        return self.head_h if it.get("head") else self.row_h

    def _measure(self):
        y, self.tops = self.top_h, []
        for it in self.items:
            self.tops.append(y)
            y += self._height(it)
        self.total = y + (self.pad if self.items else 0)
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.total = max(self.total, 1)
        self.canvas.configure(scrollregion=(0, 0, w, max(self.total, h)))

    # ---------- scrolling ----------
    def _drag_bar(self, *a):
        self.glide.stop()
        self.canvas.yview(*a)
        self._sync()

    def _scrolled(self, a, b):
        if self.sb:
            self.sb.set(a, b)
            self._place_bar()
        self._sync()

    def _place_bar(self):
        """The scrollbar lies over the right edge, beside the rows only: it starts under
        whatever part of the header is still showing."""
        view = self.canvas.winfo_height()
        y = px(4) + max(0, int(self.top_h - self.canvas.canvasy(0)))
        at = None if self.total <= view or view - y < px(40) else (y, view - y - px(4))
        if at != self._bar_at:
            self._bar_at = at
            if at:
                self.sb.place(relx=1.0, y=at[0], height=at[1], anchor="ne")
            else:
                self.sb.place_forget()

    def _wheel(self, e):
        if self.total > self.canvas.winfo_height():
            self.glide.by(wheel_px(e))
        return "break"

    def see(self, i, top=False):
        """Scroll just enough to show row i (top: put it at the top of the view)."""
        if not 0 <= i < len(self.items):
            return
        y, h, view = self.tops[i], self._height(self.items[i]), self.canvas.winfo_height()
        now = self.canvas.canvasy(0)
        if top:
            to = min(y, max(0, self.total - view))
        elif y < now:
            to = 0 if i == 0 or (i == 1 and self.items[0].get("head")) else y
        elif y + h > now + view:
            to = y + h - view
        else:
            return
        self.glide.stop()
        self.canvas.yview_moveto(to / max(1, self.total, view))
        self._sync()

    # ---------- drawing ----------
    def _sync(self):
        """Put rows where the view is; a row that still shows the same thing is left alone."""
        cv = self.canvas
        try:
            y0, h = cv.canvasy(0), cv.winfo_height()
        except tk.TclError:
            return
        if self.on_top:
            self.on_top(y0)
        if self.sb and self.top_h:
            self._place_bar()
        n = len(self.items)
        first = max(0, bisect_right(self.tops, y0) - 1 - self.OVER) if n else 0
        last = min(n, bisect_right(self.tops, y0 + h) + self.OVER) if n else 0
        for i in [i for i in self.rows if not first <= i < last]:
            self.spare.append(self.rows.pop(i))
        for i in range(first, last):
            row = self.rows.get(i)
            if row is None:
                row = self.rows[i] = self.spare.pop() if self.spare else _Row(cv, px(8))
            self._draw(row, i)
        for row in self.spare:
            if row.i is not None:
                row.i = row.sig = row.art = None
                row.bouncing = False
                row.box.hide()
                for item in row.all:
                    cv.itemconfigure(item, state="hidden")
                row.ph.clear()

    def _draw(self, row, i):
        cv, it, c = self.canvas, self.items[i], self.c
        w = cv.winfo_width() - self.edge
        tags = it.get("tags", ())
        playing, off = "playing" in tags, "off" in tags
        hov, sel = i == self.hov, i == self.sel
        zone = self.zone if hov else None
        going = playing and self.app._is_playing()
        sig = (i, self.tops[i], w, it.get("title"), it.get("sub"), it.get("time"), it.get("liked"), it.get("saved"),
               it.get("downloading"), playing, off, going, hov, zone, sel, sel and self.focused, self.gen,
               it.get("ghost"), it.get("head"))
        back = c["bg"]
        if sel:
            back = c["sel"] if self.focused else _mix(c["bg"], c["sel"], 0.6)
        if hov:
            back = _mix(back, "#ffffff", 0.04) if sel else c["hover"]
        self._art(row, it, back)
        if sig == row.sig:
            return
        row.i, row.sig = i, sig
        y, h, cov, pad = self.tops[i], self._height(it), self.cover, self.pad
        mid = y + h // 2

        def show(item, x, yy, **kw):
            cv.coords(item, x, yy)
            cv.itemconfigure(item, state="normal", **kw)

        def hide(*items):
            for item in items:
                cv.itemconfigure(item, state="hidden")

        if it.get("head") or it.get("ghost"):
            row.box.hide()
            hide(*row.all)
            row.bouncing = False
            if it.get("head"):
                show(row.title, pad, y + h - px(12), text=it["title"], fill=c["dim"], font=fonts.semi(9))
            else:
                a = skin.box_photo(cv, cov, cov, covers.radius(cov), c["ghost"])
                b = skin.box_photo(cv, px(150 + 37 * i % 90), px(10), px(5), c["ghost"])
                d = skin.box_photo(cv, px(80 + 53 * i % 60), px(8), px(4), c["ghost"])
                row.ph["ghost"] = (a, b, d)
                show(row.cover, pad, mid - cov // 2, image=a)
                show(row.g1, pad + cov + px(12), mid - px(12), image=b)
                show(row.g2, pad + cov + px(12), mid + px(6), image=d)
            return
        hide(row.g1, row.g2)
        if back != c["bg"]:
            row.box.put(self.inset, y + 1, w, y + h - 1, back)
        else:
            row.box.hide()
        cy = mid - cov // 2
        show(row.cover, pad, cy)

        # over the cover: play / pause under the pointer, bouncing bars on the playing song
        circle = (it.get("img") or ("",))[-1] == "circle"
        over = hov and self.on_play is not None and not off
        if over or playing:
            v = row.ph["veil"] = skin.box_photo(cv, cov, cov, cov / 2 if circle else covers.radius(cov),
                                                "#000000", 0.6 if zone == "cover" or playing else 0.45)
            show(row.veil, pad, cy, image=v)
        else:
            hide(row.veil)
        if over:
            a = row.ph["act"] = skin.icon_photo(cv, "pause" if going else "play", px(18), "#ffffff", box=px(26))
            show(row.act, pad + cov // 2 + (0 if going else px(1)), mid, image=a)
        else:
            hide(row.act)
        row.bouncing = playing and not over
        if row.bouncing:
            for b in row.bars:
                cv.itemconfigure(b, state="normal", fill=c["accent"])
            self._bars(row, self.beat if going else None)
        else:
            hide(*row.bars)

        # right side, from the edge inwards: the time (or the dots under the pointer), then marks
        right = w - px(14)
        t = it.get("time") or ""
        tw = max(text_width(t, fonts.mono(9)) if t else 0, px(24) if self.on_menu else 0)
        if hov and self.on_menu:
            m = row.ph["more"] = skin.icon_photo(cv, "more", px(18), c["fg"] if zone == "more" else c["dim"],
                                                 box=px(26), bg=back)
            show(row.more, right - px(12), mid, image=m)
            hide(row.time)
        else:
            hide(row.more)
            if t:
                show(row.time, right, mid, text=t, fill=c["faint"] if off else c["dim"], font=fonts.mono(9))
            else:
                hide(row.time)
        x = right - tw - px(10)
        marks = [k for k in ("saved", "downloading", "liked") if it.get(k)][:2 if w >= px(260) else 0]
        for item, k in zip(row.marks, marks + [None, None]):
            if k is None:
                hide(item)
                continue
            m = row.ph[k] = skin.icon_photo(cv, ICON[k], px(13), c["accent"] if k == "liked" else c["dim"],
                                            box=px(18), bg=back)
            show(item, x - px(9), mid, image=m)
            x -= px(20)

        # title over the artist
        tx = pad + cov + px(12)
        room = max(px(40), x - tx - px(6))
        fg = c["faint"] if off else c["accent"] if playing else c["fg"]
        sub = it.get("sub") or ""
        show(row.title, tx, mid - px(9) if sub else mid, text=ellipsize(it["title"], fonts.semi(10), room),
             fill=fg, font=fonts.semi(10))
        if sub:
            show(row.sub, tx, mid + px(10), text=ellipsize(sub, fonts.ui(9), room),
                 fill=c["faint"] if off else c["dim"], font=fonts.ui(9))
        else:
            hide(row.sub)

    def _art(self, row, it, back):
        """The row's cover: now if it's ready, else a blank one until it lands.
        back: the row's colour, painted into the cover's corners."""
        img = it.get("img")
        if it.get("head") or it.get("ghost"):
            row.art = None
            return
        kind = img[0] if img else "tile"
        key = (kind, str(img[1:]) if img else "", back)
        if key == row.art:
            return
        row.art = key
        cv, cc, size = self.canvas, self.app.covers, self.cover
        shape = img[2] if kind == "url" and len(img) > 2 else "round"

        def deliver(ph):
            if row.art == key:
                try:
                    cv.itemconfigure(row.cover, image=ph)
                    row.ph["cover"] = ph
                except tk.TclError:
                    pass
        if kind == "tile":
            ph = cc.tile(img[1] if img else "blank", size, bg=back)
        elif kind == "mosaic":
            ph = cc.mosaic(img[1], size, deliver, key=img[2] if len(img) > 2 else None, bg=back)
        else:
            ph = cc.get(img[1], size, deliver, shape=shape, bg=back)
        deliver(ph or cc.tile("blank", size, shape, back))

    def _bars(self, row, n):
        cov, w, gap = self.cover, max(2, px(3)), max(1, px(2))
        full = cov * 0.4
        x = self.pad + (cov - 3 * w - 2 * gap) // 2
        base = self.tops[row.i] + self._height(self.items[row.i]) // 2 + full / 2
        for b, k in zip(row.bars, [0.25] * 3 if n is None else Beat.heights(n, 3)):
            self.canvas.coords(b, x, base - max(px(2), k * full), x + w, base)
            x += w + gap

    def _beat(self, n):
        changed = (n is None) != (self.beat is None)
        self.beat = n
        for row in list(self.rows.values()):
            if row.bouncing and row.i is not None and row.i < len(self.items):
                if not self.canvas.winfo_viewable():
                    return
                self._bars(row, n)
        if changed:
            self._sync()

    def _show_note(self):
        """What an empty list says instead of rows."""
        cv = self.canvas
        for i in self._note:
            cv.delete(i)
        self._note = []
        if self.items or not self.empty:
            return
        icon, title, text = self.empty
        w, h = cv.winfo_width(), cv.winfo_height()
        room = min(px(420), w - px(40))
        if room < px(80):
            return
        cx, y = w // 2, self.top_h + max(px(20), int((h - self.top_h) * 0.4) - px(60))
        box = px(64)

        def make():
            im = skin.tinted(skin.disc_mask(box, box - 1), self.c["ghost"])
            im.paste(skin.rgb(self.c["dim"]) + (255,), (0, 0), skin.icon_mask(icon, box, px(28)))
            return im
        self._note_ph = skin.photo(cv, ("note", icon, box, self.c["ghost"], self.c["dim"]), make)
        self._note = [cv.create_image(cx, y, image=self._note_ph, anchor="n")]
        a = cv.create_text(cx, y + box + px(14), text=title, anchor="n", fill=self.c["fg"], font=fonts.semi(12),
                           width=room, justify="center")
        y2 = cv.bbox(a)[3] + px(4)
        self._note += [a, cv.create_text(cx, y2, text=text, anchor="n", fill=self.c["dim"], font=fonts.ui(10),
                                         width=room, justify="center")]

    # ---------- selection ----------
    def selected(self):
        return self.sel

    def select(self, i, see=False):
        self.sel = i if i is not None and 0 <= i < len(self.items) else None
        self._sync()
        if see and self.sel is not None:
            self.see(self.sel)

    def focus(self):
        self.canvas.focus_set()

    def row_at(self, y):
        """The item under y (in the canvas's own pixels), or None."""
        y = self.canvas.canvasy(y)
        if not self.items or y < self.tops[0] or y >= self.tops[-1] + self._height(self.items[-1]):
            return None
        i = bisect_right(self.tops, y) - 1
        return None if self.items[i].get("head") or self.items[i].get("ghost") else i

    def _hit(self, e):
        i = self.row_at(e.y)
        if i is None:
            return None, None
        if self.on_play and e.x < self.pad + self.cover + px(4) and "off" not in self.items[i].get("tags", ()):
            return i, "cover"
        if self.on_menu and e.x > self.canvas.winfo_width() - self.edge - px(46):
            return i, "more"
        return i, None

    # ---------- mouse and keys ----------
    def _bind(self):
        cv = self.canvas

        def resized(e):
            self._measure()
            self._sync()
            self._show_note()
            if self.top is not None:
                cv.itemconfigure(self._top_item, width=e.width)
        cv.bind("<Configure>", resized)
        cv.bind("<Motion>", self._motion)
        cv.bind("<Leave>", lambda e: self._hover(None, None))
        cv.bind("<ButtonPress-1>", self._press)
        cv.bind("<B1-Motion>", self._drag)
        cv.bind("<ButtonRelease-1>", self._release)
        cv.bind("<Double-1>", self._double)
        for ev in menu_events():
            cv.bind(ev, self._menu)
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            cv.bind(ev, self._wheel)
        for on, ev in ((True, "<FocusIn>"), (False, "<FocusOut>")):
            cv.bind(ev, lambda e, on=on: self._focus(on))
        for key, step in (("Up", -1), ("Down", 1), ("Prior", -8), ("Next", 8), ("Home", -10 ** 6), ("End", 10 ** 6)):
            cv.bind(f"<{key}>", lambda e, d=step: self._step(e, d))
        cv.bind("<Return>", self._enter)
        cv.bind("<KP_Enter>", self._enter)
        for ev in ("<Shift-F10>", "<App>" if sys.platform == "win32" else "<Menu>"):
            try:
                cv.bind(ev, self._menu_key)
            except tk.TclError:
                pass            # this keyboard has no such key

    def _focus(self, on):
        self.focused = on
        self._sync()

    def _hover(self, i, zone):
        if (i, zone) != (self.hov, self.zone):
            self.hov, self.zone = i, zone
            self.canvas.config(cursor="hand2" if zone or (i is not None and self.items[i].get("open")) else "")
            self._sync()

    def _motion(self, e):
        self._hover(*self._hit(e))

    def _settled(self):
        """A page that just opened under the pointer: the end of the click that opened it isn't for us."""
        return time.monotonic() - getattr(self.app, "_page_at", 0.0) > 0.35

    def _press(self, e):
        self.canvas.focus_set()
        i, zone = self._hit(e)
        self._press_at = (i, zone, e.y) if i is not None and self._settled() else None
        self._dragging = False
        if self._press_at and zone != "cover":
            self.select(i)

    def _drag(self, e):
        if not self.on_move or not self._press_at:
            return
        i, zone, y = self._press_at
        if not self._dragging and abs(e.y - y) < px(6):
            return
        self._dragging = True
        h = self.canvas.winfo_height()
        if e.y < px(20) or e.y > h - px(20):        # dragged to the edge: the list follows
            self.glide.by(px(24) if e.y > h // 2 else -px(24))
        j = self.row_at(max(0, min(h - 1, e.y)))
        if j is not None and j != i:
            self.on_move(i, j)
            self._press_at = (j, zone, e.y)
            self.select(j)

    def _release(self, e):
        at, self._press_at = self._press_at, None
        if not at or self._dragging:
            self._dragging = False
            return
        i, zone = self._hit(e)
        if (i, zone) != at[:2] or time.monotonic() - self._acted < 0.4:
            return
        if zone == "cover":
            self._acted = time.monotonic()
            if "playing" in self.items[i].get("tags", ()):
                self.app.toggle()
                self._sync()
            else:
                self.on_play(i)
        elif zone == "more":
            self.on_menu(i, e)
        elif self.items[i].get("open") and self.on_activate:
            self._acted = time.monotonic()
            self.on_activate(i)

    def _double(self, e):
        i, zone = self._hit(e)
        if i is not None and zone is None and not self.items[i].get("open") and self._settled() and self.on_activate:
            self.select(i)
            self.on_activate(i)

    def _menu(self, e):
        i = self.row_at(e.y)
        if i is not None:
            self.canvas.focus_set()
            self.select(i)
            if self.on_menu:
                self.on_menu(i, e)
        return "break"

    def _menu_key(self, e):
        if self.sel is not None and self.on_menu:
            self.see(self.sel)
            cv = self.canvas
            y = int(self.tops[self.sel] + self.row_h // 2 - cv.canvasy(0))
            self.on_menu(self.sel, SimpleNamespace(x_root=cv.winfo_rootx() + px(80), y_root=cv.winfo_rooty() + y))
        return "break"

    def _enter(self, e):
        if self.sel is not None and self.on_activate:
            self.on_activate(self.sel)
        return "break"

    def _step(self, e, d):
        if e.state & 4:             # Ctrl + arrows belong to the player
            return None
        ok = [i for i, it in enumerate(self.items) if not it.get("head") and not it.get("ghost")]
        if ok:
            at = bisect_right(ok, self.sel) - 1 if self.sel is not None else (-1 if d > 0 else len(ok))
            self.select(ok[max(0, min(len(ok) - 1, at + d))], see=True)
        return "break"

