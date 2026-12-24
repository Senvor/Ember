"""Vector icons drawn straight onto a Tk canvas, so they stay crisp at any DPI and
can be animated (scaled, recoloured, morphed) for the cost of a few canvas items.

Shapes are described in a unit box from -1 to 1 (y down) and placed with
draw(canvas, name, cx, cy, size, colour, scale, t). `t` is the morph amount for
icons that change shape (play <-> pause, heart outline -> filled).
"""
import math

NAMES = ("play", "pause", "playpause", "prev", "next", "shuffle", "repeat", "repeat_one",
         "heart", "download", "check", "more", "search", "gear", "queue", "lyrics",
         "volume", "mute", "up", "down", "back", "close", "grid", "list", "plus",
         "refresh", "library_add", "home", "library", "moon")

# play and pause as two quads each, vertex for vertex, so one can morph into the other
_PLAY = [[(-0.45, -0.62), (0.1, -0.31), (0.1, 0.31), (-0.45, 0.62)],
         [(0.1, -0.31), (0.68, 0.0), (0.68, 0.0), (0.1, 0.31)]]
_PAUSE = [[(-0.52, -0.6), (-0.16, -0.6), (-0.16, 0.6), (-0.52, 0.6)],
          [(0.16, -0.6), (0.52, -0.6), (0.52, 0.6), (0.16, 0.6)]]


def _heart_pts(n=40):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x = 16 * math.sin(a) ** 3
        y = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
        pts.append((x / 17.0, -(y + 2.5) / 17.0))
    return pts


_HEART = _heart_pts()


def _gear_pts():
    pts, teeth = [], 8
    for i in range(teeth * 4):
        a = 2 * math.pi * i / (teeth * 4) + math.pi / (teeth * 4)
        r = 0.86 if (i % 4) in (0, 1) else 0.62
        pts.append((r * math.cos(a), r * math.sin(a)))
    return pts


_GEAR = _gear_pts()


def _moon_pts(n=14, r=0.74, bx=0.36, by=-0.3, br=0.6):
    """A crescent: a circle with a second one, up and to the right, cut out of it."""
    d = math.hypot(bx, by)
    to = math.atan2(by, bx)
    a = math.acos((r * r + d * d - br * br) / (2 * r * d))      # where the circles cross,
    b = math.acos((br * br + d * d - r * r) / (2 * br * d))     # seen from each centre
    outer = [to + a + (2 * math.pi - 2 * a) * i / (2 * n) for i in range(2 * n + 1)]
    inner = [to + math.pi + b - 2 * b * i / n for i in range(1, n)]
    return [(r * math.cos(t), r * math.sin(t)) for t in outer] + \
           [(bx + br * math.cos(t), by + br * math.sin(t)) for t in inner]


def lerp(a, b, t):
    return a + (b - a) * t


_MOON = _moon_pts()


