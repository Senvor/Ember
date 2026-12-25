"""The window's own widgets: slider, icon buttons, tooltips, switches, cover tiles,
scrolling, rounded panels. Shapes come from skin.py, so they are smooth everywhere."""
import math
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

import fonts
import icons
import skin
from dpi import px

# Colours the shared bits read; the app keeps them in step with the theme.
COLORS = {"tip_bg": "#333333", "tip_fg": "#ffffff", "hover": "#282828", "accent": "#ff6a1a",
          "accent_hi": "#ff8a3d", "fg": "#ffffff", "dim": "#b3b3b3", "faint": "#7a7a7a",
          "card": "#282828", "card_hi": "#333333", "card_low": "#1f1f1f"}


def _mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % tuple(int(round(x + (y - x) * t)) for x, y in zip(skin.rgb(a), skin.rgb(b)))


def ease_out(k):
    return 1 - (1 - k) ** 3


def ease_back(k):
    c = 1.6
    return 1 + (c + 1) * (k - 1) ** 3 + c * (k - 1) ** 2


# ---------- motion ----------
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


class _PopTween(Tween):
    """1 -> 1+amp -> 1 over ms: the like pop."""
    def __init__(self, ms, amp):
        super().__init__(1.0, 1.0, ms)
        self.a = amp

    def at(self, now):
        k = min(1.0, (now - self.t0) * 1000 / self.ms)
        return 1 + self.a * math.sin(math.pi * k) * (1 - k * 0.3), k >= 1.0


class Moves:
    """Mixin: numbers on a widget that ease to new values, redrawing on the way."""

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


class Beat:
    """The bouncing bars of the playing song. One slow clock drives every place that
    shows them, and it runs only while it keeps being told that music plays, so a
    paused or minimised Ember draws nothing."""
    MS, KEEP = 140, 1.3

    def __init__(self):
        self.views, self.job, self.until, self.n = {}, None, 0.0, 0

    @staticmethod
    def heights(n, count):
        """How tall each bar is (0..1) at step n."""
        return [0.3 + 0.7 * abs(math.sin(n * (0.61 + 0.17 * i) + i * 1.9)) for i in range(count)]

    def show(self, key, fn):
        """fn(step) draws; step is None when the music isn't playing."""
        self.views[key] = fn

    def keep(self, w, playing):
        if playing:
            self.until = time.monotonic() + self.KEEP
            if self.job is None:
                self._step(w)
        elif self.job is not None or self.until:
            self.until = 0.0
            self._draw(None)

    def _draw(self, n):
        for key, fn in list(self.views.items()):
            try:
                fn(n)
            except tk.TclError:
                self.views.pop(key, None)

    def _step(self, w):
        self.job = None
        if time.monotonic() > self.until:
            return
        self.n += 1
        self._draw(self.n)
        try:
            self.job = w.after(self.MS, self._step, w)
        except tk.TclError:
            pass


BEAT = Beat()


class Equalizer(tk.Canvas):
    """Little bars beside the title in the player bar that bounce while music plays."""
    BARS = 4

    def __init__(self, parent, accent, bg):
        self.h, self.bw = px(12), max(2, px(3))
        gap = max(1, px(2))
        super().__init__(parent, width=self.BARS * (self.bw + gap), height=self.h, bg=bg, bd=0,
                         highlightthickness=0)
        self.xs = [i * (self.bw + gap) for i in range(self.BARS)]
        self.items = [self.create_rectangle(x, 0, x + self.bw, 1, fill=accent, outline="") for x in self.xs]
        BEAT.show(self, self._bars)
        self._bars(None)

    def _bars(self, n):
        for item, x, k in zip(self.items, self.xs, BEAT.heights(n or 0, self.BARS)):
            self.itemconfigure(item, state="hidden" if n is None else "normal")
            self.coords(item, x, self.h - max(px(2), k * self.h), x + self.bw, self.h)

    def step(self, playing):
        BEAT.keep(self, playing)


