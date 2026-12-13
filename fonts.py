"""Bundled fonts: Inter for the interface, JetBrains Mono for numbers.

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
MONO, MONO_BOLD = "Consolas", "Consolas"


def _files():
    return glob.glob(os.path.join(storage.RES, "assets", "fonts", "*.ttf"))


def _register():
    files = _files()
    if os.name == "nt":
        import ctypes
        add = ctypes.windll.gdi32.AddFontResourceExW
        for f in files:
            add(f, 0x10, 0)  # FR_PRIVATE: only this process sees it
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
    global UI, UI_SEMI, MONO, MONO_BOLD, _SEMI_BOLD
    try:
        _register()
    except Exception:
        pass
    from tkinter import font
    have = set(font.families(root))
    if "Inter" in have:
        UI = "Inter"
        if "Inter SemiBold" in have:      # Windows lists it as its own family
            UI_SEMI = "Inter SemiBold"
        else:                             # fontconfig picks SemiBold for bold
            UI_SEMI, _SEMI_BOLD = "Inter", True
    if "JetBrains Mono" in have:
        MONO = MONO_BOLD = "JetBrains Mono"


def semi(size):
    """Font tuple for headings and buttons."""
    return (UI_SEMI, size, "bold") if _SEMI_BOLD else (UI_SEMI, size)
