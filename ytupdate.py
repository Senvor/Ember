"""Newer yt-dlp for the installed app, without a new Ember release.

YouTube changes often, and a built Ember carries the yt-dlp it was built with.
ytdlp.json in the repo names the yt-dlp version to use, with the SHA-256 of each
file. The installed app reads it after launch, downloads those files from PyPI
into the data folder, checks them, and uses them from the next start on.

If the new copy doesn't load, Ember drops it and uses the built-in one. Running
from source always uses the installed package (update.bat updates that one).
"""
import hashlib
import importlib
import importlib.machinery
import io
import json
import os
import shutil
import sys
import urllib.parse
import urllib.request
import zipfile

import storage
from version import VERSION

MANIFEST_URL = "https://raw.githubusercontent.com/Senvor/Ember/main/ytdlp.json"
FILE_HOST = "files.pythonhosted.org"
MAX_FILE = 30 * 1024 * 1024
PACKAGES = ("yt_dlp", "yt_dlp_ejs")
DIR = os.path.join(storage.DATA, "ytdlp")
STATE = os.path.join(DIR, "state.json")


class _Finder:
    """Finds yt_dlp in the downloaded folder, ahead of the copy inside Ember.exe
    (a built app looks there before sys.path)."""

    def __init__(self, folder):
        self.folder = folder

    def find_spec(self, name, path=None, target=None):
        if name in PACKAGES:
            return importlib.machinery.PathFinder.find_spec(name, [self.folder])
        if name.split(".")[0] in PACKAGES:
            return importlib.machinery.PathFinder.find_spec(name, path)
        return None


def _ver(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def _frozen():
    return bool(getattr(sys, "frozen", False))


def _state():
    s = storage._load(STATE, {})
    return s if isinstance(s, dict) else {}


def _forget_modules():
    for name in [n for n in sys.modules if n.split(".")[0] in PACKAGES]:
        del sys.modules[name]


def activate():
    """Call before anything imports yt_dlp. Returns the version now in use from the
    data folder, or None for the built-in one. Never raises."""
    if not _frozen():
        return None
    try:
        return _activate()
    except Exception:
        return None


def _activate():
    s = _state()
    v = s.get("version")
    _clean(keep=v)
    if not v:
        return None
    folder = os.path.join(DIR, v)
    if s.get("app") != VERSION or not os.path.isdir(folder):
        # A new Ember brings its own yt-dlp: start again from that one.
        storage._save(STATE, {})
        return None
    finder = _Finder(folder)
    no_pyc = sys.dont_write_bytecode
    sys.dont_write_bytecode = False  # off in built apps: every start would compile it again
    sys.meta_path.insert(0, finder)
    try:
        importlib.import_module("yt_dlp")
        if not s.get("tested"):  # once: the parts yt-dlp would only load at the first song
            importlib.import_module("yt_dlp.extractor.youtube")
            importlib.import_module("yt_dlp_ejs")
            storage._save(STATE, dict(s, tested=True))
        return v
    except Exception:
        import crashlog
        crashlog.log.exception("yt-dlp %s doesn't load, using the built-in one", v)
        sys.meta_path.remove(finder)
        sys.dont_write_bytecode = no_pyc
        _forget_modules()
        storage._save(STATE, {"bad": v, "app": VERSION})
        return None


def _clean(keep):
    """Remove copies that aren't used any more (nothing has them open at startup)."""
    try:
        names = os.listdir(DIR)
    except OSError:
        return
    for n in names:
        p = os.path.join(DIR, n)
        if n != keep and os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "Ember"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise IOError("File is too big")
    return data


def update():
    """Fetch the yt-dlp named in ytdlp.json if it isn't the one in use. Returns its
    version when it is ready for the next start, else None. Blocking: worker thread."""
    if not _frozen():
        return None
    from yt_dlp.version import __version__ as running
    want = json.loads(_get(MANIFEST_URL, 10).decode("utf-8"))
    v = str(want["version"])
    s = _state()
    if s.get("app") != VERSION:
        s = {}
    if not all(x.isdigit() for x in v.split(".")):
        raise ValueError("Bad version in ytdlp.json")
    if v in (s.get("version"), s.get("bad")):
        return None
    builtin = s.get("builtin") or running
    if _ver(v) <= _ver(builtin):
        if s.get("version"):  # ytdlp.json went back: the built-in one is right again
            storage._save(STATE, {})
        return None
    _install(v, want["files"])
    storage._save(STATE, {"version": v, "builtin": builtin, "app": VERSION})
    return v


def _install(v, files):
    os.makedirs(DIR, exist_ok=True)
    tmp = os.path.join(DIR, f"new-{os.getpid()}")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        for f in files:
            u = urllib.parse.urlparse(f["url"])
            if u.scheme != "https" or u.hostname != FILE_HOST:
                raise ValueError("yt-dlp only comes from PyPI")
            data = _get(f["url"])
            if hashlib.sha256(data).hexdigest() != f["sha256"]:
                raise IOError("yt-dlp didn't match its checksum, so it wasn't installed")
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                z.extractall(tmp, [n for n in z.namelist() if n.split("/")[0] in PACKAGES])
        for p in PACKAGES:
            if not os.path.isfile(os.path.join(tmp, p, "__init__.py")):
                raise IOError(f"{p} is missing from the download")
        dest = os.path.join(DIR, v)
        shutil.rmtree(dest, ignore_errors=True)
        os.replace(tmp, dest)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
