"""Ember's icons, as line drawings on a Tk canvas.

Shapes are described in a unit box from -1 to 1 (y down) and placed with
draw(canvas, name, cx, cy, size, colour, scale, t), so they are sharp at any DPI
and can be scaled, recoloured and morphed. `t` is the morph amount for icons that
change shape (play <-> pause, heart outline -> filled).

A Mac draws them straight onto its canvas. Windows and Linux canvases have no
smoothing, so there skin.py hands draw() a stand-in canvas that paints a smooth
picture instead.
"""
import math

NAMES = ("play", "pause", "playpause", "prev", "next", "shuffle", "repeat", "repeat_one",
         "heart", "download", "check", "more", "search", "gear", "queue", "lyrics",
         "volume", "mute", "up", "down", "back", "close", "grid", "list", "plus", "minus",
         "refresh", "library_add", "home", "library", "moon", "note", "person", "offline")

# play and pause as two quads each, vertex for vertex, so one can morph into the other
_PLAY = [[(-0.42, -0.6), (0.1, -0.3), (0.1, 0.3), (-0.42, 0.6)],
         [(0.1, -0.3), (0.62, 0.0), (0.62, 0.0), (0.1, 0.3)]]
_PAUSE = [[(-0.46, -0.56), (-0.2, -0.56), (-0.2, 0.56), (-0.46, 0.56)],
          [(0.2, -0.56), (0.46, -0.56), (0.46, 0.56), (0.2, 0.56)]]


def lerp(a, b, t):
    return a + (b - a) * t


def _arc(cx, cy, r, a0, a1, n=14, ry=None):
    """Points along an arc: degrees, 0 = right, 90 = down (y grows downwards)."""
    ry = r if ry is None else ry
    return [(cx + r * math.cos(math.radians(lerp(a0, a1, i / n))),
             cy + ry * math.sin(math.radians(lerp(a0, a1, i / n)))) for i in range(n + 1)]


def _bezier(p0, p1, p2, p3, n=16):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append(tuple(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d
                         for a, b, c, d in zip(p0, p1, p2, p3)))
    return out


def _heart_pts(n=48):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x = 16 * math.sin(a) ** 3
        y = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
        pts.append((x / 18.5, -(y + 2.5) / 18.5))
    return pts


def _gear_pts(teeth=8, inner=0.6, outer=0.82):
    """A cog: flat teeth with sloping sides."""
    pts = []
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        for r, off in ((inner, -0.285), (outer, -0.165), (outer, 0.165), (inner, 0.285)):
            pts.append((r * math.cos(a + off), r * math.sin(a + off)))
    return pts


def _moon_pts(n=16, r=0.74, bx=0.36, by=-0.3, br=0.6):
    """A crescent: a circle with a second one, up and to the right, cut out of it."""
    d = math.hypot(bx, by)
    to = math.atan2(by, bx)
    a = math.acos((r * r + d * d - br * br) / (2 * r * d))      # where the circles cross,
    b = math.acos((br * br + d * d - r * r) / (2 * br * d))     # seen from each centre
    outer = [to + a + (2 * math.pi - 2 * a) * i / (2 * n) for i in range(2 * n + 1)]
    inner = [to + math.pi + b - 2 * b * i / n for i in range(1, n)]
    return [(r * math.cos(t), r * math.sin(t)) for t in outer] + \
           [(bx + br * math.cos(t), by + br * math.sin(t)) for t in inner]


_HEART = _heart_pts()
_GEAR = _gear_pts()
_MOON = _moon_pts()
# Repeat: one half of the loop, its corners rounded; the other half is the same turned round.
_LOOP = [(-0.74, 0.12), (-0.74, -0.16)] + _arc(-0.4, -0.16, 0.34, 180, 270) + [(0.6, -0.5)]
# Shuffle: one strand rises through the middle, the other falls and is cut where they cross.
_RISE = [(-0.8, 0.48), (-0.6, 0.48)] + _bezier((-0.6, 0.48), (-0.1, 0.48), (0.0, -0.48), (0.5, -0.48)) + [(0.7, -0.48)]
_FALL = [(x, -y) for x, y in _RISE]