# ---------- the slider ----------
class NeonSlider(Moves, tk.Canvas):
    """Click jumps straight to that spot, dragging follows the mouse, the wheel nudges
    by 5. `preview(value)` -> text shown over the pointer (the time, on the seek bar)."""

    def __init__(self, parent, variable, accent, track, bg, command=None,
                 on_press=None, on_release=None, length=120, height=18, preview=None):
        super().__init__(parent, width=px(length), height=px(height), bg=bg, bd=0,
                         highlightthickness=0, cursor="hand2")
        self.var, self.accent, self.track = variable, accent, track
        self.command, self.on_press, self.on_release = command, on_press, on_release
        self.preview, self.tip = preview, None
        self.dragging, self.hov, self.tw = False, 0.0, {}
        self._drawn = self._ph = self._item = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<MouseWheel>", self._wheel)          # Windows
        self.bind("<Button-4>", lambda e: self._nudge(5))  # Linux
        self.bind("<Button-5>", lambda e: self._nudge(-5))
        self.bind("<Enter>", lambda e: self._go("hov", 1.0, 120))
        self.bind("<Leave>", self._leave)
        self.bind("<Motion>", lambda e: self._show_tip(e.x))
        variable.trace_add("write", lambda *a: self.redraw())

    def recolor(self, bg, track):
        self.track = track
        self.config(bg=bg)
        self.redraw()

    @property
    def m(self):
        return px(7)        # room for the knob at both ends

    def _value_at(self, x):
        w = max(self.winfo_width() - 2 * self.m, 1)
        return max(0.0, min(100.0, (x - self.m) / w * 100))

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
            self._show_tip(e.x)

    def _release(self, e):
        self.dragging = False
        self._set(self._value_at(e.x))
        if self.on_release:
            self.on_release()
        if not 0 <= e.x <= self.winfo_width() or not 0 <= e.y <= self.winfo_height():
            self._leave()

    def _leave(self, e=None):
        if not self.dragging:
            self._go("hov", 0.0, 160)
            if self.tip:
                self.tip.place_forget()

    def _nudge(self, d):
        self._set(max(0.0, min(100.0, self.var.get() + d)))

    def _wheel(self, e):
        self._nudge(5 if e.delta > 0 else -5)

    def _show_tip(self, x):
        text = self.preview(self._value_at(x)) if self.preview else ""
        if not text:
            return
        top = self.winfo_toplevel()
        if self.tip is None:
            self.tip = tk.Label(top, bd=0, padx=px(8), pady=px(3), font=fonts.mono(9))
        self.tip.config(text=text, bg=COLORS["tip_bg"], fg=COLORS["tip_fg"])
        x = max(self.m, min(self.winfo_width() - self.m, x))
        self.tip.place(x=self.winfo_rootx() - top.winfo_rootx() + x,
                       y=self.winfo_rooty() - top.winfo_rooty() - px(4), anchor="s")
        self.tip.lift()

    def redraw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < px(20):
            return
        try:
            v = float(self.var.get())
        except (tk.TclError, ValueError):
            v = 0.0
        hov = 1.0 if self.dragging else self.hov
        x0, x1 = self.m, w - self.m
        xv = round((x0 + (x1 - x0) * v / 100) * 4) / 4
        key = (w, h, xv, round(hov, 1), self.cget("bg"), self.track)
        if key == self._drawn:
            return
        self._drawn = key
        t, knob = px(4), px(5) * 2 + px(4) * round(hov, 1)
        if skin.NATIVE:
            self.delete("all")
            y = h / 2
            self.create_line(x0, y, x1, y, fill=self.track, width=t, capstyle="round")
            if xv > x0:
                self.create_line(x0, y, xv, y, fill=self.accent, width=t, capstyle="round")
            self.create_oval(xv - knob / 2, y - knob / 2, xv + knob / 2, y + knob / 2, fill="#ffffff", outline="")
            return
        im = Image.new("RGB", (w, h), key[4])
        y = (h - t) // 2
        im.paste(skin.rgb(self.track), (x0, y), skin.round_mask(x1 - x0, t, t / 2))
        if xv > x0 + 1:
            im.paste(skin.rgb(self.accent), (x0, y), skin.round_mask(xv - x0, t, t / 2))
        # the knob, placed to a quarter of a pixel so it glides instead of stepping
        K, box = skin.K, int(knob) + 3
        left = int(xv - box / 2)
        big = Image.new("L", (box * K, h * K), 0)
        cx, cy, r = (xv - left) * K - 0.5, h * K / 2 - 0.5, knob * K / 2
        ImageDraw.Draw(big).ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
        im.paste((255, 255, 255), (left, 0), big.reduce(K))
        if self._ph is None or (self._ph.width(), self._ph.height()) != (w, h):
            self._ph = ImageTk.PhotoImage(im, master=self)
            self.delete("all")
            self.create_image(0, 0, image=self._ph, anchor="nw")
        else:
            self._ph.paste(im)


