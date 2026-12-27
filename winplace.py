"""Where the main window opens: fully on screen, inside the work area (never under
the taskbar or with its title bar above the top edge), on a monitor that exists.

The maths is plain functions so the smoke test can check it without a display.
Rectangles are (left, top, right, bottom) in physical pixels, which is what Tk
uses once the process is DPI aware (dpi.enable() runs before tk.Tk()).
"""
import os
import re

_GEO = re.compile(r"^\s*(\d+)x(\d+)(?:([+-]-?\d+)([+-]-?\d+))?\s*$")


def parse(geo):
    """'980x600+12+34' -> (980, 600, 12, 34); no position -> (w, h, None, None)."""
    m = _GEO.match(geo or "")
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    if m.group(3) is None:
        return w, h, None, None
    return w, h, int(m.group(3).replace("+", "", 1)), int(m.group(4).replace("+", "", 1))


def _overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)


def place(w, h, x, y, works, primary, frame=(8, 31), min_size=(0, 0)):
    """The window's (w, h, x, y).

    w, h: the inside size Tk is asked for; x, y: the saved frame position or None.
    works: every monitor's work area; primary: the main monitor's work area.
    frame: (border, title bar) in pixels, so the whole outer window fits.
    """
    bx, title = frame
    works = [r for r in works if r[2] > r[0] and r[3] > r[1]] or [primary]
    # Which monitor: the one the saved title bar is on, if it's really on one.
    mon = None
    if x is not None and y is not None:
        bar = (x + bx, y, x + bx + max(w, 1), y + title)   # the strip you grab to move it
        best = max(works, key=lambda r: _overlap(bar, r))
        # At least a good piece of the title bar has to be visible, and grabbable.
        if _overlap(bar, best) >= min(w, 120) * max(1, title // 2):
            mon = best
    restore = mon is not None
    mon = mon or primary
    ml, mt, mr, mb = mon
    # Cap the size to the work area (outer size = inside + borders + title bar).
    max_w = max(min_size[0], (mr - ml) - 2 * bx)
    max_h = max(min_size[1], (mb - mt) - title - bx)
    w, h = min(w, max_w), min(h, max_h)
    ow, oh = w + 2 * bx, h + title + bx
    if not restore:
        x = ml + ((mr - ml) - ow) // 2
        y = mt + ((mb - mt) - oh) // 2
    # Clamp: no edge outside the work area, title bar never above its top.
    x = max(ml, min(x, mr - ow))
    y = max(mt, min(y, mb - oh))
    return w, h, x, y


def geometry(w, h, x, y):
    return f"{w}x{h}+{x}+{y}"


# ---------- reading the monitors ----------
def monitors(root):
    """(work areas of every monitor, the primary's work area)."""
    if os.name == "nt":
        try:
            return _win_monitors()
        except Exception:
            pass
    try:
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        vx, vy = root.winfo_vrootx(), root.winfo_vrooty()
        r = (vx, vy, vx + sw, vy + sh)
        return [r], r
    except Exception:
        return [(0, 0, 1280, 720)], (0, 0, 1280, 720)


def _win_monitors():
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    u = ctypes.windll.user32
    works, primary = [], None
    proc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                              ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hmon, _hdc, _rect, _data):
        nonlocal primary
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if u.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcWork
            area = (r.left, r.top, r.right, r.bottom)
            works.append(area)
            if mi.dwFlags & 1:   # MONITORINFOF_PRIMARY
                primary = area
        return 1
    u.EnumDisplayMonitors(None, None, proc(cb), 0)
    if primary is None:
        r = wintypes.RECT()
        u.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)   # SPI_GETWORKAREA
        primary = (r.left, r.top, r.right, r.bottom)
    return works or [primary], primary
