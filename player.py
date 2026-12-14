"""Audio playback through libmpv (python-mpv). Audio only, no video."""
import os
import sys

# On Windows, let python-mpv find libmpv-2.dll next to the app, or inside
# the PyInstaller bundle when running the built Ember.exe.
_dirs = [os.path.dirname(os.path.abspath(sys.argv[0]))]
if hasattr(sys, "_MEIPASS"):
    _dirs.insert(0, sys._MEIPASS)
if os.name == "nt":
    os.environ["PATH"] = os.pathsep.join(_dirs + [os.environ.get("PATH", "")])
    for _d in _dirs:
        try:
            os.add_dll_directory(_d)
        except (AttributeError, OSError):
            pass

if os.name != "nt":
    # Linux and macOS builds carry their own libmpv; use it before any
    # system copy. Running from source still finds the system libmpv.
    import ctypes.util
    import glob
    _own = []
    for _d in _dirs:
        _own += sorted(glob.glob(os.path.join(_d, "libmpv*.dylib")))
        _own += sorted(glob.glob(os.path.join(_d, "libmpv.so*")))
    if _own:
        _find = ctypes.util.find_library
        ctypes.util.find_library = lambda n: _own[0] if n == "mpv" else _find(n)

import threading  # noqa: E402
import time  # noqa: E402

import mpv  # noqa: E402


class Player:
    """Two mpv "decks" so songs can crossfade. The second deck is only created
    the first time a crossfade happens, so with crossfade off Ember runs one
    small mpv like before. Gapless: the next song can be appended to mpv's
    own playlist so it starts with no gap (on_advance tells the UI)."""

    def __init__(self, on_end=None, on_error=None, on_advance=None):
        self._on_end = on_end
        self._on_error = on_error
        self._on_advance = on_advance
        self.volume = 70
        self.fade = [1.0, 1.0]
        self.gain = [0.0, 0.0]
        self.cur = 0
        self._appended = False
        self._fading = None
        self.decks = [self._make(0)]
        self.mpv = self.decks[0]  # older code reads player.mpv

    def _make(self, idx):
        base = dict(video=False, ytdl=False, vid="no",
                    cache="yes", demuxer_max_bytes="8MiB",  # small buffer, low RAM
                    audio_display="no", terminal=False)
        try:
            m = mpv.MPV(gapless_audio="weak", prefetch_playlist="yes", **base)
        except Exception:  # an older libmpv without these options
            m = mpv.MPV(**base)

        @m.event_callback("end-file")
        def _ended(event):
            if idx != self.cur:
                return  # the deck we just faded out of
            # Only advance on natural end, not when we load the next song.
            reason = getattr(event.data, "reason", None)
            if reason in (0, "eof", mpv.MpvEventEndFile.EOF):
                if self._appended:
                    # mpv carries straight on into the song we appended
                    self._appended = False
                    if self._on_advance:
                        self._on_advance()
                elif self._on_end:
                    self._on_end()
            elif self._on_error and reason in (4, "error", mpv.MpvEventEndFile.ERROR):
                self._appended = False
                self._on_error(getattr(event.data, "error", None))
        return m

    @property
    def deck(self):
        return self.decks[self.cur]

    @staticmethod
    def _headers(d, headers):
        d["http-header-fields"] = [f"{k}: {v}" for k, v in (headers or {}).items()
                                   if k.lower() != "accept-encoding"]

    def _apply(self, i):
        try:
            self.decks[i].volume = max(0, min(100, self.volume * self.fade[i]))
        except Exception:
            pass

    def _stop_others(self):
        self._fading = None
        for j, d in enumerate(self.decks):
            if j != self.cur:
                try:
                    d.stop()
                except Exception:
                    pass
        self.fade[self.cur] = 1.0
        self._apply(self.cur)

    def play(self, url, headers=None, gain=None):
        self._stop_others()
        self._appended = False
        d = self.deck
        self._headers(d, headers)
        if gain is not None:
            self.set_gain(gain)
        try:
            d.command("playlist-clear")
        except Exception:
            pass
        d.play(url)
        d.pause = False

    def crossfade(self, url, headers, seconds, gain=None):
        """Start url on the other deck and fade the two over `seconds`."""
        if seconds <= 0:
            return self.play(url, headers, gain)
        if len(self.decks) < 2:
            self.decks.append(self._make(1))
        old, new = self.cur, 1 - self.cur
        self._fading = None
        self._appended = False
        d = self.decks[new]
        self._headers(d, headers)
        self.fade[new] = 0.0
        self._apply(new)
        self.cur = new
        if gain is not None:
            self.set_gain(gain)
        try:
            d.command("playlist-clear")
        except Exception:
            pass
        d.play(url)
        d.pause = False
        token = self._fading = object()

        def run():
            steps = max(1, int(seconds * 10))
            for k in range(1, steps + 1):
                if self._fading is not token:
                    return
                f = k / steps
                self.fade[new], self.fade[old] = f, 1.0 - f
                self._apply(new)
                self._apply(old)
                time.sleep(seconds / steps)
            if self._fading is token:
                self._fading = None
                try:
                    self.decks[old].stop()
                except Exception:
                    pass
                self.fade[new] = 1.0
                self._apply(new)
        threading.Thread(target=run, daemon=True).start()

    @property
    def fading(self):
        return self._fading is not None

    def append(self, url, headers=None):
        """Queue the next song inside mpv so it starts with no gap."""
        d = self.deck
        try:
            d.command("playlist-clear")
            self._headers(d, headers)
            d.command("loadfile", url, "append")
            self._appended = True
        except Exception:
            self._appended = False
        return self._appended

    def drop_appended(self):
        """The queue changed: forget the song we lined up for gapless play."""
        if self._appended:
            self._appended = False
            try:
                self.deck.command("playlist-clear")
            except Exception:
                pass

    @property
    def appended(self):
        return self._appended

    def set_gain(self, db, deck=None):
        """Loudness normalisation: a gain in dB for the song on this deck."""
        i = self.cur if deck is None else deck
        db = float(db or 0.0)
        self.gain[i] = db
        d = self.decks[i]
        try:
            d["volume-gain"] = db
            return
        except Exception:
            pass
        try:  # libmpv older than 0.36: a tiny volume filter does the same
            d.af = f"lavfi=[volume={db:.2f}dB]" if db else ""
        except Exception:
            pass

    def toggle(self):
        if self._fading is not None:
            self._stop_others()  # finish the crossfade now
        self.deck.pause = not self.deck.pause

    @property
    def paused(self):
        return bool(self.deck.pause)

    def stop(self):
        self._appended = False
        for d in self.decks:
            try:
                d.stop()
            except Exception:
                pass

    def seek(self, seconds):
        try:
            self.deck.seek(seconds, reference="absolute")
        except Exception:
            pass

    def position(self):
        return self.deck.time_pos or 0.0

    def duration(self):
        return self.deck.duration or 0.0

    def set_volume(self, v):
        self.volume = max(0, min(100, int(v)))
        for i in range(len(self.decks)):
            self._apply(i)

    def close(self):
        for d in self.decks:
            try:
                d.terminate()
            except Exception:
                pass
