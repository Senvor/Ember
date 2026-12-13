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

import mpv  # noqa: E402


class Player:
    def __init__(self, on_end=None, on_error=None):
        self.mpv = mpv.MPV(
            video=False, ytdl=False, vid="no",
            cache="yes", demuxer_max_bytes="8MiB",  # small buffer, low RAM
            audio_display="no", terminal=False,
        )
        self._on_end = on_end
        self._on_error = on_error

        @self.mpv.event_callback("end-file")
        def _ended(event):
            # Only advance on natural end, not when we load the next song.
            reason = getattr(event.data, "reason", None)
            if self._on_end and reason in (0, "eof", mpv.MpvEventEndFile.EOF):
                self._on_end()
            elif self._on_error and reason in (4, "error", mpv.MpvEventEndFile.ERROR):
                self._on_error(getattr(event.data, "error", None))

    def play(self, url, headers=None):
        fields = [f"{k}: {v}" for k, v in (headers or {}).items()
                  if k.lower() != "accept-encoding"]
        self.mpv["http-header-fields"] = fields
        self.mpv.play(url)
        self.mpv.pause = False

    def toggle(self):
        self.mpv.pause = not self.mpv.pause

    @property
    def paused(self):
        return bool(self.mpv.pause)

    def stop(self):
        self.mpv.stop()

    def seek(self, seconds):
        try:
            self.mpv.seek(seconds, reference="absolute")
        except Exception:
            pass

    def position(self):
        return self.mpv.time_pos or 0.0

    def duration(self):
        return self.mpv.duration or 0.0

    def set_volume(self, v):
        self.mpv.volume = max(0, min(100, int(v)))

    def close(self):
        try:
            self.mpv.terminate()
        except Exception:
            pass
