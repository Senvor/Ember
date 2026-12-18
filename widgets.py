"""Neon slider and a tiny equalizer, drawn on Tk canvases.

ttk.Scale only steps when you click its track and its handle is hard to grab,
so Ember draws its own. Clicking jumps straight to that spot, dragging follows
the mouse, and the wheel nudges by 5.
"""
import tkinter as tk

from dpi import px


def _mix(a, b, t):
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(ca, cb))


class NeonSlider(tk.Canvas):
    def __init__(self, parent, variable, accent, track, bg, command=None,
                 on_press=None, on_release=None, length=120, height=18):
        super().__init__(parent, width=px(length), height=px(height), bg=bg, bd=0,
                         highlightthickness=0, cursor="hand2")
        self.var, self.accent, self.track = variable, accent, track
        self.command, self.on_press, self.on_release = command, on_press, on_release
        self.dragging = False
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<MouseWheel>", self._wheel)          # Windows
        self.bind("<Button-4>", lambda e: self._nudge(5))  # Linux
        self.bind("<Button-5>", lambda e: self._nudge(-5))
        self.bind("<Enter>", lambda e: self.redraw(hover=True))
        self.bind("<Leave>", lambda e: self.redraw())
        variable.trace_add("write", lambda *a: self.redraw())

    def recolor(self, bg, track):
        self.track = track
        self.config(bg=bg)
        self.redraw()

    def _value_at(self, x):
        m = px(5)
        w = max(self.winfo_width() - 2 * m, 1)
        return max(0.0, min(100.0, (x - m) / w * 100))

    def _set(self, v):
        self.var.set(v)
        if self.command:
            self.command(v)

    def _press(self, e):
        self.dragging = True
        if self.on_press:
            self.on_press()
        self._set(self._value_at(e.x))

    def _drag(self, e):
        if self.dragging:
            self._set(self._value_at(e.x))

    def _release(self, e):
        self.dragging = False
        self._set(self._value_at(e.x))
        if self.on_release:
            self.on_release()

    def _nudge(self, d):
        self._set(max(0.0, min(100.0, self.var.get() + d)))

    def _wheel(self, e):
        self._nudge(5 if e.delta > 0 else -5)

    def redraw(self, hover=False):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < px(12):
            return
        y = h // 2
        x0, x1 = px(5), w - px(5)
        try:
            v = float(self.var.get())
        except (tk.TclError, ValueError):
            v = 0.0
        xv = x0 + (x1 - x0) * v / 100
        self.create_line(x0, y, x1, y, fill=self.track, width=px(3), capstyle="round")
        if xv > x0:
            # glow: a wide dim line under a thin bright one
            self.create_line(x0, y, xv, y, fill=_mix(self.accent, self.cget("bg"), 0.65),
                             width=px(7), capstyle="round")
            self.create_line(x0, y, xv, y, fill=self.accent, width=px(3), capstyle="round")
        r = px(6) if (hover or self.dragging) else px(5)
        self.create_rectangle(xv - r, y - r, xv + r, y + r, fill=self.cget("bg"),
                              outline=self.accent, width=px(2))
        d = px(1)
        self.create_rectangle(xv - d, y - d, xv + d, y + d, fill=self.accent, outline="")


class Equalizer(tk.Canvas):
    """Five little bars that bounce while music plays. Redrawn twice a second."""
    HEIGHTS = ((3, 7, 5, 9, 4), (8, 4, 9, 5, 7), (5, 9, 3, 7, 9), (9, 5, 7, 3, 6))

    def __init__(self, parent, accent, bg):
        super().__init__(parent, width=px(22), height=px(12), bg=bg, bd=0, highlightthickness=0)
        self.accent, self.frame = accent, 0

    def step(self, playing):
        self.delete("all")
        hs = self.HEIGHTS[self.frame % 4] if playing else (2, 2, 2, 2, 2)
        self.frame += 1
        for i, hh in enumerate(hs):
            x = px(1 + i * 4)
            self.create_rectangle(x, px(12 - hh), x + px(2), px(12), fill=self.accent,
                                  outline="")


