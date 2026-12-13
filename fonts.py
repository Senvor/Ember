"""Bundled pixel fonts: Pixelify Sans for the interface, VT323 for numbers,
Press Start 2P for the logo and headings.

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
DISPLAY = None  # Press Start 2P for the logo and headings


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
    """Call once after tk.Tk() exists. Sets UI, UI_SEMI, MONO, MONO_BOLD."""
    global UI, UI_SEMI, MONO, MONO_BOLD, _SEMI_BOLD, _MONO_UP, DISPLAY
    try:
        _register()
    except Exception:
        pass
    from tkinter import font
    have = set(font.families(root))
    if "Pixelify Sans" in have:
        UI = "Pixelify Sans"
        if "Pixelify Sans SemiBold" in have:  # Windows lists it as its own family
            UI_SEMI = "Pixelify Sans SemiBold"
        else:                                 # fontconfig picks SemiBold for bold
            UI_SEMI, _SEMI_BOLD = "Pixelify Sans", True
    if "VT323" in have:
        MONO = MONO_BOLD = "VT323"
        _MONO_UP = 4  # VT323 draws small, so ask for a bigger size
    if "Press Start 2P" in have:
        DISPLAY = "Press Start 2P"


def semi(size):
    """Font tuple for headings and buttons."""
    return (UI_SEMI, size, "bold") if _SEMI_BOLD else (UI_SEMI, size)


def mono(size):
    """Font tuple for times and small tags."""
    return (MONO, size + _MONO_UP)


def display(size):
    """Font tuple for the logo and headings (wide, so it is drawn smaller)."""
    return (DISPLAY, max(6, size - 4)) if DISPLAY else semi(size)