# ---------- tooltips ----------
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
        widget.bind("<Destroy>", self.hide, add="+")

    def _enter(self, e=None):
        self.hide()
        self.job = self.w.after(550, self.show)

    def show(self):
        self.job = None
        text = self.text() if callable(self.text) else self.text
        if not text or not self.w.winfo_ismapped():
            return
        tip = self.tip = tk.Toplevel(self.w, bg=_mix(COLORS["tip_bg"], "#ffffff", 0.14))
        tip.wm_overrideredirect(True)
        try:
            tip.attributes("-topmost", True)
        except tk.TclError:
            pass
        tk.Label(tip, text=text, bg=COLORS["tip_bg"], fg=COLORS["tip_fg"], bd=0,
                 padx=px(9), pady=px(5), font=fonts.ui(9)).pack(padx=1, pady=1)
        tip.update_idletasks()
        x = self.w.winfo_rootx() + (self.w.winfo_width() - tip.winfo_width()) // 2
        y = self.w.winfo_rooty() - tip.winfo_height() - px(4)
        if y < 0:
            y = self.w.winfo_rooty() + self.w.winfo_height() + px(4)
        x = max(0, min(x, self.w.winfo_screenwidth() - tip.winfo_width()))
        tip.geometry(f"+{x}+{y}")

    def hide(self, e=None):
        if self.job:
            try:
                self.w.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if self.tip is not None:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