def draw(cv, name, cx, cy, size, color, scale=1.0, t=1.0, tag="icon", width=None, bg=None):
    """Draw icon `name` centred at (cx, cy), `size` px across."""
    k = size / 2.0 * scale
    w = width or max(1.4, size * 0.092 * scale)

    def P(x, y):
        return cx + x * k, cy + y * k

    def poly(points, fill=color, outline="", ww=None):
        flat = [c for p in points for c in P(*p)]
        cv.create_polygon(flat, fill=fill, outline=outline, tags=tag,
                          width=(ww or w) if outline else 1, joinstyle="round")

    def solid(points, r=0.1):
        """A filled shape with its corners rounded off by a stroke of its own colour."""
        poly(points, outline=color, ww=max(1.0, 2 * r * k))

    def line(points, ww=None):
        cv.create_line([c for p in points for c in P(*p)], fill=color, width=ww or w,
                       capstyle="round", joinstyle="round", tags=tag)

    def oval(x0, y0, x1, y1, fill="", outline=color, ww=None):
        a, b = P(x0, y0)
        c, d = P(x1, y1)
        cv.create_oval(a, b, c, d, fill=fill, outline=outline, width=ww or w, tags=tag)

    def box(x0, y0, x1, y1, r):
        """The outline of a rounded box."""
        pts = (_arc(x1 - r, y0 + r, r, -90, 0, 6) + _arc(x1 - r, y1 - r, r, 0, 90, 6)
               + _arc(x0 + r, y1 - r, r, 90, 180, 6) + _arc(x0 + r, y0 + r, r, 180, 270, 6))
        poly(pts, fill="", outline=color)

    if name in ("play", "pause", "playpause"):
        # t=0 play, t=1 pause
        m = 0.0 if name == "play" else 1.0 if name == "pause" else t
        for qa, qb in zip(_PLAY, _PAUSE):
            solid([(lerp(a[0], b[0], m), lerp(a[1], b[1], m)) for a, b in zip(qa, qb)], 0.08)
    elif name in ("prev", "next"):
        s = -1 if name == "prev" else 1
        solid([(-0.5 * s, -0.5), (0.26 * s, 0.0), (-0.5 * s, 0.5)], 0.1)
        line([(0.58 * s, -0.52), (0.58 * s, 0.52)], ww=max(w, 0.2 * k))
    elif name == "heart":
        # outline always; t grows the fill out from the middle
        poly(_HEART, fill="", outline=color)
        if t > 0.02:
            poly([(x * t, y * t + (1 - t) * 0.08) for x, y in _HEART], fill=color, outline=color)
    elif name == "download":
        line([(0, -0.74), (0, 0.24)])
        line([(-0.38, -0.14), (0, 0.24), (0.38, -0.14)])
        line([(-0.7, 0.36), (-0.7, 0.54)] + _arc(-0.52, 0.54, 0.18, 180, 90, 5)
             + _arc(0.52, 0.54, 0.18, 90, 0, 5) + [(0.7, 0.36)])
    elif name == "check":
        line([(-0.58, 0.04), (-0.18, 0.44), (0.6, -0.4)], ww=w * 1.15)
    elif name == "more":
        for x in (-0.62, 0.0, 0.62):
            oval(x - 0.155, -0.155, x + 0.155, 0.155, fill=color, outline="")
    elif name == "search":
        oval(-0.72, -0.72, 0.34, 0.34)
        line([(0.2, 0.2), (0.72, 0.72)])
    elif name == "gear":
        poly(_GEAR, fill="", outline=color)
        oval(-0.25, -0.25, 0.25, 0.25)
    elif name == "queue":
        for y, x1 in ((-0.56, 0.74), (-0.08, 0.74), (0.4, -0.02)):
            line([(-0.74, y), (x1, y)])
        solid([(0.36, 0.22), (0.72, 0.44), (0.36, 0.66)], 0.07)
    elif name == "lyrics":       # a microphone
        poly(_arc(0, -0.48, 0.29, 180, 360, 12) + _arc(0, -0.08, 0.29, 0, 180, 12), fill="", outline=color)
        line([(-0.6, -0.1)] + _arc(0, -0.08, 0.6, 180, 0, 20) + [(0.6, -0.1)])
        line([(0, 0.54), (0, 0.82)])
    elif name in ("volume", "mute"):
        solid([(-0.74, -0.2), (-0.46, -0.2), (-0.08, -0.5), (-0.08, 0.5), (-0.46, 0.2), (-0.74, 0.2)], 0.07)
        if name == "volume":
            line(_arc(-0.06, 0, 0.42, -46, 46, 10))
            line(_arc(-0.06, 0, 0.8, -46, 46, 14))
        else:
            line([(0.26, -0.24), (0.74, 0.24)])
            line([(0.26, 0.24), (0.74, -0.24)])
    elif name == "shuffle":
        line(_RISE)
        cut = len(_FALL) // 2
        line([p for p in _FALL[:cut] if p[0] < -0.2])
        line([p for p in _FALL[cut:] if p[0] > 0.1])
        for y in (-0.48, 0.48):
            line([(0.5, y - 0.26), (0.76, y), (0.5, y + 0.26)])
    elif name in ("repeat", "repeat_one"):
        for s in (1, -1):
            line([(x * s, y * s) for x, y in _LOOP])
            line([(0.38 * s, -0.78 * s), (0.66 * s, -0.5 * s), (0.38 * s, -0.22 * s)])
        if name == "repeat_one":
            line([(-0.1, -0.06), (0.05, -0.18), (0.05, 0.2)], ww=w * 0.9)
    elif name in ("up", "down", "back"):
        if name == "back":
            line([(0.26, -0.58), (-0.32, 0.0), (0.26, 0.58)])
        else:
            s = -1 if name == "up" else 1
            line([(-0.58, -0.27 * s), (0.0, 0.31 * s), (0.58, -0.27 * s)])
    elif name == "close":
        line([(-0.52, -0.52), (0.52, 0.52)])
        line([(-0.52, 0.52), (0.52, -0.52)])
    elif name == "grid":
        for x in (-0.68, 0.12):
            for y in (-0.68, 0.12):
                box(x, y, x + 0.56, y + 0.56, 0.12)
    elif name == "list":
        for y in (-0.55, 0.0, 0.55):
            oval(-0.76, y - 0.11, -0.54, y + 0.11, fill=color, outline="")
            line([(-0.26, y), (0.74, y)])
    elif name in ("plus", "minus"):
        line([(-0.62, 0), (0.62, 0)])
        if name == "plus":
            line([(0, -0.62), (0, 0.62)])
    elif name == "library_add":
        box(-0.72, -0.72, 0.72, 0.72, 0.22)
        line([(0, -0.34), (0, 0.34)])
        line([(-0.34, 0), (0.34, 0)])
    elif name == "refresh":
        line(_arc(0, 0, 0.64, -30, -330, 26))
        line([(0.62, -0.72), (0.58, -0.32), (0.18, -0.36)])
    elif name == "home":
        line([(-0.76, -0.04), (0, -0.7), (0.76, -0.04)])
        line([(-0.54, -0.2), (-0.54, 0.68), (0.54, 0.68), (0.54, -0.2)])
    elif name == "library":
        line([(-0.62, -0.68), (-0.62, 0.68)])
        line([(-0.2, -0.68), (-0.2, 0.68)])
        line([(0.22, -0.62), (0.62, 0.66)])
    elif name == "moon":
        poly(_MOON, fill="", outline=color)
    elif name == "note":         # a song
        for x in (-0.46, 0.46):
            oval(x - 0.24, 0.34, x + 0.24, 0.78)
        line([(-0.22, 0.54), (-0.22, -0.54), (0.7, -0.74), (0.7, 0.54)])
    elif name == "person":       # an artist
        oval(-0.34, -0.74, 0.34, -0.06)
        line(_arc(0, 0.72, 0.64, 180, 360, 20, ry=0.46))
    elif name == "offline":      # a cloud, crossed out
        poly(_arc(-0.36, 0.18, 0.34, 90, 250, 10) + _arc(0.02, -0.12, 0.42, 205, 345, 12)
             + _arc(0.44, 0.2, 0.32, 290, 450, 10), fill="", outline=color)
        line([(-0.66, -0.7), (0.66, 0.76)])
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
