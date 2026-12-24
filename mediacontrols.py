"""The system's own media controls: song, cover and buttons in the Windows volume
overlay, Linux desktops (MPRIS) and the Mac's Now Playing. Media keys come with them,
also while Ember is in the background.

    c = mediacontrols.start(post, hwnd)     None when this system has none
    c.show(track, position, duration, paused)
    c.clear()

post(name, value) is called from any thread: "toggle", "play", "pause", "stop",
"next", "prev" (value None) and "seek" (value = seconds).
"""
import re
import sys
import threading
import time

import crashlog


def cover(track, size=300):
    """A web link to a cover the system can fetch by itself, or ""."""
    t = track.get("thumb") or ""
    if "googleusercontent.com" in t or "ggpht.com" in t:
        t = re.sub(r"=w\d+-h\d+.*$", f"=w{size}-h{size}-l90-rj", t)
    elif track.get("id"):
        t = f"https://i.ytimg.com/vi/{track['id']}/hqdefault.jpg"
    return t if t.startswith("https://") else ""


def start(post, hwnd=0):
    kind = {"win32": _Windows, "darwin": _Mac}.get(sys.platform, _Linux)
    try:
        return kind(post, hwnd)
    except Exception as e:  # an old Windows, no D-Bus session, a package that's missing
        crashlog.log.info("No system media controls: %r", e)
        return None


class _Windows:
    """System Media Transport Controls."""

    def __init__(self, post, hwnd):
        import ctypes
        from ctypes import wintypes
        from winrt.windows.foundation import Uri
        from winrt.windows.media import (MediaPlaybackStatus, MediaPlaybackType,
                                         SystemMediaTransportControlsButton as Button,
                                         SystemMediaTransportControlsTimelineProperties as Timeline)
        from winrt.windows.media.interop import get_for_window
        from winrt.windows.storage.streams import RandomAccessStreamReference
        self._Uri, self._Status, self._Type = Uri, MediaPlaybackStatus, MediaPlaybackType
        self._Timeline, self._Stream = Timeline, RandomAccessStreamReference
        top = ctypes.windll.user32.GetAncestor
        top.argtypes, top.restype = (wintypes.HWND, wintypes.UINT), wintypes.HWND
        c = self.c = get_for_window(top(hwnd, 2) or hwnd)
        c.is_play_enabled = c.is_pause_enabled = c.is_stop_enabled = True
        c.is_next_enabled = c.is_previous_enabled = True
        names = {Button.PLAY: "play", Button.PAUSE: "pause", Button.STOP: "stop",
                 Button.NEXT: "next", Button.PREVIOUS: "prev"}

        def pressed(_sender, args):
            name = names.get(args.button)
            if name:
                post(name, None)
        self._tokens = (c.add_button_pressed(pressed), c.add_playback_position_change_requested(
            lambda _s, a: post("seek", a.requested_playback_position.total_seconds())))
        self._song = None
        self.clear()

    def show(self, track, pos, dur, paused):
        from datetime import timedelta
        c = self.c
        c.is_enabled = True
        c.playback_status = self._Status.PAUSED if paused else self._Status.PLAYING
        if track["id"] != self._song:   # only a new song redraws the overlay
            self._song = track["id"]
            d = c.display_updater
            d.clear_all()
            d.type = self._Type.MUSIC
            d.music_properties.title = track.get("title") or ""
            d.music_properties.artist = track.get("artist") or ""
            url = cover(track)
            if url:
                d.thumbnail = self._Stream.create_from_uri(self._Uri(url))
            d.update()
        if dur > 0:
            t = self._Timeline()
            t.start_time = t.min_seek_time = timedelta(0)
            t.end_time = t.max_seek_time = timedelta(seconds=dur)
            t.position = timedelta(seconds=min(pos, dur))
            c.update_timeline_properties(t)

    def clear(self):
        self._song = None
        self.c.playback_status = self._Status.CLOSED
        self.c.is_enabled = False