# ---------- v1.3.12: icon buttons, tooltips, scrolling, cover tiles ----------
import math  # noqa: E402
import time  # noqa: E402
import tkinter.font as tkfont  # noqa: E402
from tkinter import ttk  # noqa: E402

import icons  # noqa: E402

# Colours the shared bits read; the app keeps them in step with the theme.
COLORS = {"tip_bg": "#333333", "tip_fg": "#ffffff", "hover": "#282828", "accent": "#ff6a1a",
          "accent_hi": "#ff8a3d", "fg": "#ffffff", "dim": "#b3b3b3", "faint": "#7a7a7a",
          "card_low": "#1f1f1f"}


def ease_out(k):
    return 1 - (1 - k) ** 3


def ease_back(k):
    c = 1.6
    return 1 + (c + 1) * (k - 1) ** 3 + c * (k - 1) ** 2


class Animator:
    """One timer for every running animation, and none at all when nothing moves,
    so idle Ember costs the Tk main loop nothing. Each frame is time-based, so a
    slow PC drops frames instead of slowing the animation down."""
    FRAME = 16

    def __init__(self):
        self.live, self.job, self.root = set(), None, None

    def start(self, w):
        self.live.add(w)
        if self.job is None:
            self.root = w.winfo_toplevel()
            self.job = self.root.after(self.FRAME, self._step)

    def _step(self):
        self.job = None
        now = time.monotonic()
        for w in list(self.live):
            try:
                if not w.winfo_exists() or not w.frame(now):
                    self.live.discard(w)
            except Exception:
                self.live.discard(w)
        if self.live:
            self.job = self.root.after(self.FRAME, self._step)


ANIM = Animator()


class Tween:
    """A value easing from a to b over ms milliseconds."""
    __slots__ = ("a", "b", "t0", "ms", "fn")

    def __init__(self, a, b, ms, fn=ease_out):
        self.a, self.b, self.t0, self.ms, self.fn = a, b, time.monotonic(), max(ms, 1), fn

    def at(self, now):
        k = min(1.0, (now - self.t0) * 1000 / self.ms)
        return self.a + (self.b - self.a) * self.fn(k), k >= 1.0


def _mixc(a, b, t):
    return _mix(a, b, max(0.0, min(1.0, t)))


class Tooltip:
    """A small label that shows after a short hover: names what an icon does.
    With `tag`, it follows one item drawn on a canvas instead of the whole widget."""
    def __init__(self, widget, text, tag=None):
        self.w, self.text, self.tip, self.job = widget, text, None, None
        bind = (lambda ev, fn: widget.tag_bind(tag, ev, fn, add="+")) if tag else \
            (lambda ev, fn: widget.bind(ev, fn, add="+"))
        bind("<Enter>", self._enter)
        bind("<Leave>", self.hide)
        bind("<ButtonPress>", self.hide)

    def _enter(self, e=None):
        self.hide()
        self.job = self.w.after(550, self.show)

    def show(self):
        self.job = None
        text = self.text() if callable(self.text) else self.text
        if not text or not self.w.winfo_ismapped():
            return
        tip = self.tip = tk.Toplevel(self.w)
        tip.wm_overrideredirect(True)
        try:
            tip.attributes("-topmost", True)
        except tk.TclError:
            pass
        import fonts
        tk.Label(tip, text=text, bg=COLORS["tip_bg"], fg=COLORS["tip_fg"], bd=0,
                 padx=px(8), pady=px(4), font=fonts.ui(9)).pack()
        tip.update_idletasks()
        x = self.w.winfo_rootx() + (self.w.winfo_width() - tip.winfo_width()) // 2
        y = self.w.winfo_rooty() - tip.winfo_height() - px(6)
        if y < 0:
            y = self.w.winfo_rooty() + self.w.winfo_height() + px(6)
        tip.geometry(f"+{max(0, x)}+{y}")

    def hide(self, e=None):
        if self.job:
            self.w.after_cancel(self.job)
            self.job = None
        if self.tip is not None:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


