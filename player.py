"""Audio playback through libmpv (python-mpv). Audio only, no video."""
import os
import sys

# On Windows, let python-mpv find libmpv-2.dll sitting next to the app.
_here = os.path.dirname(os.path.abspath(sys.argv[0]))
if os.name == "nt":
    os.environ["PATH"] = _here + os.pathsep + os.environ.get("PATH", "")

import mpv  # noqa: E402


class Player:
    def __init__(self, on_end=None):
        self.mpv = mpv.MPV(
            video=False, ytdl=False, vid="no",
            cache="yes", demuxer_max_bytes="8MiB",  # small buffer, low RAM
            audio_display="no", terminal=False,
        )
        self._on_end = on_end

        @self.mpv.event_callback("end-file")
        def _ended(event):
            # Only advance on natural end, not when we load the next song.
            reason = getattr(event.data, "reason", None)
            if self._on_end and reason in (0, "eof", mpv.MpvEventEndFile.EOF):
                self._on_end()

    def play(self, url):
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