# ---------- icon buttons ----------
class IconButton(Moves, tk.Canvas):
    """An icon-only button with a tooltip. Hover lights a soft circle behind it,
    a press squeezes it and it springs back; toggles fade between grey and
    orange with a little pop; play/pause morphs; downloads show a ring that
    turns into a check. All animations are 90-300 ms.

    filled: on an orange disc (the main action). tonal: on a grey disc that turns
    orange under the pointer (the same action, repeated further down a page)."""

    def __init__(self, parent, icon, command=None, tip=None, size=36, glyph=18, bg="#181818",
                 fg=None, filled=False, on=False, toggle_color=None, dot=None, tonal=False):
        # The tap target is never under 48 px. `dot` draws a filled button's circle
        # smaller than its target (the player bar's Play: 56 px target, calmer dot).
        S = px(max(size, 48))
        self.V = px(dot) if dot else S
        super().__init__(parent, width=S, height=S, bg=bg, bd=0, highlightthickness=0,
                         cursor="hand2", takefocus=0)
        self.icon, self.command, self.S, self.G = icon, command, S, px(glyph)
        self.fg, self.filled, self.tonal = fg, filled, tonal
        self.toggle_color = toggle_color
        self.on = on
        self.enabled = True
        self.morph = 1.0 if icon == "pause" else 0.0
        self.oncol = 1.0 if on else 0.0
        self.hov = 0.0
        self.scale = 1.0
        self.fillamt = 1.0 if on else 0.0     # heart fill
        self.prog = None                        # None, 0..1, or "done"
        self.under = None                       # (key, picture) behind the button, instead of one colour
        self.tw = {}
        self._ph = self._item = None
        self.tip = Tooltip(self, tip) if tip else None
        self.bind("<Enter>", lambda e: self._go("hov", 1.0, 150), add="+")
        self.bind("<Leave>", lambda e: (self._go("hov", 0.0, 200), self._go("scale", 1.0, 160)), add="+")
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Configure>", lambda e: self.redraw())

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

    def set_under(self, key, picture):
        """Sit on a picture (a gradient): `picture` is the S x S piece behind the button."""
        self.under = (key, picture)
        self.redraw()

    # -- drawing --
    def _parts(self):
        """What to draw: (disc colour, disc diameter, icon, size, colour, scale, morph)."""
        hov = round(self.hov * 6) / 6 if self.enabled else 0.0
        bg, acc = self.cget("bg"), COLORS["accent"]
        disc, d, scale, t = None, 0, self.scale, 1.0
        if self.filled or self.tonal:
            d = (min(self.S, self.V) - px(2)) * self.scale
            if not self.enabled:
                disc, col = _mix(bg, "#ffffff", 0.09), COLORS["faint"]
            elif self.tonal:
                disc, col = _mix(_mix(bg, "#ffffff", 0.12), acc, hov), _mix(COLORS["fg"], "#000000", hov)
            else:
                disc, col = _mix(acc, COLORS["accent_hi"], hov), "#000000"
        else:
            if hov:
                disc, d = _mix(bg, "#ffffff", 0.09 * hov), self.S - px(4)
            col = _mix(self.fg or COLORS["dim"], COLORS["fg"], hov) if self.enabled else COLORS["faint"]
            col = _mix(col, self.toggle_color or acc, round(self.oncol * 6) / 6)
        icon = self.icon
        if icon in ("play", "pause"):
            icon, t = "playpause", self.morph
        elif icon == "heart":
            t = self.fillamt
        elif icon == "download" and self.prog == "done":
            icon, col = "check", acc
        return disc, d, icon, self.G, col, scale, t

    def _ring(self):
        return self.prog if self.icon == "download" and self.prog not in (None, "done") else None

    def redraw(self):
        S = self.S
        W, H = self.winfo_width(), self.winfo_height()
        if W < 4:
            W = H = S
        disc, d, icon, size, col, scale, t = self._parts()
        ring, acc, bg = self._ring(), COLORS["accent"], self.cget("bg")
        faint = _mix(bg, COLORS["faint"], 0.7)
        if skin.NATIVE:
            self.delete("all")
            cx, cy = W / 2, H / 2
            if self.under:
                self._ph = skin.photo(self, ("under", self.under[0], S), lambda: self.under[1])
                self.create_image(cx, cy, image=self._ph)
            if disc:
                self.create_oval(cx - d / 2, cy - d / 2, cx + d / 2, cy + d / 2, fill=disc, outline="")
            if ring is not None:
                icons.progress_ring(self, cx, cy, size * 1.2, float(ring), acc, faint)
                size, scale = size * 0.55, 1.0
            return icons.draw(self, icon, cx, cy, size, col, scale, t=t)

        q = None if ring is None else round(float(ring) * 60)
        key = ("btn", S, bg, self.under and self.under[0], disc, round(d * 2), icon, size, col,
               round(scale * 25), round(t * 12), q)

        def make():
            im = self.under[1].convert("RGB").copy() if self.under else Image.new("RGB", (S, S), bg)
            if disc:
                m = skin.disc_mask(S, d)
                if self.under and not (self.filled or self.tonal):      # a light veil over the picture
                    k = 0.12 * (round(self.hov * 6) / 6)
                    im.paste((255, 255, 255), (0, 0), m.point(lambda v: int(v * k)))
                else:
                    im.paste(skin.rgb(disc), (0, 0), m)
            if q is None:
                im.paste(skin.rgb(col), (0, 0), skin.icon_mask(icon, S, size, scale, t))
            else:
                for frac, c in ((1.0, faint), (q / 60, acc)):
                    pen = skin._Pen(S)
                    if frac > 0:
                        r = size * 0.6
                        pen.create_arc(S / 2 - r, S / 2 - r, S / 2 + r, S / 2 + r, start=90, extent=-360 * frac,
                                       width=max(1.5, size * 0.1))
                    im.paste(skin.rgb(c), (0, 0), pen.mask())
                im.paste(skin.rgb(col), (0, 0), skin.icon_mask(icon, S, size * 0.55))
            return im
        self._ph = skin.photo(self, key, make)
        if self._item is None:
            self._item = self.create_image(W / 2, H / 2, image=self._ph)
        else:
            self.itemconfigure(self._item, image=self._ph)
            self.coords(self._item, W / 2, H / 2)