class IconButton(tk.Canvas):
    """An icon-only button with a tooltip. Hover lights a soft circle behind it,
    a press squeezes it and it springs back; toggles fade between grey and
    orange with a little pop; play/pause morphs; downloads show a ring that
    turns into a check. All animations are 90-300 ms."""

    def __init__(self, parent, icon, command=None, tip=None, size=36, glyph=18, bg="#181818",
                 fg=None, filled=False, on=False, toggle_color=None, dot=None):
        # The tap target is never under 48 px. `dot` draws a filled button's circle
        # smaller than its target (the player bar's Play: 56 px target, calmer dot).
        S = px(max(size, 48))
        self.V = px(dot) if dot else S
        super().__init__(parent, width=S, height=S, bg=bg, bd=0, highlightthickness=0,
                         cursor="hand2", takefocus=0)
        self.icon, self.command, self.S, self.G = icon, command, S, px(glyph)
        self.fg, self.filled = fg, filled
        self.toggle_color = toggle_color
        self.on = on
        self.enabled = True
        self.morph = 1.0 if icon == "pause" else 0.0
        self.oncol = 1.0 if on else 0.0
        self.hov = 0.0
        self.scale = 1.0
        self.fillamt = 1.0 if on else 0.0     # heart fill
        self.prog = None                        # None, 0..1, or "done"
        self.tw = {}
        self.tip = Tooltip(self, tip) if tip else None
        self.bind("<Enter>", lambda e: self._go("hov", 1.0, 150), add="+")
        self.bind("<Leave>", lambda e: (self._go("hov", 0.0, 200), self._go("scale", 1.0, 160)), add="+")
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Configure>", lambda e: self.redraw())

    # -- animation plumbing --
    def _go(self, name, to, ms, fn=ease_out):
        self.tw[name] = Tween(getattr(self, name), to, ms, fn)
        ANIM.start(self)

    def frame(self, now):
        for name, tw in list(self.tw.items()):
            v, done = tw.at(now)
            setattr(self, name, v)
            if done:
                del self.tw[name]
        self.redraw()
        return bool(self.tw)

    def _press(self, e):
        if self.enabled:
            self._go("scale", 0.84, 90)

    def _release(self, e):
        if not self.enabled:
            return
        self._go("scale", 1.0, 220, ease_back)
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self.command:
            self.command()

    # -- state --
    def set_icon(self, icon):
        """play <-> pause morph; other icons swap with a small pop."""
        if icon == self.icon:
            return
        if {icon, self.icon} == {"play", "pause"}:
            self.icon = icon
            self._go("morph", 1.0 if icon == "pause" else 0.0, 180)
        else:
            self.icon = icon
            self.scale = 0.7
            self._go("scale", 1.0, 220, ease_back)

    def set_on(self, on, animate=True):
        """Toggle colour (shuffle, repeat, heart). The heart also fills and pops."""
        on = bool(on)
        if on == self.on:
            return
        self.on = on
        if not animate:
            self.oncol = self.fillamt = 1.0 if on else 0.0
            return self.redraw()
        self._go("oncol", 1.0 if on else 0.0, 200)
        self._go("fillamt", 1.0 if on else 0.0, 220)
        if on:
            self.tw["scale"] = _PopTween(280, 0.32)     # pops up and settles
        else:
            self.scale = 0.82
            self.tw["scale"] = Tween(0.82, 1.0, 220, ease_back)
        ANIM.start(self)

    def set_progress(self, p):
        """None = idle download arrow, 0..1 = ring, "done" = check (pops in)."""
        if p == "done" and self.prog != "done":
            self.prog = "done"
            self.scale = 0.55
            self._go("scale", 1.0, 260, ease_back)
            return
        self.prog = p
        self.redraw()

    def set_enabled(self, on):
        self.enabled = bool(on)
        self.config(cursor="hand2" if on else "arrow")
        self.redraw()

    def recolor(self, bg):
        self.config(bg=bg)
        self.redraw()

    # -- drawing --
    def redraw(self):
        self.delete("all")
        W, H = self.winfo_width(), self.winfo_height()
        if W < 4:
            W = H = self.S
        cx, cy = W / 2, H / 2
        bg = self.cget("bg")
        acc = COLORS["accent"]
        if self.filled:
            r = min(W, H, self.V) / 2 - px(1)
            r *= self.scale
            fill = _mixc(acc, COLORS["accent_hi"], self.hov)
            self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=fill, outline="")
            col = "#000000"
        else:
            if self.hov > 0.01 and self.enabled:
                r = min(W, H) / 2 - px(1)
                self.create_oval(cx - r, cy - r, cx + r, cy + r, outline="",
                                 fill=_mixc(bg, COLORS["hover"], self.hov))
            base = self.fg or COLORS["dim"]
            col = _mixc(base, COLORS["fg"], self.hov) if self.enabled else COLORS["faint"]
            col = _mixc(col, self.toggle_color or acc, self.oncol)
        g = self.G
        if self.icon == "download" and self.prog is not None:
            if self.prog == "done":
                icons.draw(self, "check", cx, cy, g, acc, self.scale)
            else:
                icons.progress_ring(self, cx, cy, g * 1.15, float(self.prog), acc,
                                    _mixc(bg, COLORS["faint"], 0.7))
                icons.draw(self, "download", cx, cy, g * 0.55, col)
            return
        if self.icon in ("play", "pause"):
            icons.draw(self, "playpause", cx, cy, g, col, self.scale, t=self.morph)
        elif self.icon == "heart":
            icons.draw(self, "heart", cx, cy, g, col, self.scale, t=self.fillamt)
        else:
            icons.draw(self, self.icon, cx, cy, g, col, self.scale)


