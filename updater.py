"""Checks GitHub for a newer Ember and swaps in the new Ember.exe.

Only the single-file Ember.exe can replace itself. The folder build and
running from source just open the Releases page instead.
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.request

from version import VERSION

REPO = "Senvor/Ember"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"


def _ver(tag):
    try:
        return tuple(int(x) for x in tag.lstrip("vV").split("."))
    except ValueError:
        return (0,)


def check(timeout=8):
    """Returns (tag, exe_url) if a newer release exists, else None."""
    req = urllib.request.Request(API, headers={"User-Agent": f"Ember/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rel = json.load(r)
    tag = rel.get("tag_name", "")
    if _ver(tag) <= _ver(VERSION):
        return None
    exe = next((a["browser_download_url"] for a in rel.get("assets", [])
                if a.get("name", "").lower() == "ember.exe"), None)
    return tag, exe


def can_self_update():
    """True when running as the one-file Ember.exe on Windows."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    onefile = os.path.abspath(getattr(sys, "_MEIPASS", exe_dir)) != exe_dir
    return onefile and os.access(exe_dir, os.W_OK)


def download(url, progress=None):
    """Downloads the new exe next to the current one. Returns its path."""
    exe = os.path.abspath(sys.executable)
    new = exe + ".new"
    req = urllib.request.Request(url, headers={"User-Agent": f"Ember/{VERSION}"})
    with urllib.request.urlopen(req, timeout=30) as r, open(new, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done * 100 // total)
    if total and done != total:
        os.remove(new)
        raise IOError("Download was cut off, try again")
    return new


def install(new):
    """Once Ember closes, a tiny script moves the new exe in and starts it."""
    exe = os.path.abspath(sys.executable)
    bat = os.path.join(tempfile.gettempdir(), "ember_update.bat")
    with open(bat, "w") as f:
        f.write(
            "@echo off\r\n"
            "set n=0\r\n"
            ":wait\r\n"
            "timeout /t 1 /nobreak >nul\r\n"
            f'move /y "{new}" "{exe}" >nul 2>&1 && goto start\r\n'
            "set /a n+=1\r\n"
            "if %n% lss 30 goto wait\r\n"
            ":start\r\n"
            f'start "" "{exe}"\r\n'
            'del "%~f0"\r\n')
    subprocess.Popen(["cmd", "/c", bat], creationflags=0x08000000 | 0x00000008,
                     close_fds=True)  # no window, detached