# ---------- switches ----------
class Switch(Moves, tk.Canvas):
    """An on/off switch for a tk variable. Click it, or Space when it has the focus."""

    def __init__(self, parent, variable, command=None, bg="#1f1f1f"):
        self.w, self.h = px(42), px(24)
        super().__init__(parent, width=self.w + px(6), height=self.h + px(6), bg=bg, bd=0,
                         highlightthickness=0, cursor="hand2", takefocus=1)
        self.var, self.command, self.tw = variable, command, {}
        self.k = 1.0 if variable.get() else 0.0
        self.focus = False
        self._ph = self._item = None
        self.bind("<ButtonRelease-1>", lambda e: self.flip())
        self.bind("<space>", lambda e: self.flip() or "break")
        self.bind("<FocusIn>", lambda e: self._focus(True))
        self.bind("<FocusOut>", lambda e: self._focus(False))
        self._trace = variable.trace_add("write", lambda *a: self._go("k", 1.0 if variable.get() else 0.0, 140))
        self.bind("<Destroy>", lambda e: variable.trace_remove("write", self._trace))
        self.redraw()

    def _focus(self, on):
        self.focus = on
        self.redraw()

    def flip(self):
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def recolor(self, bg):
        self.config(bg=bg)
        self.redraw()

    def redraw(self):
        k, w, h, m = round(self.k * 8) / 8, self.w, self.h, px(3)
        bg = self.cget("bg")
        body = _mix(COLORS["faint"], COLORS["accent"], k)
        knob = _mix("#ffffff", "#000000", k)
        d = h - px(8)
        x = m + px(4) + (w - px(8) - d) * k
        if skin.NATIVE:
            self.delete("all")
            if self.focus:
                rounded_rect(self, 1, 1, w + 2 * m - 1, h + 2 * m - 1, h / 2 + m, fill=COLORS["fg"])
                rounded_rect(self, 2, 2, w + 2 * m - 2, h + 2 * m - 2, h / 2 + m, fill=bg)
            rounded_rect(self, m, m, m + w, m + h, h / 2, fill=body)
            self.create_oval(x, m + px(4), x + d, m + px(4) + d, fill=knob, outline="")
            return

        def make():
            im = Image.new("RGB", (w + 2 * m, h + 2 * m), bg)
            if self.focus:
                im.paste(skin.rgb(COLORS["fg"]), (0, 0), skin.ring_mask(w + 2 * m, h + 2 * m, h / 2 + m, 1))
            im.paste(skin.rgb(body), (m, m), skin.round_mask(w, h, h / 2))
            im.paste(skin.rgb(knob), (int(round(x)), m + px(4)), skin.round_mask(d, d, d / 2))
            return im
        self._ph = skin.photo(self, ("switch", w, bg, k, self.focus, COLORS["accent"]), make)
        if self._item is None:
            self._item = self.create_image(0, 0, image=self._ph, anchor="nw")
        else:
            self.itemconfigure(self._item, image=self._ph)