class _PopTween(Tween):
    """1 -> 1+amp -> 1 over ms: the like pop."""
    def __init__(self, ms, amp):
        super().__init__(1.0, 1.0, ms)
        self.a = amp

    def at(self, now):
        k = min(1.0, (now - self.t0) * 1000 / self.ms)
        return 1 + self.a * math.sin(math.pi * k) * (1 - k * 0.3), k >= 1.0


class ScrollFrame(ttk.Frame):
    """A vertically scrolling area. Put widgets in .inner. The wheel works while
    the mouse is over it (Windows, macOS and Linux each send it differently)."""

    def __init__(self, parent, bg, style="Panel.TFrame"):
        super().__init__(parent, style=style)
        self.canvas = tk.Canvas(self, bg=bg, bd=0, highlightthickness=0)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, style=style)
        self.win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self._sb_set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.sb.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=(0, 0, e.width, e.height)))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.bind("<Enter>", self._bind_wheel)
        self.bind("<Leave>", self._unbind_wheel)

    def _sb_set(self, a, b):
        if float(a) <= 0.0 and float(b) >= 1.0:
            self.sb.grid_remove()
        else:
            self.sb.grid()
        self.sb.set(a, b)

    def _bind_wheel(self, e=None):
        top = self.winfo_toplevel()
        top.bind_all("<MouseWheel>", self._wheel)
        top.bind_all("<Button-4>", lambda e: self._scroll(-3))
        top.bind_all("<Button-5>", lambda e: self._scroll(3))

    def _unbind_wheel(self, e=None):
        top = self.winfo_toplevel()
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            top.unbind_all(ev)

    def _wheel(self, e):
        import sys
        d = -e.delta if sys.platform == "darwin" else -e.delta / 120 * 3
        self._scroll(int(d) or (1 if d > 0 else -1))

    def _scroll(self, units):
        if self.sb.winfo_ismapped():
            self.canvas.yview_scroll(units, "units")

    def top(self):
        self.canvas.yview_moveto(0)

    def recolor(self, bg):
        self.canvas.config(bg=bg)


def ellipsize(text, font, width):
    import fonts
    text = fonts.safe(text)
    f = tkfont.Font(font=font)
    if f.measure(text) <= width:
        return text
    while text and f.measure(text + "\u2026") > width:
        text = text[:-1]
    return text.rstrip() + "\u2026"


