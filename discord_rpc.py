"""Discord Rich Presence: "Listening to Ember" with the song, artist and time.

A tiny client for Discord's local IPC (a named pipe on Windows, a Unix socket
elsewhere), so no extra package is needed. Everything runs on one background
thread and fails silently: no Discord running, no client ID, Discord closing
mid-song, all just mean nothing is shown.
"""
import json
import os
import queue
import socket
import struct
import sys
import threading
import time
import uuid

# TODO(Senvor): create an application named "Ember" at
# https://discord.com/developers/applications and paste its Application ID here
# (optionally upload the Ember logo as an Rich Presence art asset named "ember").
# While this is empty, Rich Presence stays off.
DISCORD_CLIENT_ID = ""

OP_HANDSHAKE, OP_FRAME, OP_CLOSE = 0, 1, 2


class _Pipe:
    def __init__(self):
        self.f = None
        self.s = None

    def connect(self):
        if sys.platform == "win32":
            for i in range(10):
                try:
                    self.f = open(rf"\\?\pipe\discord-ipc-{i}", "r+b", buffering=0)
                    return True
                except OSError:
                    continue
            return False
        dirs = [os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP")]
        dirs = [d for d in dirs if d] + ["/tmp"]
        extra = []
        for d in list(dirs):  # Flatpak and Snap builds of Discord
            extra += [os.path.join(d, "app", "com.discordapp.Discord"), os.path.join(d, "snap.discord")]
        for d in dirs + extra:
            for i in range(10):
                path = os.path.join(d, f"discord-ipc-{i}")
                if not os.path.exists(path):
                    continue
                try:
                    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    s.settimeout(3)
                    s.connect(path)
                    self.s = s
                    return True
                except OSError:
                    continue
        return False

    def send(self, op, payload):
        data = json.dumps(payload).encode("utf-8")
        msg = struct.pack("<II", op, len(data)) + data
        if self.f:
            self.f.write(msg)
            self.f.flush()
        else:
            self.s.sendall(msg)

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.f.read(n - len(buf)) if self.f else self.s.recv(n - len(buf))
            if not chunk:
                raise OSError("Discord closed the connection")
            buf += chunk
        return buf

    def recv(self):
        op, size = struct.unpack("<II", self._read(8))
        return op, json.loads(self._read(size).decode("utf-8") or "{}")

    def close(self):
        for c in (self.f, self.s):
            try:
                if c:
                    c.close()
            except OSError:
                pass
        self.f = self.s = None


class Presence:
    """presence.show(track, position, duration, paused) / presence.clear() from any thread."""

    def __init__(self, client_id=DISCORD_CLIENT_ID):
        self.client_id = client_id
        self.q = queue.Queue()
        self.pipe = None
        self.enabled = bool(client_id)
        if self.enabled:
            threading.Thread(target=self._loop, daemon=True).start()

    def show(self, track, position=0.0, duration=0.0, paused=False):
        if self.enabled and track:
            self.q.put(("show", (dict(track), float(position or 0), float(duration or 0), paused)))

    def clear(self):
        if self.enabled:
            self.q.put(("clear", ()))

    def _ensure(self):
        if self.pipe:
            return True
        p = _Pipe()
        try:
            if not p.connect():
                return False
            p.send(OP_HANDSHAKE, {"v": 1, "client_id": str(self.client_id)})
            op, data = p.recv()
            if op == OP_CLOSE or data.get("evt") == "ERROR":
                p.close()
                return False
        except Exception:
            p.close()
            return False
        self.pipe = p
        return True

    def _send(self, activity):
        if not self._ensure():
            return
        try:
            self.pipe.send(OP_FRAME, {"cmd": "SET_ACTIVITY", "nonce": str(uuid.uuid4()),
                                      "args": {"pid": os.getpid(), "activity": activity}})
            self.pipe.recv()
        except Exception:
            self.pipe.close()
            self.pipe = None

    def _loop(self):
        last = None
        while True:
            kind, args = self.q.get()
            while not self.q.empty():  # only the newest state matters
                kind, args = self.q.get()
            if kind == "clear":
                if last is not None:
                    self._send(None)
                last = None
                continue
            track, pos, dur, paused = args
            title = (track.get("title") or "Unknown")[:120]
            artist = (track.get("artist") or "Unknown")[:120]
            act = {"type": 2,  # "Listening to"
                   "details": title if len(title) >= 2 else title + " ",
                   "state": f"by {artist}"[:128],
                   "assets": {"large_image": "ember", "large_text": "Ember"}}
            if track.get("thumb", "").startswith("https://"):
                act["assets"]["large_image"] = track["thumb"]
                act["assets"]["large_text"] = title
            if not paused and dur > 0:
                now = int(time.time())
                act["timestamps"] = {"start": now - int(pos), "end": now - int(pos) + int(dur)}
            elif paused:
                act["state"] = (f"by {artist}  \u00b7  paused")[:128]
            last = title
            self._send(act)