# ---------- rounded boxes ----------
def rounded_rect(cv, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
           x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    kw.setdefault("outline", "")
    return cv.create_polygon(pts, smooth=True, **kw)


class RoundBox:
    """A rounded box on a canvas that moves, resizes and changes colour cheaply: two
    smooth ends and a plain rectangle between them."""

    def __init__(self, cv, r, tag="box"):
        self.cv, self.r, self.tag = cv, int(r), tag
        self.at = self.color = self.phs = None
        if skin.NATIVE:
            self.items = [cv.create_polygon(0, 0, 0, 0, 0, 0, smooth=True, outline="", tags=tag, state="hidden")]
        else:
            self.items = [cv.create_rectangle(0, 0, 0, 0, width=0, outline="", tags=tag, state="hidden"),
                          cv.create_image(0, 0, anchor="nw", tags=tag, state="hidden"),
                          cv.create_image(0, 0, anchor="ne", tags=tag, state="hidden")]

    def _end(self, h, side):
        r, c = self.r, self.color

        def make():
            m = skin.round_mask(2 * r + 2, h, r)
            return skin.tinted(m.crop((0, 0, r, h) if side == "w" else (r + 2, 0, 2 * r + 2, h)), c)
        return skin.photo(self.cv, ("end", r, h, c, side), make)

    def put(self, x0, y0, x1, y1, color):
        cv, new = self.cv, (int(x0), int(y0), int(x1), int(y1))
        if new == self.at and color == self.color:
            return
        recolour = color != self.color or self.at is None or new[3] - new[1] != self.at[3] - self.at[1]
        self.at, self.color = new, color
        x0, y0, x1, y1 = new
        r = self.r
        if skin.NATIVE:
            cv.coords(self.items[0], x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
                      x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0)
            cv.itemconfigure(self.items[0], fill=color, state="normal")
            return
        mid, a, b = self.items
        cv.coords(mid, x0 + r, y0, x1 - r, y1)
        cv.coords(a, x0, y0)
        cv.coords(b, x1, y0)
        if recolour:
            self.phs = self._end(y1 - y0, "w"), self._end(y1 - y0, "e")
            cv.itemconfigure(mid, fill=color, state="normal")
            cv.itemconfigure(a, image=self.phs[0], state="normal")
            cv.itemconfigure(b, image=self.phs[1], state="normal")

    def hide(self):
        if self.at is not None:
            self.at = None
            for i in self.items:
                self.cv.itemconfigure(i, state="hidden")


class Corners:
    """Rounds off a panel: a small picture on each corner, showing what's behind it."""

    def __init__(self, panel, r):
        self.panel, self.r, self.phs, self.args = panel, r, {}, {}
        self.labels = {}
        for c in ("nw", "ne", "sw", "se"):
            w = self.labels[c] = tk.Label(panel, bd=0, highlightthickness=0, padx=0, pady=0)
            w.place(relx=1.0 if "e" in c else 0.0, rely=1.0 if "s" in c else 0.0, anchor=c, bordermode="outside")

    def lift(self):
        for w in self.labels.values():
            w.lift()

    def paint(self, inside, outside, edge=None, backdrop=None, only=None):
        """backdrop: the picture behind the whole window (Glass), or None for plain `outside`."""
        r = self.r
        for c, w in self.labels.items():
            if only and c not in only:
                continue
            x = y = 0
            if backdrop is not None:
                if not self.panel.winfo_ismapped():
                    continue
                top = self.panel.winfo_toplevel()
                x = self.panel.winfo_rootx() - top.winfo_rootx() + (self.panel.winfo_width() - r if "e" in c else 0)
                y = self.panel.winfo_rooty() - top.winfo_rooty() + (self.panel.winfo_height() - r if "s" in c else 0)
            key = (inside, outside, edge, backdrop, x, y)
            if self.args.get(c) == key:
                continue
            self.args[c] = key
            under = backdrop.crop((x, y, x + r, y + r)) if backdrop is not None else None
            self.phs[c] = ImageTk.PhotoImage(skin.quarter(r, inside, outside, edge, c, under), master=self.panel)
            w.config(image=self.phs[c], bg=inside)


class Bubble(tk.Label):
    """A short message on a rounded box."""

    def say(self, text, bg, fg, behind, wrap=0):
        self.config(image="", text=text, fg=fg, bg=behind, padx=px(18), pady=px(10), wraplength=wrap,
                    compound="center", bd=0, justify="center")
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        self._ph = skin.box_photo(self, w, h, px(10), bg)
        self.config(image=self._ph, padx=0, pady=0)


# ---------- scrolling ----------
def wheel_px(e):
    """How many pixels a wheel or trackpad event scrolls (down is positive)."""
    if getattr(e, "num", None) in (4, 5):            # X11
        return px(80) * (1 if e.num == 5 else -1)
    if sys.platform == "darwin":
        return -e.delta * px(12)
    return -e.delta / 120 * px(80)


class Glide:
    """Scrolls a canvas by pixels, easing to where the wheel is taking it."""

    def __init__(self, cv, height):
        self.cv, self.height, self.tw = cv, height, None     # height(): how tall the content is
        self.moved = None                                    # called after each step
        self.winfo_exists, self.winfo_toplevel = cv.winfo_exists, cv.winfo_toplevel

    def by(self, dy):
        now = self.cv.canvasy(0)
        to = max(0, min(self.height() - self.cv.winfo_height(), (self.tw.b if self.tw else now) + dy))
        if sys.platform == "darwin":                    # trackpads glide by themselves
            return self.to(to)
        self.tw = Tween(now, to, 130)
        ANIM.start(self)

    def to(self, y):
        self.cv.yview_moveto(max(0, y) / max(1, self.height()))
        if self.moved:
            self.moved()

    def stop(self):
        self.tw = None

    def frame(self, now):
        if self.tw is None:
            return False
        v, done = self.tw.at(now)
        self.to(round(v))
        if done:
            self.tw = None
        return not done


class ScrollFrame(ttk.Frame):
    """A vertically scrolling area. Put widgets in .inner. The wheel works while
    the mouse is over it (Windows, macOS and Linux each send it differently)."""

    def __init__(self, parent, bg, style="Panel.TFrame"):
        super().__init__(parent, style=style)
        self.canvas = tk.Canvas(self, bg=bg, bd=0, highlightthickness=0)
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self._drag_bar)
        self.inner = ttk.Frame(self.canvas, style=style)
        self.win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self._sb_set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.sb.grid(row=0, column=1, sticky="ns", pady=px(12))
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, minsize=px(12))      # kept free, so nothing jumps when the bar comes
        self.rowconfigure(0, weight=1)
        self.glide = Glide(self.canvas, lambda: self.inner.winfo_height())
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=(0, 0, e.width, e.height)))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.bind("<Enter>", self._bind_wheel)
        self.bind("<Leave>", self._unbind_wheel)

    def _drag_bar(self, *a):
        self.glide.stop()
        self.canvas.yview(*a)

    def _sb_set(self, a, b):
        if float(a) <= 0.0 and float(b) >= 1.0:
            self.sb.grid_remove()
        else:
            self.sb.grid()
        self.sb.set(a, b)

    def _bind_wheel(self, e=None):
        top = self.winfo_toplevel()
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            top.bind_all(ev, self._wheel)

    def _unbind_wheel(self, e=None):
        top = self.winfo_toplevel()
        for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            top.unbind_all(ev)

    def _wheel(self, e):
        if self.inner.winfo_height() > self.canvas.winfo_height():
            self.glide.by(wheel_px(e))

    def top(self):
        self.glide.stop()
        self.canvas.yview_moveto(0)

    def recolor(self, bg):
        self.canvas.config(bg=bg)


