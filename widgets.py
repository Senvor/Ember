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
