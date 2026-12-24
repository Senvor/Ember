"""Ember's media controls on Linux, asked over a real D-Bus the way a desktop does it.

    dbus-run-session -- python tests/mpris_test.py

No window, no mpv. Exit code 1 on any failure.
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["EMBER_DATA"] = tempfile.mkdtemp(prefix="ember-mpris-")

from jeepney import DBusAddress, MessageType, Properties, new_method_call  # noqa: E402
from jeepney.io.blocking import open_dbus_connection  # noqa: E402

import mediacontrols  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""), flush=True)
    if not cond:
        FAILS.append(name)


heard = []
c = mediacontrols.start(lambda name, value: heard.append((name, value)))
check("controls start", c is not None)
if c:
    desk = open_dbus_connection(bus="SESSION")
    player = DBusAddress("/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.ember", "org.mpris.MediaPlayer2.Player")

    def ask(msg):
        return desk.send_and_get_reply(msg, timeout=5)

    def props():
        return {k: v[1] for k, v in ask(Properties(player).get_all()).body[0].items()}
    check("nothing playing: Stopped", props()["PlaybackStatus"] == "Stopped")
    song = {"id": "a-b_c123456", "title": "\u0924\u0941\u092e", "artist": "A", "thumb": ""}
    c.show(song, 10.0, 200.0, False)
    time.sleep(0.3)
    p = props()
    meta = {k: v[1] for k, v in p["Metadata"].items()}
    check("song, artist, length and cover", meta["xesam:title"] == song["title"] and meta["xesam:artist"] == ["A"]
          and meta["mpris:length"] == 200_000_000 and meta["mpris:artUrl"].startswith("https://"), str(meta))
    check("playing, and the position moves by itself", p["PlaybackStatus"] == "Playing"
          and 10_200_000 <= p["Position"] < 15_000_000, str(p["Position"]))
    for m in ("PlayPause", "Next", "Previous", "Pause"):
        ask(new_method_call(player, m))
    ask(new_method_call(player, "SetPosition", "ox", (meta["mpris:trackid"], 60_000_000)))
    ask(new_method_call(player, "SetPosition", "ox", ("/an/older/song", 90_000_000)))
    check("the desktop's buttons reach Ember, a seek for an older song doesn't",
          heard == [("toggle", None), ("next", None), ("prev", None), ("pause", None), ("seek", 60.0)], str(heard))
    r = ask(new_method_call(player, "NoSuchThing"))
    check("unknown calls get an error, not silence", r.header.message_type == MessageType.error)
    c.show(song, 60.0, 200.0, True)
    check("paused: the position stands still", props()["Position"] == props()["Position"] == 60_000_000)
    c.clear()
    check("cleared", props()["PlaybackStatus"] == "Stopped")
sys.exit(1 if FAILS else 0)
