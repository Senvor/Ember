"""Checks GitHub for a newer Ember and installs it.

The installed Ember downloads the new Ember-Setup-x64.exe, runs it with a
small progress window and starts again. The portable zip and running from source just open the
Releases page instead.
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
    """Returns (tag, setup_url) if a newer release exists, else None."""
    req = urllib.request.Request(API, headers={"User-Agent": f"Ember/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rel = json.load(r)
    tag = rel.get("tag_name", "")
    if _ver(tag) <= _ver(VERSION):
        return None
    setup = next((a["browser_download_url"] for a in rel.get("assets", [])
                  if a.get("name", "").lower().startswith("ember-setup")
                  and a["name"].lower().endswith(".exe")), None)
    return tag, setup


def can_self_update():
    """True when this Ember was put on the PC by the installer."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    return os.path.isfile(os.path.join(exe_dir, "unins000.exe"))


def download(url, progress=None):
    """Downloads the new installer to the temp folder. Returns its path."""
    new = os.path.join(tempfile.gettempdir(), "Ember-Setup-update.exe")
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


MARKER = os.path.join(tempfile.gettempdir(), "ember_updating")


def updating():
    """True while an update is being installed (so a second launch can wait)."""
    try:
        import time
        return time.time() - os.path.getmtime(MARKER) < 180  # stale after 3 min
    except OSError:
        return False


def install(setup):
    """Once Ember closes, run the installer with a small progress window,
    then start Ember again."""
    exe = os.path.abspath(sys.executable)
    bat = os.path.join(tempfile.gettempdir(), "ember_update.bat")
    with open(MARKER, "w") as f:
        f.write(setup)
    with open(bat, "w") as f:
        f.write(
            "@echo off\r\n"
            "timeout /t 2 /nobreak >nul\r\n"
            f'start "" /wait "{setup}" /SILENT /SUPPRESSMSGBOXES /NORESTART /SP-\r\n'
            f'del "{setup}" >nul 2>&1\r\n'
            f'del "{MARKER}" >nul 2>&1\r\n'
            f'start "" "{exe}"\r\n'
            'del "%~f0"\r\n')
    subprocess.Popen(["cmd", "/c", bat], creationflags=0x08000000 | 0x00000008,
                     close_fds=True)  # no window, detached
