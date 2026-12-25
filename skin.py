"""Smooth shapes for the window.

Tk's canvas draws with hard pixel edges on Windows and Linux: circles come out
jagged and thin icons break up. So Ember draws its shapes with Pillow at four times
the size, shrinks them, and shows them as small pictures, each made once and kept.
A Mac smooths canvas drawing itself, and a picture would look soft on its Retina
screen, so there icons and discs stay canvas drawings (NATIVE).

Colours are '#rrggbb'. Pictures belong to one Tk window, so they are kept on it;
whoever shows one also keeps it in an attribute, or Tk would show nothing once the
cache lets go of it.
"""
import math
import sys
from collections import OrderedDict

from PIL import Image, ImageChops, ImageDraw, ImageTk

import icons

NATIVE = sys.platform == "darwin"
K = 4                   # times bigger while drawing
MASKS, PHOTOS = 900, 900     # how many of each are kept

_masks = OrderedDict()


def _keep(store, key, make, cap):
    got = store.get(key)
    if got is None:
        got = store[key] = make()
        while len(store) > cap:
            store.popitem(last=False)
    else:
        store.move_to_end(key)
    return got


# ---------- shapes, as masks (0 = nothing, 255 = full, soft edges between) ----------
def round_mask(w, h, r):
    """A filled box with rounded corners; a pill or a circle when r is half its height."""
    w, h = max(1, int(w)), max(1, int(h))
    r = max(0.0, min(r, w / 2, h / 2))

    def make():
        if r > 0 and min(w, h) > 4 * r and max(w, h) > 96:
            # a big box: only its corners need drawing big
            n = int(math.ceil(r))
            m = Image.new("L", (w, h), 255)
            c = round_mask(4 * n + 2, 4 * n + 2, r)
            e = 4 * n + 2 - n
            for x, y, cx, cy in ((0, 0, 0, 0), (w - n, 0, e, 0), (0, h - n, 0, e), (w - n, h - n, e, e)):
                m.paste(c.crop((cx, cy, cx + n, cy + n)), (x, y))
            return m
        big = Image.new("L", (w * K, h * K), 0)
        ImageDraw.Draw(big).rounded_rectangle((0, 0, w * K - 1, h * K - 1), r * K, fill=255)
        return big.reduce(K)
    return _keep(_masks, ("box", w, h, round(r * 4)), make, MASKS)


def disc_mask(box, d):
    """A circle d px across in the middle of a box x box square (d may be fractional)."""
    q = max(1, round(d * 4)) / 4

    def make():
        big = Image.new("L", (box * K, box * K), 0)
        c, r = box * K / 2 - 0.5, q * K / 2
        ImageDraw.Draw(big).ellipse((c - r, c - r, c + r, c + r), fill=255)
        return big.reduce(K)
    return _keep(_masks, ("disc", box, q), make, MASKS)


def ring_mask(w, h, r, line):
    """The outline of round_mask, `line` px thick, inside its edge."""
    def make():
        inner = Image.new("L", (int(w), int(h)), 0)
        n = max(1, int(math.ceil(line)))
        if line >= 1 and w > 2 * n and h > 2 * n:
            inner.paste(round_mask(w - 2 * n, h - 2 * n, max(0, r - n)), (n, n))
        return ImageChops.subtract(round_mask(w, h, r), inner)
    return _keep(_masks, ("ring", int(w), int(h), round(r * 4), round(line * 4)), make, MASKS)


class _Pen:
    """Stands in for the canvas icons.draw() draws on, painting a mask instead."""

    def __init__(self, box):
        self.im = Image.new("L", (box * K, box * K), 0)
        self.d = ImageDraw.Draw(self.im)

    @staticmethod
    def _pts(flat):
        return [(flat[i] * K - 0.5, flat[i + 1] * K - 0.5) for i in range(0, len(flat), 2)]

    def _stroke(self, pts, width, closed=False):
        """A line with round ends and round corners. Along a curve the pieces meet almost
        straight, so only the ends and real corners need a dot."""
        r = max(0.5, width * K / 2)
        run = pts + pts[:2] if closed else pts
        for (x0, y0), (x1, y1) in zip(run, run[1:]):
            n = math.hypot(x1 - x0, y1 - y0)
            if n:
                ox, oy = (y0 - y1) / n * r, (x1 - x0) / n * r
                self.d.polygon([(x0 + ox, y0 + oy), (x1 + ox, y1 + oy), (x1 - ox, y1 - oy), (x0 - ox, y0 - oy)],
                               fill=255)
        dots = [] if closed else [pts[0], pts[-1]]
        for a, b, c in zip(run, run[1:], run[2:]):
            ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], c[0] - b[0], c[1] - b[1]
            if ux * vx + uy * vy < 0.995 * math.hypot(ux, uy) * math.hypot(vx, vy):
                dots.append(b)
        for x, y in dots:
            self.d.ellipse((x - r, y - r, x + r, y + r), fill=255)

    def create_line(self, flat, width=1, **_):
        self._stroke(self._pts(flat), width)

    def create_polygon(self, flat, fill="", outline="", width=1, **_):
        pts = self._pts(flat)
        if fill:
            self.d.polygon(pts, fill=255)
        if outline:
            self._stroke(pts, width, closed=True)

    def create_oval(self, x0, y0, x1, y1, fill="", outline="", width=1, **_):
        x0, y0, x1, y1 = (v * K - 0.5 for v in (x0, y0, x1, y1))
        r = width * K / 2 if outline else 0
        if fill or outline:
            self.d.ellipse((x0 - r, y0 - r, x1 + r, y1 + r), fill=255)
        if outline and not fill and x1 - x0 > 2 * r and y1 - y0 > 2 * r:
            self.d.ellipse((x0 + r, y0 + r, x1 - r, y1 - r), fill=0)

    def create_arc(self, x0, y0, x1, y1, start=0, extent=90, width=1, **_):
        """Tk counts degrees against the clock, Pillow with it."""
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        n = max(8, int(abs(extent) / 6))
        flat = []
        for i in range(n + 1):
            a = math.radians(start + extent * i / n)
            flat += [cx + rx * math.cos(a), cy - ry * math.sin(a)]
        self._stroke(self._pts(flat), width)

    def mask(self):
        return self.im.reduce(K)