# ---------- text and covers ----------
_fonts, _cut = {}, {}


def _font(font):
    f = _fonts.get(font)
    if f is None:
        f = _fonts[font] = tkfont.Font(font=font)
    return f


def text_width(text, font):
    return _font(font).measure(text)


def ellipsize(text, font, width):
    """`text`, cut with \u2026 to fit `width` pixels."""
    key = (text, font, int(width))
    got = _cut.get(key)
    if got is not None:
        return got
    text = fonts.safe(text)
    try:
        f = _font(font)
        fits = f.measure(text) <= width
    except tk.TclError:          # the window this font was measured in is gone
        _fonts.pop(font, None)
        f = _font(font)
        fits = f.measure(text) <= width
    if not fits:
        lo, hi = 0, len(text)    # the longest start that fits with the \u2026
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if f.measure(text[:mid].rstrip() + "\u2026") <= width:
                lo = mid
            else:
                hi = mid - 1
        text = text[:lo].rstrip() + "\u2026"
    if len(_cut) > 4000:
        _cut.clear()
    _cut[key] = text
    return text


class CoverTile(Moves, tk.Canvas):
    """A cover with a title and a grey line under it (Home shelves, Library grid).
    Hover lifts a card behind it and shows an orange play button on the cover."""
    PAD = 8

    def __init__(self, parent, cover, title, sub, bg, on_open=None, on_play=None, on_menu=None,
                 round_cover=False, title_font=None, sub_font=None):
        self.cover, self.pad = cover, px(self.PAD)
        self.tf = title_font or fonts.semi(10)
        self.sf = sub_font or fonts.ui(9)
        lh, sh = _font(self.tf).metrics("linespace"), _font(self.sf).metrics("linespace")
        p, c = self.pad, cover
        self.W = c + 2 * p
        self.H = p + c + px(8) + lh + px(2) + sh + p
        super().__init__(parent, width=self.W, height=self.H, bg=bg, bd=0,
                         highlightthickness=0, cursor="hand2")
        self.on_open, self.on_play, self.on_menu = on_open, on_play, on_menu
        self.photo, self.hov, self.tw, self._ph = None, 0.0, {}, None
        self.art = None         # art(bg) -> the cover with its corners in that colour (None: see-through)
        self.card, self.lit = RoundBox(self, px(12)), False
        self.img = self.create_image(p, p, anchor="nw")
        x, anchor = (self.W / 2, "n") if round_cover else (p, "nw")
        y = p + c + px(8)
        self.t1 = self.create_text(x, y, text=ellipsize(title, self.tf, c), anchor=anchor, font=self.tf)
        self.t2 = self.create_text(x, y + lh + px(2), text=ellipsize(sub, self.sf, c), anchor=anchor, font=self.sf)
        self.play = self.create_image(0, 0, state="hidden", tags="play")
        self.bind("<Enter>", lambda e: self._go("hov", 1.0, 160))
        self.bind("<Leave>", lambda e: self._go("hov", 0.0, 160))
        self.bind("<ButtonRelease-1>", self._click)
        for ev in menu_events():
            self.bind(ev, lambda e: (self.on_menu(e) if self.on_menu else None) or "break")
        self.redraw()

    def _alive(self):
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def load(self, _photo=None):
        """Show the cover; also what to call once one that had to be fetched is here.
        At rest its corners are filled with the page's colour, which Tk draws much faster
        than see-through ones; only the tile under the pointer needs those."""
        # A cover can finish loading after its tile was rebuilt (slow disks, macOS CI).
        if self.art and self._alive():
            ph = self.art(None if self.hov else self.cget("bg"))
            if ph is not None and ph is not self.photo:
                self.photo = ph
                self.itemconfigure(self.img, image=ph)

    def recolor(self, bg):
        if self._alive():
            self.config(bg=bg)
            self.redraw()
            self.load()

    def _play_at(self):
        r = px(20)
        return self.pad + self.cover - r - px(8), r

    def _click(self, e):
        at, r = self._play_at()
        if self.on_play and (e.x - at) ** 2 + (e.y - at) ** 2 <= (r + px(4)) ** 2:
            return self.on_play()
        if self.on_open:
            self.on_open()
        elif self.on_play:
            self.on_play()

    def redraw(self):
        bg, hov = self.cget("bg"), round(self.hov * 8) / 8
        self.itemconfigure(self.t1, fill=COLORS["fg"])
        self.itemconfigure(self.t2, fill=COLORS["dim"])
        if hov:
            self.card.put(0, 0, self.W, self.H, _mix(bg, COLORS["card"], hov))
        else:
            self.card.hide()
        if bool(self.hov) != self.lit:
            self.lit = bool(self.hov)
            self.load()
        if not self.on_play:
            return
        if not hov:
            return self.itemconfigure(self.play, state="hidden")
        at, r = self._play_at()
        y = at + (1 - hov) * px(8)
        if skin.NATIVE:
            self.delete("dot")
            k = r * (0.7 + 0.3 * hov)
            self.create_oval(at - k, y - k, at + k, y + k, fill=COLORS["accent"], outline="", tags="dot")
            icons.draw(self, "play", at + px(1), y, px(18) * (0.7 + 0.3 * hov), "#000000", tag="dot")
            return
        box = 2 * r

        def make():
            im = skin.tinted(skin.disc_mask(box, box * (0.7 + 0.3 * hov) - 1), COLORS["accent"])
            im.paste((0, 0, 0, 255), (px(1), 0), skin.icon_mask("play", box, px(18), 0.7 + 0.3 * hov))
            return im
        self._ph = skin.photo(self, ("tileplay", box, hov, COLORS["accent"]), make)
        self.itemconfigure(self.play, image=self._ph, state="normal")
        self.coords(self.play, at, y)


def menu_events():
    """The events that open a context menu: right-click everywhere; on a Mac also
    the two-finger click Tk reports as Button-2, and Ctrl-click."""
    if sys.platform == "darwin":
        return ("<Button-2>", "<Button-3>", "<Control-Button-1>")
    return ("<Button-3>",)
