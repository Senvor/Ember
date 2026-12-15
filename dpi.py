"""Sharp text on scaled Windows displays (125%, 150%, ...).

Without this, Windows draws Ember at 100% and stretches the picture, which
makes everything soft. enable() must run before tk.Tk(). Fonts are in points,
so Tk grows them by itself; px() grows the pixel sizes (padding, row height,
album art) by the same amount.
"""
import os

SCALE = 1.0


def enable():
    """Per-monitor DPI aware, so Windows never bitmap-stretches the window (or the
    icons it draws for it). Best API first; each older Windows falls back."""
    if os.name != "nt":
        return
    try:
        import ctypes
        try:
            # Windows 10 1703+: per-monitor v2 (title bar and dialogs scale too)
            if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return
        except Exception:
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Windows 8.1+: per-monitor
            return
        except Exception:
            pass
        ctypes.windll.user32.SetProcessDPIAware()  # Vista / 7: system aware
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
