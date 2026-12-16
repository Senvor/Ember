"""Ember's colours, the same tokens as the Android app (android/.../ui/theme/Theme.kt).

Android has one theme: a fixed dark palette (no light theme, no Material You).
The desktop offers that same Dark theme plus "Glass", which is Dark with the
panels tinted from the playing song's cover (glass.py). Both keep every text
colour at WCAG AA or better; the smoke test checks the pairs.
"""
import colorsys

import glass

# ---- tokens, 1:1 with Theme.kt ----
BG = "#121212"         # page background
PANEL = "#181818"      # surface: sheets, bottom bar, miniplayer base
CARD_LOW = "#1f1f1f"   # lowest elevated card
CARD = "#282828"       # cards, chips, fields
CARD_HI = "#333333"    # pressed / hover / selected surface
FG = "#ffffff"         # primary text and icons
DIM = "#b3b3b3"        # secondary text and icons (>= 4.5:1 on every surface)
FAINT = "#7a7a7a"      # tertiary / disabled (>= 3:1 on Bg and Panel)
LINE = FAINT           # hairlines and chip borders (3:1)
LINE_SOFT = "#3a3a3a"
ACCENT = "#ff6a1a"     # Ember orange
ACCENT_HI = "#ff8a3d"  # accent, hovered
GOLD = "#ffb020"
ON_GLASS = "#d6d6d6"   # secondary text on cover-tinted backdrops

THEMES = (("dark", "Dark"), ("glass", "Glass (cover colours)"))


def theme_of(settings):
    """The saved theme; older versions kept only a glass on/off switch."""
    t = settings.get("theme")
    if t in dict(THEMES):
        return t
    return "glass" if settings.get("glass", True) else "dark"


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def _hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in c)


def mix(a, b, t):
    """Blend two '#rrggbb' colours: t=0 -> a, t=1 -> b."""
    ca, cb = _rgb(a), _rgb(b)
    return _hex([x + (y - x) * t for x, y in zip(ca, cb)])


def palette(name="dark", small=None):
    """Every colour role the window uses, for a theme. `small` is the glass backdrop."""
    p = dict(BG=BG, PANEL=PANEL, CARD_LOW=CARD_LOW, CARD=CARD, CARD_HI=CARD_HI, FG=FG,
             DIM=DIM, FAINT=FAINT, LINE=LINE, LINE_SOFT=LINE_SOFT, ACCENT=ACCENT,
             ACCENT_HI=ACCENT_HI, GOLD=GOLD, ON_GLASS=ON_GLASS, ROW=PANEL, SEL=CARD_HI,
             EDGE=PANEL, HOVER=CARD)
    if name == "glass" and small is not None:
        t = glass.tints(small)
        p.update(PANEL=t["PANEL"], CARD=t["CARD"], CARD_LOW=mix(t["PANEL"], t["CARD"], 0.5),
                 CARD_HI=t["SEL"], ROW=t["PANEL"], SEL=t["SEL"], EDGE=t["EDGE"],
                 HOVER=t["CARD"], BG=t["BG"])
    return p


def for_backdrop(rgb):
    """Port of Color.forBackdrop() (Components.kt): a cover colour safe behind white
    text. Lightness held between 20% and 36%, saturation capped at 80%, then darkened
    until white reads at 4.5:1 (never below 16%)."""
    r, g, b = (v / 255 for v in rgb[:3])
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    s = min(s, 0.8)
    l = max(0.20, min(0.36, l))

    def make(light):
        return tuple(v * 255 for v in colorsys.hls_to_rgb(h, light, s))
    # Checked on the rounded #rrggbb, so rounding can't drop it under 4.5:1.
    c = _hex(make(l))
    while glass.contrast("#ffffff", c) < 4.5 and l > 0.16:
        l -= 0.02
        c = _hex(make(l))
    return c


def vivid(img):
    """The cover's most vivid colour (like Palette's vibrant swatch), as RGB."""
    small = img.convert("RGB").resize((24, 24))
    px = list(small.getdata())
    scored = []
    for c in px:
        h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
        scored.append((s * v if v > 0.25 else 0, c))
    scored.sort(reverse=True)
    top = [c for _, c in scored[:max(8, len(scored) // 10)]]
    if not top or scored[0][0] < 0.08:      # a grey cover: its average colour
        top = px
    return tuple(sum(c[i] for c in top) / len(top) for i in range(3))
