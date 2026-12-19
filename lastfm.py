"""Last.fm scrobbling with your own API key (off unless you set it up).

Settings live in lastfm.json in Ember's data folder: api key, user name and
on/off. The API secret and the session key Last.fm gives back go to the OS
keychain (Windows Credential Manager, macOS Keychain, Secret Service on Linux)
through the `keyring` package when it is installed and working; otherwise
they fall back to lastfm.json (Android, or a desktop with no keychain). The
password is only sent once, to log in (auth.getMobileSession), and is never
stored.

A song is scrobbled once it has played for half its length or 4 minutes,
whichever comes first (songs under 30 seconds never count). Scrobbles that
can't be sent (no internet) wait in scrobbles.json and go out next time.
"""
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import storage

API = "https://ws.audioscrobbler.com/2.0/"
CONF = os.path.join(storage.DATA, "lastfm.json")
QUEUE = os.path.join(storage.DATA, "scrobbles.json")
_lock = threading.Lock()


KEYRING_SERVICE = "Ember Last.fm"
SECRET_FIELDS = ("secret", "session")
_kr = None        # the keyring module, False when there's none that works
_kr_cache = {}    # what was read from or written to the keychain this run


def _keyring():
    """The keyring module when a real OS keychain is there, else None."""
    global _kr
    if _kr is None:
        _kr = False
        if not os.environ.get("EMBER_NO_KEYRING"):
            try:
                import keyring
                from keyring.backends import fail
                backend = keyring.get_keyring()
                if not isinstance(backend, fail.Keyring) and getattr(backend, "priority", 1) > 0:
                    _kr = keyring
            except Exception:  # not installed (Android) or no usable backend
                _kr = False
    return _kr or None


def _kr_get(field):
    if field not in _kr_cache:
        try:
            _kr_cache[field] = _keyring().get_password(KEYRING_SERVICE, field) or ""
        except Exception:
            return ""
    return _kr_cache[field]


def _kr_set(field, value):
    kr = _keyring()
    if value:
        kr.set_password(KEYRING_SERVICE, field, value)
    else:
        try:
            kr.delete_password(KEYRING_SERVICE, field)
        except Exception:  # nothing stored
            pass
    _kr_cache[field] = value or ""


def load():
    c = storage._load(CONF, {})
    if c.get("keyring"):
        if _keyring():
            for f in SECRET_FIELDS:
                c[f] = _kr_get(f)
        else:  # keychain gone (e.g. copied to another PC): log in again
            for f in SECRET_FIELDS:
                c[f] = ""
    elif any(c.get(f) for f in SECRET_FIELDS) and _keyring():
        try:  # move an older plain-text lastfm.json into the keychain
            save(c)
        except Exception:
            pass
    c.pop("keyring", None)
    return c


def save(conf):
    conf = dict(conf)
    conf.pop("keyring", None)
    if _keyring():
        try:
            for f in SECRET_FIELDS:
                _kr_set(f, conf.get(f, ""))
        except Exception:
            pass  # keychain refused: keep them in the file as before
        else:
            for f in SECRET_FIELDS:
                conf.pop(f, None)
            conf["keyring"] = True
    storage._save(CONF, conf)


def enabled():
    c = load()
    return bool(c.get("on") and c.get("key") and c.get("secret") and c.get("session"))


def status():
    """{"on", "user", "linked", "has_key", "pending"} for the Settings screen."""
    c = load()
    return {"on": bool(c.get("on")), "user": c.get("user", ""),
            "linked": bool(c.get("session")), "has_key": bool(c.get("key") and c.get("secret")),
            "pending": len(storage._load(QUEUE, []))}


def _sign(params, secret):
    raw = "".join(k + str(params[k]) for k in sorted(params) if k not in ("format", "callback"))
    return hashlib.md5((raw + secret).encode("utf-8")).hexdigest()


def _call(params, secret, post=True):
    params = dict(params)
    params["api_sig"] = _sign(params, secret)
    params["format"] = "json"
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(API, data=data if post else None,
                                 headers={"User-Agent": "Ember"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            out = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            out = json.loads(e.read().decode("utf-8"))
        except Exception:
            raise RuntimeError(f"Last.fm answered {e.code}")
    if isinstance(out, dict) and out.get("error"):
        raise RuntimeError(out.get("message") or f"Last.fm error {out['error']}")
    return out


def login(key, secret, user, password):
    """Link an account. Returns the user name. Raises with Last.fm's message on failure."""
    key, secret, user = key.strip(), secret.strip(), user.strip()
    out = _call({"method": "auth.getMobileSession", "username": user,
                 "password": password, "api_key": key}, secret)
    sess = (out.get("session") or {})
    if not sess.get("key"):
        raise RuntimeError("Last.fm didn't return a session")
    save({"on": True, "key": key, "secret": secret, "user": sess.get("name") or user,
          "session": sess["key"]})
    return sess.get("name") or user


def logout():
    c = load()
    save({"on": False, "key": c.get("key", ""), "secret": c.get("secret", "")})


def set_on(on):
    c = load()
    c["on"] = bool(on)
    save(c)


def _base(c, method):
    return {"method": method, "api_key": c["key"], "sk": c["session"]}


def _secs(d):
    total = 0
    for p in str(d or "").split(":"):
        if not p.strip().isdigit():
            return 0
        total = total * 60 + int(p)
    return total


def now_playing(track, duration=0):
    """Tell Last.fm what's playing. Quietly does nothing when off or offline."""
    if not enabled():
        return False
    c = load()
    p = _base(c, "track.updateNowPlaying")
    p.update(artist=_artist(track), track=track.get("title", ""))
    d = int(duration or _secs(track.get("duration")))
    if d:
        p["duration"] = d
    try:
        _call(p, c["secret"])
        return True
    except Exception:
        return False


def _artist(track):
    return (track.get("artist") or "").split(",")[0].strip() or "Unknown"


def should_scrobble(played_seconds, duration):
    """Last.fm's rule: over 30 s long, and played half of it or 4 minutes."""
    if duration and duration < 30:
        return False
    need = min(duration / 2.0, 240) if duration else 240
    return played_seconds >= need


def scrobble(track, started_at=None, duration=0):
    """Queue a scrobble and try to send everything waiting. Returns how many went out."""
    if not enabled():
        return 0
    item = {"artist": _artist(track), "track": track.get("title", ""),
            "timestamp": int(started_at or time.time())}
    d = int(duration or _secs(track.get("duration")))
    if d:
        item["duration"] = d
    with _lock:
        q = storage._load(QUEUE, [])
        q.append(item)
        storage._save(QUEUE, q[-2000:])
    return flush()


def flush():
    """Send waiting scrobbles, 50 at a time. Keeps them if Last.fm can't be reached."""
    if not enabled():
        return 0
    c = load()
    sent = 0
    with _lock:
        q = storage._load(QUEUE, [])
        while q:
            batch = q[:50]
            p = _base(c, "track.scrobble")
            for i, it in enumerate(batch):
                for k, v in it.items():
                    p[f"{k}[{i}]"] = v
            try:
                _call(p, c["secret"])
            except Exception:
                break
            q = q[len(batch):]
            sent += len(batch)
            storage._save(QUEUE, q)
    return sent