def icon_mask(name, box, size, scale=1.0, t=1.0, width=None):
    """Icon `name` (icons.py), `size` px across, in the middle of a box x box square.
    Sizes and morphs are rounded a little, so an animation reuses its pictures."""
    scale, t, size = round(scale * 25) / 25, round(t * 12) / 12, round(size * 2) / 2

    def make():
        pen = _Pen(box)
        icons.draw(pen, name, box / 2, box / 2, size, "#ffffff", scale, t, width=width)
        return pen.mask()
    return _keep(_masks, ("icon", name, box, size, scale, t, width), make, MASKS)


# ---------- masks to pictures ----------
def rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def tinted(mask, color, alpha=1.0):
    """The mask filled with a colour, see-through where the mask is empty."""
    im = Image.new("RGBA", mask.size, rgb(color) + (0,))
    im.putalpha(mask if alpha >= 1 else mask.point(lambda v: int(v * alpha)))
    return im


def photo(widget, key, make):
    """The Tk picture for `key`, made by make() -> Pillow image the first time."""
    root = widget._root()
    store = root.__dict__.setdefault("_skin", OrderedDict())
    return _keep(store, key, lambda: ImageTk.PhotoImage(make(), master=root), PHOTOS)


def box_photo(widget, w, h, r, color, alpha=1.0, line=None, line_w=0):
    """A rounded box, see-through outside its corners, with an optional outline."""
    w, h = int(w), int(h)

    def make():
        im = tinted(round_mask(w, h, r), color, alpha)
        if line and line_w:
            ring = ring_mask(w, h, r, line_w)
            edge = tinted(ring, line)
            im = Image.alpha_composite(im, edge)
        return im
    return photo(widget, ("box", w, h, round(r * 4), color, round(alpha, 2), line, line_w), make)


def icon_photo(widget, name, size, color, box=None, scale=1.0, t=1.0, width=None, bg=None):
    """An icon on nothing, to lay over a canvas or label; or on bg, which Tk draws faster."""
    box = box or int(size) + 4

    def make():
        mask = icon_mask(name, box, size, scale, t, width)
        if not bg:
            return tinted(mask, color)
        im = Image.new("RGB", mask.size, bg)
        im.paste(rgb(color), (0, 0), mask)
        return im
    return photo(widget, ("icon", name, box, size, color, round(scale * 25), round(t * 12), width, bg), make)


def quarter(r, inside, outside, edge=None, corner="nw", under=None):
    """The r x r corner of a rounded panel: `inside` the panel's colour, `outside`
    what is behind it (a colour, or the backdrop's own pixels in `under`), and the
    panel's 1 px rim. corner: nw, ne, sw or se."""
    n = 4 * r + 2
    fx, fy = "e" in corner, "s" in corner
    at = (n - r if fx else 0, n - r if fy else 0)
    cut = (at[0], at[1], at[0] + r, at[1] + r)
    im = under.convert("RGB").copy() if under is not None else Image.new("RGB", (r, r), rgb(outside))
    if edge and edge != inside:
        im.paste(rgb(edge), (0, 0, r, r), round_mask(n, n, r).crop(cut))
        inner = Image.new("L", (n, n), 0)
        inner.paste(round_mask(n - 2, n - 2, r - 1), (1, 1))
        im.paste(rgb(inside), (0, 0, r, r), inner.crop(cut))
    else:
        im.paste(rgb(inside), (0, 0, r, r), round_mask(n, n, r).crop(cut))
    return im


# ---------- ttk ----------
def element(style, name, looks, border, padding=0):
    """A ttk element drawn from pictures. looks: [(states, image)], the plain one first.
    `border` px at each edge keep their shape and the middle stretches. Called again with
    new colours, it repaints the same pictures (ttk can't redefine an element)."""
    root = style.master
    store = root.__dict__.setdefault("_pieces", {})
    if name in store:
        for ph, (_, im) in zip(store[name], looks):
            ph.paste(im)
        return
    phs = store[name] = [ImageTk.PhotoImage(im, master=root) for _, im in looks]
    style.element_create(name, "image", phs[0],
                         *[tuple(states.split()) + (ph,) for (states, _), ph in zip(looks[1:], phs[1:])],
                         border=border, padding=padding, sticky="nswe")


def slab(w, h, r, color, ring=None, line=2):
    """A rounded box as a see-through image, with an optional outline."""
    im = tinted(round_mask(w, h, r), color)
    if ring:
        im = Image.alpha_composite(im, tinted(ring_mask(w, h, r, line), ring))
    return im
