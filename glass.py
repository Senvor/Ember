"""Frosted glass look, done cheaply.

Tk can't blur or make widgets see-through, so Ember fakes it: the album art
is blurred into a tiny backdrop (64x40 px), stretched to fill the window,
and the panels are tinted from the backdrop's colour. All the blurring
happens on that tiny image, so a song change costs a few milliseconds even
on an old Celeron.
"""
from PIL import Image, ImageEnhance, ImageFilter, ImageStat

SMALL = (64, 40)
BG = (18, 18, 18)          # #121212
ACCENT = (255, 106, 26)    # #ff6a1a


def _hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v))) for v in c)


def _mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def default_backdrop():
    """No song yet: dark, with a soft ember glow in one corner."""
    img = Image.new("RGB", SMALL, BG)
    glow = Image.new("RGB", SMALL, _mix(BG, ACCENT, 0.35))
    mask = Image.new("L", SMALL, 0)
    mask.paste(255, (0, SMALL[1] // 2, SMALL[0] // 3, SMALL[1]))
    img.paste(glow, mask=mask.filter(ImageFilter.GaussianBlur(9)))
    return img.filter(ImageFilter.GaussianBlur(4))


def backdrop(art):
    """Album art (PIL image, any size) -> tiny blurred, darkened backdrop."""
    img = art.convert("RGB").resize(SMALL, Image.BILINEAR)
    img = img.filter(ImageFilter.GaussianBlur(5))
    img = ImageEnhance.Color(img).enhance(1.25)
    return ImageEnhance.Brightness(img).enhance(0.55)


def fill(small, w, h):
    """Stretch the tiny backdrop to the window. Bilinear on a blurred image looks smooth."""
    return small.resize((max(w, 1), max(h, 1)), Image.BILINEAR)


def tints(small):
    """Panel colours that sit on top of the backdrop like frosted glass."""
    mean = ImageStat.Stat(small).mean[:3]
    base = _mix(mean, BG, 0.5)                 # glass absorbs most of the colour
    # keep text readable: never let the glass get bright
    lum = 0.2126 * base[0] + 0.7152 * base[1] + 0.0722 * base[2]
    if lum > 34:
        base = tuple(v * 34 / lum for v in base)
    white = (255, 255, 255)
    return {
        "PANEL": _hex(_mix(base, white, 0.045)),
        "CARD": _hex(_mix(base, white, 0.085)),
        "ROW": _hex(_mix(base, white, 0.07)),
        "SEL": _hex(_mix(base, white, 0.13)),
        "EDGE": _hex(_mix(base, white, 0.16)),   # the bright rim of the glass
        "BG": _hex(mean),
    }
