"""Bundled fonts: Space Grotesk for the interface, headings and logo, and
JetBrains Mono for times and small tags.

Both are under the SIL Open Font License (see assets/fonts). On Windows they
are loaded privately for Ember only, so nothing gets installed on the PC.
If loading fails for any reason, Ember falls back to Segoe UI and Consolas.
"""
import glob
import os
import shutil
import subprocess
import sys

import storage

UI, UI_SEMI = "Segoe UI", "Segoe UI Semibold"
_SEMI_BOLD = False  # no separate SemiBold family: ask for bold of the UI font
_MONO_UP = 0
MONO, MONO_BOLD = "Consolas", "Consolas"
DISPLAY = None  # bold Space Grotesk for the logo and headings
# Tk on macOS draws a point as one pixel (72 dpi) where Windows and Linux use 96,
# so the same sizes came out a quarter smaller there. K evens it out.
K = 96 / 72.0 if sys.platform == "darwin" else 1.0


def _sz(size):
    return int(round(size * K))


def ui(size, *style):
    """Font tuple for body text."""
    return (UI, _sz(size)) + style


def _files():
    return glob.glob(os.path.join(storage.RES, "assets", "fonts", "*.ttf"))


def _register():
    files = _files()
    if os.name == "nt":
        import ctypes
        add = ctypes.windll.gdi32.AddFontResourceExW
        for f in files:
            add(f, 0x10, 0)  # FR_PRIVATE: only this process sees it
    elif sys.platform == "darwin":
        import ctypes
        cf = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        ct = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/CoreText.framework/CoreText")
        cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
        cf.CFURLCreateFromFileSystemRepresentation.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool]
        ct.CTFontManagerRegisterFontsForURL.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        for f in files:
            b = f.encode()
            url = cf.CFURLCreateFromFileSystemRepresentation(None, b, len(b), False)
            ct.CTFontManagerRegisterFontsForURL(url, 1, None)  # 1 = this process only
    elif sys.platform.startswith("linux"):
        d = os.path.join(os.path.expanduser("~"), ".local", "share", "fonts", "ember")
        os.makedirs(d, exist_ok=True)
        new = False
        for f in files:
            dst = os.path.join(d, os.path.basename(f))
            if not os.path.isfile(dst):
                shutil.copy(f, dst)
                new = True
        if new:
            subprocess.run(["fc-cache", "-f", d], capture_output=True)


def load(root):
    """Call once after tk.Tk() exists. Picks the bundled fonts if they loaded."""
    global UI, UI_SEMI, MONO, MONO_BOLD, _SEMI_BOLD, _MONO_UP, DISPLAY
    try:
        _register()
    except Exception:
        pass
    from tkinter import font
    have = set(font.families(root))
    if "Space Grotesk" in have:
        # Medium for body text, Bold for headings, buttons and the logo
        UI = "Space Grotesk Medium" if "Space Grotesk Medium" in have else "Space Grotesk"
        UI_SEMI, _SEMI_BOLD = "Space Grotesk", True
        DISPLAY = "Space Grotesk"
    for name in ("JetBrains Mono Medium", "JetBrains Mono"):
        if name in have:
            MONO = MONO_BOLD = name
            break


def semi(size):
    """Font tuple for headings and buttons."""
    return (UI_SEMI, _sz(size), "bold") if _SEMI_BOLD else (UI_SEMI, _sz(size))


def mono(size):
    """Font tuple for times and small tags."""
    return (MONO, _sz(size + _MONO_UP))


def display(size):
    """Font tuple for the logo and headings."""
    return (DISPLAY, _sz(size), "bold") if DISPLAY else semi(size)


# ---- emoji and symbols the installed fonts can't draw ----
# Tk asks fontconfig for a fallback font per character on Linux; with no emoji font
# installed (common on minimal distros) a name like "Desi vibes \u2728" shows an empty
# box. safe() keeps every character some installed font covers and drops the rest
# (with the joiners and variation selectors that belong to them). Windows and macOS
# always ship an emoji font, so text passes through unchanged there.
_covered = {}
_JOINERS = {0x200D, 0xFE0E, 0xFE0F, 0x20E3}


def _symbol(cp):
    return (0x2190 <= cp <= 0x2BFF or 0x1F000 <= cp <= 0x1FAFF or 0x1F1E6 <= cp <= 0x1F1FF
            or 0x3030 == cp or 0x303D == cp or 0x3297 <= cp <= 0x3299)


def covered(ch):
    """True if some installed font has this character (fontconfig; Linux only)."""
    cp = ord(ch)
    if cp in _covered:
        return _covered[cp]
    ok = True
    if sys.platform.startswith("linux") and shutil.which("fc-list"):
        try:
            out = subprocess.run(["fc-list", f":charset={cp:x}", "family"], capture_output=True,
                                 text=True, timeout=3).stdout
            ok = bool(out.strip())
        except Exception:
            ok = True
    _covered[cp] = ok
    return ok


def safe(text):
    """`text` without the symbols no installed font can draw (see above)."""
    if not text or not sys.platform.startswith("linux"):
        return text
    if not any(_symbol(ord(c)) for c in text):
        return text
    out, drop = [], False
    for c in text:
        cp = ord(c)
        if cp in _JOINERS or 0x1F3FB <= cp <= 0x1F3FF:   # joiners, skin tones
            if not drop:
                out.append(c)
            continue
        if _symbol(cp):
            drop = not covered(c)
            if drop:
                continue
        else:
            drop = False
        out.append(c)
    import re
    res = re.sub(r"[ \t]{2,}", " ", "".join(out))
    res = re.sub(r"[ \t]+(\n|$)", r"\1", res)
    return res if res.strip() else text