def draw(cv, name, cx, cy, size, color, scale=1.0, t=1.0, tag="icon", width=None, bg=None):
    """Draw icon `name` centred at (cx, cy), `size` px across."""
    k = size / 2.0 * scale
    w = width or max(1.4, size * 0.095 * scale)

    def P(x, y):
        return cx + x * k, cy + y * k

    def poly(points, fill=color, outline="", smooth=False):
        flat = [c for p in points for c in P(*p)]
        cv.create_polygon(flat, fill=fill, outline=outline, smooth=smooth, tags=tag,
                          width=w if outline else 1, joinstyle="round")

    def line(points, arrow=None, ww=None):
        flat = [c for p in points for c in P(*p)]
        kw = {}
        if arrow:
            a = max(3.0, k * 0.5)
            kw = dict(arrow=arrow, arrowshape=(a, a, a * 0.55))
        cv.create_line(flat, fill=color, width=ww or w, capstyle="round", joinstyle="round",
                       tags=tag, **kw)

    def oval(x0, y0, x1, y1, fill="", outline=color, ww=None):
        a, b = P(x0, y0)
        c, d = P(x1, y1)
        cv.create_oval(a, b, c, d, fill=fill, outline=outline, width=ww or w, tags=tag)

    if name in ("play", "pause", "playpause"):
        # t=0 play, t=1 pause
        m = 0.0 if name == "play" else 1.0 if name == "pause" else t
        for qa, qb in zip(_PLAY, _PAUSE):
            poly([(lerp(a[0], b[0], m), lerp(a[1], b[1], m)) for a, b in zip(qa, qb)])
    elif name in ("prev", "next"):
        s = -1 if name == "prev" else 1
        poly([(-0.5 * s, -0.58), (0.38 * s, 0.0), (-0.5 * s, 0.58)])
        a, b = P(0.42 * s, -0.58)
        c, d = P(0.62 * s, 0.58)
        cv.create_rectangle(min(a, c), b, max(a, c), d, fill=color, outline="", tags=tag)
    elif name == "heart":
        # outline always; t grows the fill out from the middle
        poly(_HEART, fill="", outline=color)
        if t > 0.02:
            poly([(x * t, y * t + (1 - t) * 0.08) for x, y in _HEART], fill=color, outline=color)
    elif name == "download":
        line([(0, -0.72), (0, 0.32)])
        line([(-0.38, -0.06), (0, 0.32), (0.38, -0.06)])
        line([(-0.6, 0.7), (0.6, 0.7)])
    elif name == "check":
        line([(-0.55, 0.02), (-0.15, 0.42), (0.6, -0.4)], ww=w * 1.15)
    elif name == "more":
        for x in (-0.66, 0.0, 0.66):
            oval(x - 0.19, -0.19, x + 0.19, 0.19, fill=color, outline="")
    elif name == "search":
        oval(-0.7, -0.7, 0.3, 0.3)
        line([(0.22, 0.22), (0.72, 0.72)])
    elif name == "gear":
        poly(_GEAR, fill="", outline=color)
        oval(-0.26, -0.26, 0.26, 0.26)
    elif name == "queue":
        for y, x1 in ((-0.55, 0.7), (-0.15, 0.7), (0.25, 0.05)):
            line([(-0.7, y), (x1, y)])
        poly([(0.25, 0.12), (0.72, 0.42), (0.25, 0.72)])
    elif name == "lyrics":       # a microphone
        oval(-0.32, -0.8, 0.32, 0.22)
        cv.create_arc(*P(-0.56, -0.3), *P(0.56, 0.5), start=180, extent=180, style="arc",
                      outline=color, width=w, tags=tag)
        line([(0, 0.5), (0, 0.8)])
        line([(-0.3, 0.8), (0.3, 0.8)])
    elif name in ("volume", "mute"):
        poly([(-0.75, -0.25), (-0.4, -0.25), (0.02, -0.62), (0.02, 0.62), (-0.4, 0.25), (-0.75, 0.25)])
        if name == "volume":
            for r in (0.32, 0.62):
                cv.create_arc(*P(0.02 - r, -r), *P(0.02 + r, r), start=-45, extent=90,
                              style="arc", outline=color, width=w, tags=tag)
        else:
            line([(0.3, -0.3), (0.78, 0.18)])
            line([(0.3, 0.18), (0.78, -0.3)])
    elif name == "shuffle":
        line([(-0.75, 0.5), (-0.3, 0.5), (0.25, -0.5), (0.72, -0.5)], arrow="last")
        line([(-0.75, -0.5), (-0.3, -0.5), (-0.08, -0.1)])
        line([(0.05, 0.12), (0.25, 0.5), (0.72, 0.5)], arrow="last")
    elif name in ("repeat", "repeat_one"):
        line([(-0.7, 0.2), (-0.7, -0.45), (0.6, -0.45)], arrow="last")
        line([(0.7, -0.2), (0.7, 0.45), (-0.6, 0.45)], arrow="last")
        if name == "repeat_one":
            line([(-0.08, -0.12), (0.06, -0.24), (0.06, 0.26)], ww=w * 0.9)
    elif name in ("up", "down", "back"):
        if name == "back":
            line([(0.25, -0.6), (-0.35, 0.0), (0.25, 0.6)])
        else:
            s = -1 if name == "up" else 1
            line([(-0.6, -0.25 * s), (0.0, 0.3 * s), (0.6, -0.25 * s)])
    elif name == "close":
        line([(-0.55, -0.55), (0.55, 0.55)])
        line([(-0.55, 0.55), (0.55, -0.55)])
    elif name == "grid":
        for x in (-0.7, 0.1):
            for y in (-0.7, 0.1):
                a, b = P(x, y)
                c, d = P(x + 0.6, y + 0.6)
                cv.create_rectangle(a, b, c, d, outline=color, width=w, tags=tag)
    elif name == "list":
        for y in (-0.55, 0.0, 0.55):
            oval(-0.78, y - 0.1, -0.58, y + 0.1, fill=color, outline="")
            line([(-0.35, y), (0.75, y)])
    elif name == "plus":
        line([(0, -0.65), (0, 0.65)])
        line([(-0.65, 0), (0.65, 0)])
    elif name == "library_add":
        a, b = P(-0.72, -0.72)
        c, d = P(0.72, 0.72)
        cv.create_rectangle(a, b, c, d, outline=color, width=w, tags=tag)
        line([(0, -0.38), (0, 0.38)])
        line([(-0.38, 0), (0.38, 0)])
    elif name == "refresh":
        cv.create_arc(*P(-0.62, -0.62), *P(0.62, 0.62), start=60, extent=290, style="arc",
                      outline=color, width=w, tags=tag)
        poly([(0.22, -0.88), (0.7, -0.52), (0.18, -0.3)])
    elif name == "home":
        line([(-0.72, -0.05), (0, -0.7), (0.72, -0.05)])
        line([(-0.5, -0.22), (-0.5, 0.7), (0.5, 0.7), (0.5, -0.22)])
    elif name == "library":
        line([(-0.6, -0.7), (-0.6, 0.7)])
        line([(-0.2, -0.7), (-0.2, 0.7)])
        line([(0.2, -0.62), (0.62, 0.66)])
    elif name == "moon":
        poly(_MOON, fill="", outline=color)
    else:
        raise ValueError(f"no icon {name!r}")


def progress_ring(cv, cx, cy, size, frac, color, track, tag="icon"):
    """A thin ring that fills clockwise: download progress."""
    r = size / 2.0
    w = max(1.5, size * 0.09)
    cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline=track, width=w, tags=tag)
    if frac > 0:
        cv.create_arc(cx - r, cy - r, cx + r, cy + r, start=90, extent=-359.9 * min(1.0, frac),
                      style="arc", outline=color, width=w, tags=tag)