class CoverTile(tk.Canvas):
    """A cover with a title and a grey line under it (Home shelves, Library grid).
    Hover lifts a card behind it and shows an orange play button on the cover."""

    def __init__(self, parent, cover, title, sub, bg, on_open=None, on_play=None, on_menu=None,
                 round_cover=False, title_font=None, sub_font=None):
        import fonts
        self.cover, self.pad = cover, px(8)
        self.tf = title_font or fonts.semi(10)
        self.sf = sub_font or fonts.ui(9)
        lh = tkfont.Font(font=self.tf).metrics("linespace")
        sh = tkfont.Font(font=self.sf).metrics("linespace")
        self.W = cover + 2 * self.pad
        self.H = self.pad + cover + px(8) + lh + px(2) + sh + self.pad
        super().__init__(parent, width=self.W, height=self.H, bg=bg, bd=0,
                         highlightthickness=0, cursor="hand2")
        self.title, self.sub, self.round = fonts.safe(title), fonts.safe(sub), round_cover
        self.on_open, self.on_play, self.on_menu = on_open, on_play, on_menu
        self.photo, self.hov = None, 0.0
        self.tw = {}
        self.lh = lh
        self.bind("<Enter>", lambda e: self._go(1.0))
        self.bind("<Leave>", lambda e: self._go(0.0))
        self.bind("<ButtonRelease-1>", self._click)
        for ev in menu_events():
            self.bind(ev, lambda e: (self.on_menu(e) if self.on_menu else None) or "break")
        self.redraw()

    def _go(self, to):
        self.tw["hov"] = Tween(self.hov, to, 160)
        ANIM.start(self)

    def frame(self, now):
        for name, tw in list(self.tw.items()):
            v, done = tw.at(now)
            setattr(self, name, v)
            if done:
                del self.tw[name]
        self.redraw()
        return bool(self.tw)

    def _alive(self):
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def set_image(self, photo):
        # A cover can finish loading after its tile was rebuilt (slow disks, macOS CI).
        self.photo = photo
        if self._alive():
            self.redraw()

    def recolor(self, bg):
        if self._alive():
            self.config(bg=bg)
            self.redraw()

    def _click(self, e):
        p, c = self.pad, self.cover
        r = px(18)
        bx, by = p + c - r - px(8), p + c - r - px(8)
        if self.on_play and (e.x - bx) ** 2 + (e.y - by) ** 2 <= (r + px(4)) ** 2:
            return self.on_play()
        if self.on_open:
            self.on_open()
        elif self.on_play:
            self.on_play()

    def redraw(self):
        self.delete("all")
        bg = self.cget("bg")
        p, c = self.pad, self.cover
        if self.hov > 0.01:
            rounded_rect(self, 0, 0, self.W, self.H, px(8),
                         fill=_mixc(bg, COLORS["card_low"] if bg != COLORS["card_low"] else COLORS["hover"],
                                    self.hov))
        if self.photo is not None:
            self.create_image(p, p, image=self.photo, anchor="nw")
        else:
            rounded_rect(self, p, p, p + c, p + c, px(6), fill=COLORS["hover"])
        y = p + c + px(8)
        self.create_text(p, y, text=ellipsize(self.title, self.tf, c), anchor="nw",
                         fill=COLORS["fg"], font=self.tf)
        if self.sub:
            self.create_text(p, y + self.lh + px(2), text=ellipsize(self.sub, self.sf, c),
                             anchor="nw", fill=COLORS["dim"], font=self.sf)
        if self.on_play and self.hov > 0.05:
            r = px(18) * (0.7 + 0.3 * self.hov)
            bx, by = p + c - px(18) - px(8), p + c - px(18) - px(8) + (1 - self.hov) * px(8)
            self.create_oval(bx - r, by - r, bx + r, by + r, fill=COLORS["accent"], outline="")
            icons.draw(self, "play", bx + px(1), by, px(16) * (0.7 + 0.3 * self.hov), "#000000")


def rounded_rect(cv, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
           x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    kw.setdefault("outline", "")
    return cv.create_polygon(pts, smooth=True, **kw)


def menu_events():
    """The events that open a context menu: right-click everywhere; on a Mac also
    the two-finger click Tk reports as Button-2, and Ctrl-click."""
    import sys
    if sys.platform == "darwin":
        return ("<Button-2>", "<Button-3>", "<Control-Button-1>")
    return ("<Button-3>",)
