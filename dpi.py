"""Sharp text on scaled Windows displays (125%, 150%, ...).

Without this, Windows draws Ember at 100% and stretches the picture, which
makes everything soft. enable() must run before tk.Tk(). Fonts are in points,
so Tk grows them by itself; px() grows the pixel sizes (padding, row height,
album art) by the same amount.
"""
import os

SCALE = 1.0


def enable():
    if os.name != "nt":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # Windows 8.1+
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()  # older Windows
    except Exception:
        pass


def init(root):
    """Reads the display's scale once the Tk window exists."""
    global SCALE
    try:
        SCALE = max(1.0, round(root.winfo_fpixels("1i") / 96 * 4) / 4)
    except Exception:
        SCALE = 1.0
    return SCALE


def px(v):
    """Scales a pixel size, or a tuple of them."""
    if isinstance(v, (tuple, list)):
        return tuple(px(x) for x in v)
    return int(round(v * SCALE))


def scale_geometry(geo, old, new):
    """Resizes a saved 'WxH+X+Y' from one scale to another (position kept)."""
    try:
        size, _, pos = geo.partition("+")
        w, h = (int(x) for x in size.split("x"))
        f = new / (old or 1.0)
        out = f"{int(w * f)}x{int(h * f)}"
        return out + ("+" + pos if pos else "")
    except Exception:
        return geo
