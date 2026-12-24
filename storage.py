"""Settings, playlists, history and downloads, kept in the OS app data folder."""
import json
import os
import threading
import time
import shutil
import sys

BASE = os.path.dirname(os.path.abspath(sys.argv[0]))  # where the app lives
RES = getattr(sys, "_MEIPASS", BASE)  # bundled files (assets) in the built exe


def _data_dir():
    """Where Ember keeps your stuff, the normal place for each OS.

    Windows: %APPDATA%\\Ember   macOS: ~/Library/Application Support/Ember
    Linux: ~/.local/share/Ember   (EMBER_DATA overrides, used by the tests)
    """
    if os.environ.get("EMBER_DATA"):
        return os.environ["EMBER_DATA"]
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        root = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
    elif sys.platform == "darwin":
        root = os.path.join(home, "Library", "Application Support")
    else:
        root = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    return os.path.join(root, "Ember")


def _songs_dir():
    # Songs are big, so on Windows they go in Local (it doesn't roam).
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA") \
            and not os.environ.get("EMBER_DATA"):
        return os.path.join(os.environ["LOCALAPPDATA"], "Ember", "Songs")
    return os.path.join(DATA, "Songs")


DATA = _data_dir()
os.makedirs(DATA, exist_ok=True)
SETTINGS = os.path.join(DATA, "settings.json")
PLAYLISTS = os.path.join(DATA, "playlists.json")
HISTORY = os.path.join(DATA, "history.json")
SAVED = os.path.join(DATA, "saved.json")  # downloaded songs: id -> track + file

# Older versions saved these next to Ember.exe. Move them over once.
for _p in (SETTINGS, PLAYLISTS, HISTORY):
    _old = os.path.join(BASE, os.path.basename(_p))
    if _old != _p and os.path.isfile(_old) and not os.path.isfile(_p):
        try:
            shutil.move(_old, _p)
        except OSError:
            pass


def _load(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _load_user(path):
    """One of your own files (settings, playlists, history, downloads).

    A good read refreshes a .bak copy. A damaged file is set aside as .corrupt
    and the .bak is used, so the next save can't replace your data with nothing."""
    data = None
    for attempt in range(5):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            break
        except FileNotFoundError:
            break
        except OSError:  # locked for a moment (antivirus): never take that for "empty"
            time.sleep(0.05 * (attempt + 1))
        except ValueError:
            break
    if isinstance(data, dict):
        _copy(path, path + ".bak")
        return data
    if os.path.isfile(path):
        _copy(path, path + ".corrupt")
    old = _load(path + ".bak", {})
    return old if isinstance(old, dict) else {}


def _copy(src, dst):
    try:
        shutil.copyfile(src, dst + ".tmp")
        os.replace(dst + ".tmp", dst)
    except OSError:
        pass


_swap = threading.Lock()   # one file put in place at a time: Windows refuses two at once


def _save(path, data):
    # A temp name per thread: two workers saving the same file at once must
    # never write into one temp file.
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    for attempt in range(5):
        try:
            with _swap:
                os.replace(tmp, path)  # atomic, never leaves a half-written file
            return
        except PermissionError:
            # Windows refuses while something (a read, an antivirus scan) has the
            # file open for a moment: wait a little and try again.
            if attempt == 4:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            time.sleep(0.05 * (attempt + 1))


def load_settings():
    s = _load_user(SETTINGS)
    s.setdefault("volume", 70)
    s.setdefault("geometry", "980x600")
    s.setdefault("queue", [])
    s.setdefault("normalize", True)     # even out loud and quiet songs
    s.setdefault("crossfade", 0)        # seconds, 0 = off
    s.setdefault("gapless", True)
    s.setdefault("auto_offline", False)  # keep Daily Mix and On repeat downloaded
    s.setdefault("offline_cap_mb", 500)
    s.setdefault("discord", True)       # Rich Presence (needs a client ID, see discord_rpc.py)
    return s


def save_settings(s):
    _save(SETTINGS, s)


def load_playlists():
    return _load_user(PLAYLISTS)


def save_playlists(p):
    _save(PLAYLISTS, p)


def load_history():
    return _load_user(HISTORY)


def save_history(h):
    _save(HISTORY, h)


def music_dir():
    """Downloaded songs live in the app data folder (see _songs_dir)."""
    d = _songs_dir()
    os.makedirs(d, exist_ok=True)
    return d


def load_saved():
    saved = _load_user(SAVED)
    # Forget songs whose file was deleted or moved outside the app.
    return {k: v for k, v in saved.items() if os.path.isfile(v.get("file", ""))}


def save_saved(s):
    _save(SAVED, s)
