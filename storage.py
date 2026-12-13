"""Settings and playlists saved as small JSON files next to the app."""
import json
import os
import sys

BASE = os.path.dirname(os.path.abspath(sys.argv[0]))  # where settings are saved
RES = getattr(sys, "_MEIPASS", BASE)  # bundled files (assets) in the built exe
SETTINGS = os.path.join(BASE, "settings.json")
PLAYLISTS = os.path.join(BASE, "playlists.json")
HISTORY = os.path.join(BASE, "history.json")


def _load(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)  # atomic, never leaves a half-written file


def load_settings():
    s = _load(SETTINGS, {})
    s.setdefault("volume", 70)
    s.setdefault("geometry", "980x600")
    s.setdefault("queue", [])
    return s


def save_settings(s):
    _save(SETTINGS, s)


def load_playlists():
    return _load(PLAYLISTS, {})


def save_playlists(p):
    _save(PLAYLISTS, p)


def load_history():
    return _load(HISTORY, {})


def save_history(h):
    _save(HISTORY, h)