class _Linux:
    """MPRIS over D-Bus, which GNOME, KDE and playerctl use."""

    PATH, ROOT, PLAYER = "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2", "org.mpris.MediaPlayer2.Player"
    PROPS = "org.freedesktop.DBus.Properties"
    CALLS = {"PlayPause": "toggle", "Play": "play", "Pause": "pause", "Stop": "stop",
             "Next": "next", "Previous": "prev"}

    def __init__(self, post, _hwnd=0):
        from jeepney import DBusAddress, message_bus
        from jeepney.io.blocking import open_dbus_connection
        self.post = post
        self.lock = threading.Lock()   # guards the state below and sending
        self.track, self.pos, self.dur, self.paused, self.at = None, 0.0, 0.0, True, time.monotonic()
        self.conn = open_dbus_connection(bus="SESSION")
        self.addr = DBusAddress(self.PATH, interface=self.PROPS)
        name = f"{self.ROOT}.ember"
        # 4 = don't wait in line for the name: a second Ember just has no controls
        got = self.conn.send_and_get_reply(message_bus.RequestName(name, 4), timeout=3).body[0]
        if got != 1:
            raise RuntimeError("another Ember has the media controls")
        threading.Thread(target=self._loop, daemon=True).start()

    # ---- what the desktop asks for ----
    def _position(self):
        """In microseconds. It is worked out here: MPRIS clients ask, they aren't told."""
        p = self.pos if self.paused else self.pos + time.monotonic() - self.at
        return int(max(0.0, min(p, self.dur or p)) * 1e6)

    def _track_id(self):
        return "/dev/senvor/ember/track/" + re.sub(r"\W", "_", self.track["id"], flags=re.ASCII)

    def _player(self):
        t, on = self.track, self.track is not None
        meta = {"mpris:trackid": ("o", "/org/mpris/MediaPlayer2/TrackList/NoTrack")}
        if on:
            meta = {"mpris:trackid": ("o", self._track_id()),
                    "xesam:title": ("s", t.get("title") or ""),
                    "xesam:artist": ("as", [t.get("artist") or ""]),
                    "xesam:url": ("s", f"https://music.youtube.com/watch?v={t['id']}")}
            if self.dur > 0:
                meta["mpris:length"] = ("x", int(self.dur * 1e6))
            if cover(t):
                meta["mpris:artUrl"] = ("s", cover(t))
        return {"PlaybackStatus": ("s", "Stopped" if not on else "Paused" if self.paused else "Playing"),
                "Metadata": ("a{sv}", meta), "Position": ("x", self._position()),
                "Rate": ("d", 1.0), "MinimumRate": ("d", 1.0), "MaximumRate": ("d", 1.0),
                "Volume": ("d", 1.0), "CanGoNext": ("b", on), "CanGoPrevious": ("b", on),
                "CanPlay": ("b", True), "CanPause": ("b", on), "CanSeek": ("b", on and self.dur > 0),
                "CanControl": ("b", True)}

    def _root(self):
        return {"Identity": ("s", "Ember"), "DesktopEntry": ("s", "ember"), "CanQuit": ("b", False),
                "CanRaise": ("b", False), "HasTrackList": ("b", False),
                "SupportedUriSchemes": ("as", []), "SupportedMimeTypes": ("as", [])}

    def answer(self, iface, member, body):
        """(signature, body) of the reply to a call, or None when there's no such thing."""
        if iface == self.PROPS:
            props = {self.ROOT: self._root, self.PLAYER: self._player}.get(body[0] if body else "")
            if not props:
                return None
            if member == "GetAll":
                return "a{sv}", (props(),)
            if member == "Get":
                return ("v", (props()[body[1]],)) if body[1] in props() else None
            return ("", ()) if member == "Set" else None
        if iface == "org.freedesktop.DBus.Peer" and member == "Ping":
            return "", ()
        if iface == self.PLAYER:
            if member in self.CALLS:
                self.post(self.CALLS[member], None)
            elif member == "Seek":
                self.post("seek", max(0.0, (self._position() + body[0]) / 1e6))
            elif member == "SetPosition":
                # The song may have changed since the desktop drew its slider.
                if self.track and body[0] == self._track_id() and 0 <= body[1] <= self.dur * 1e6:
                    self.post("seek", body[1] / 1e6)
            elif member != "OpenUri":
                return None
            return "", ()
        return ("", ()) if iface == self.ROOT and member in ("Raise", "Quit") else None

    def _loop(self):
        from jeepney import HeaderFields, MessageType, new_error, new_method_return
        while True:
            try:
                msg = self.conn.receive()
            except Exception as e:  # the session ended
                crashlog.log.info("Media controls closed: %r", e)
                return
            if msg.header.message_type != MessageType.method_call:
                continue
            f = msg.header.fields
            try:
                with self.lock:
                    got = self.answer(f.get(HeaderFields.interface), f.get(HeaderFields.member), msg.body)
                    self.conn.send(new_method_return(msg, *got) if got else
                                   new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod"))
            except Exception:
                crashlog.log.exception("Media controls: couldn't answer the desktop")

    # ---- what Ember tells it ----
    def _changed(self, jumped):
        from jeepney import new_signal
        props = self._player()
        pos = props.pop("Position")   # by the MPRIS rules it's never in this signal
        self.conn.send(new_signal(self.addr, "PropertiesChanged", "sa{sv}as", (self.PLAYER, props, [])))
        if jumped:
            from jeepney import DBusAddress
            self.conn.send(new_signal(DBusAddress(self.PATH, interface=self.PLAYER), "Seeked", "x", (pos[1],)))

    def show(self, track, pos, dur, paused):
        with self.lock:
            same = self.track is not None and self.track["id"] == track["id"]
            jumped = same and abs(self._position() / 1e6 - pos) > 1.5
            self.track, self.pos, self.dur, self.paused = dict(track), pos, dur, paused
            self.at = time.monotonic()
            self._changed(jumped)

    def clear(self):
        with self.lock:
            self.track, self.pos, self.dur, self.paused = None, 0.0, 0.0, True
            self._changed(False)


class _Mac:
    """Now Playing, in Control Centre and on the lock screen."""

    def __init__(self, post, _hwnd=0):
        import MediaPlayer as mp
        self.mp = mp
        self.info = mp.MPNowPlayingInfoCenter.defaultCenter()
        c = mp.MPRemoteCommandCenter.sharedCommandCenter()

        def bind(command, name):
            def handler(event):
                post(name, float(event.positionTime()) if name == "seek" else None)
                return mp.MPRemoteCommandHandlerStatusSuccess
            command.setEnabled_(True)
            command.addTargetWithHandler_(handler)
        for command, name in ((c.togglePlayPauseCommand(), "toggle"), (c.playCommand(), "play"),
                              (c.pauseCommand(), "pause"), (c.nextTrackCommand(), "next"),
                              (c.previousTrackCommand(), "prev"),
                              (c.changePlaybackPositionCommand(), "seek")):
            bind(command, name)

    def show(self, track, pos, dur, paused):
        mp = self.mp
        self.info.setNowPlayingInfo_({
            mp.MPMediaItemPropertyTitle: track.get("title") or "",
            mp.MPMediaItemPropertyArtist: track.get("artist") or "",
            mp.MPMediaItemPropertyPlaybackDuration: dur,
            mp.MPNowPlayingInfoPropertyElapsedPlaybackTime: pos,
            mp.MPNowPlayingInfoPropertyPlaybackRate: 0.0 if paused else 1.0})
        self.info.setPlaybackState_(mp.MPNowPlayingPlaybackStatePaused if paused
                                    else mp.MPNowPlayingPlaybackStatePlaying)

    def clear(self):
        self.info.setNowPlayingInfo_(None)
        self.info.setPlaybackState_(self.mp.MPNowPlayingPlaybackStateStopped)
