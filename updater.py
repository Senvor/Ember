"""Checks GitHub for a newer Ember and installs it.

The installed Ember downloads the new Ember-Setup-x64.exe, checks it against
the SHA-256 in the release's SHA256SUMS.txt, runs it with a small progress
window and starts again. A release without SHA256SUMS.txt (older ones), the
portable zip and running from source just open the Releases page instead.
"""
import hashlib
import json
import os
import subprocess
import sys
import shutil
import tempfile
import time
import urllib.parse
import urllib.request

from version import VERSION

REPO = "Senvor/Ember"
SUMS = "SHA256SUMS.txt"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"


def _ver(tag):
    try:
        return tuple(int(x) for x in tag.lstrip("vV").split("."))
    except ValueError:
        return (0,)


def check(timeout=8):
    """Returns (tag, setup_url, sums_url) if a newer release exists, else None.

    setup_url is None when the release has no installer or no SHA256SUMS.txt:
    then the update can't be checked, so Ember only offers the Releases page."""
    req = urllib.request.Request(API, headers={"User-Agent": f"Ember/{VERSION}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rel = json.load(r)
    tag = rel.get("tag_name", "")
    if _ver(tag) <= _ver(VERSION):
        return None
    assets = rel.get("assets") or []
    setup = next((a["browser_download_url"] for a in assets
                  if a.get("name", "").lower().startswith("ember-setup")
                  and a["name"].lower().endswith(".exe")), None)
    sums = next((a["browser_download_url"] for a in assets
                 if a.get("name", "").lower() == SUMS.lower()), None)
    if not sums:
        setup = None  # no checksum published: never install it silently
    return tag, setup, sums


def parse_sums(text):
    """{file name: sha256 hex} from sha256sum output ("<hash>  <name>" or "<hash> *<name>")."""
    out = {}
    for line in text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        h, name = parts[0].lower(), parts[1].strip().lstrip("*")
        if len(h) == 64 and all(c in "0123456789abcdef" for c in h):
            out[os.path.basename(name)] = h
    return out


def expected_hash(setup_url, sums_url, timeout=15):
    """The SHA-256 the release lists for the installer. Raises if it isn't there."""
    if not sums_url:
        raise IOError("This release has no checksum, download it from the Releases page")
    req = urllib.request.Request(sums_url, headers={"User-Agent": f"Ember/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read(1024 * 1024).decode("utf-8", "replace")
    name = urllib.parse.unquote(setup_url.rsplit("/", 1)[-1])
    h = parse_sums(text).get(name)
    if not h:
        raise IOError(f"{SUMS} doesn't list {name}")
    return h


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def can_self_update():
    """True when this Ember was put on the PC by the installer."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    return os.path.isfile(os.path.join(exe_dir, "unins000.exe"))


def _clear_old(max_age=86400):
    """Installers from earlier launches that were never used (a day old or more)."""
    tmp = tempfile.gettempdir()
    try:
        names = [n for n in os.listdir(tmp) if n.startswith("ember-update-")]
    except OSError:
        return
    for n in names:
        folder = os.path.join(tmp, n)
        try:
            if time.time() - os.path.getmtime(folder) > max_age:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


def download(url, sums_url, progress=None):
    """Downloads the new installer into a fresh private temp folder and checks
    its SHA-256 against the release's SHA256SUMS.txt. Returns its path.
    Raises (and deletes what it downloaded) if anything doesn't match."""
    want = expected_hash(url, sums_url)
    _clear_old()
    folder = tempfile.mkdtemp(prefix="ember-update-")
    new = os.path.join(folder, "Ember-Setup-update.exe")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": f"Ember/{VERSION}"})
        h = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=30) as r, open(new, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done * 100 // total)
        if total and done != total:
            raise IOError("Download was cut off, try again")
        if h.hexdigest() != want:
            raise IOError("The update didn't match its checksum, so it wasn't installed")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return new


MARKER = os.path.join(tempfile.gettempdir(), "ember_updating")


def updating():
    """True while an update is being installed (so a second launch can wait)."""
    try:
        return time.time() - os.path.getmtime(MARKER) < 180  # stale after 3 min
    except OSError:
        return False


def install(setup):
    """Once Ember closes, run the installer with a small progress window,
    then start Ember again."""
    exe = os.path.abspath(sys.executable)
    folder = os.path.dirname(os.path.abspath(setup))  # the private mkdtemp() folder
    if not os.path.basename(folder).startswith("ember-update-"):
        raise ValueError("Only installers fetched (and checked) by download() are run")
    bat = os.path.join(folder, "ember_update.bat")
    # The paths go through the environment, not the script: cmd reads a .bat in the
    # OEM code page, which breaks user names with letters outside it.
    env = dict(os.environ, EMBER_SETUP=setup, EMBER_MARKER=MARKER, EMBER_EXE=exe,
               EMBER_FOLDER=folder)
    with open(bat, "w", encoding="ascii", newline="") as f:
        f.write(
            "@echo off\r\n"
            "timeout /t 2 /nobreak >nul\r\n"
            'start "" /wait "%EMBER_SETUP%" /SILENT /SUPPRESSMSGBOXES /NORESTART /SP-\r\n'
            'del "%EMBER_SETUP%" >nul 2>&1\r\n'
            'del "%EMBER_MARKER%" >nul 2>&1\r\n'
            'start "" "%EMBER_EXE%"\r\n'
            'cd /d "%TEMP%" & rmdir /s /q "%EMBER_FOLDER%"\r\n')
    with open(MARKER, "w", encoding="utf-8") as f:
        f.write(setup)
    subprocess.Popen(["cmd", "/c", bat], creationflags=0x08000000 | 0x00000008,
                     close_fds=True, env=env)  # no window, detached
