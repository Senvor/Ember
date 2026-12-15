"""Is the internet there? A small background check, plus the offline queue rules.

The check runs on its own thread every ~17 s (and right away after a network
error), and hands every change to the Tk thread through `on_change`, which the
app wires to its events queue, so Tk is only ever touched from its own thread.
A drop has to be seen twice, ~1.5 s apart, before it counts, so a blip never
throws you out of what you were doing.
"""
import socket
import threading
import time

INTERVAL = 17          # seconds between checks (15-20 s)
CONFIRM = 1.5          # a drop must still be there this much later
HOSTS = (("music.youtube.com", 443), ("1.1.1.1", 53), ("8.8.8.8", 53))


def probe(timeout=3.0):
    """True if any well-known host answers a TCP connect."""
    for host, port in HOSTS:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


class NetWatch:
    def __init__(self, on_change, check=probe, interval=INTERVAL, confirm=CONFIRM):
        self.on_change = on_change
        self.check = check
        self.interval = interval
        self.confirm = confirm
        self.online = True
        self.override = None      # tests: True/False forces the state
        self._wake = threading.Event()
        self._stop = False
        self._thread = None

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self):
        self._stop = True
        self._wake.set()

    def check_now(self):
        """After a network error: look again without waiting for the next tick."""
        self._wake.set()

    def _look(self):
        if self.override is not None:
            return self.override
        try:
            return bool(self.check())
        except Exception:
            return False

    def step(self):
        """One check; returns the (possibly new) state. Calls on_change on a change."""
        up = self._look()
        if not up and self.online and self.confirm > 0:
            time.sleep(self.confirm)
            up = self._look()
        if up != self.online:
            self.online = up
            self.on_change(up)
        return up

    def _run(self):
        while not self._stop:
            self.step()
            self._wake.wait(self.interval)
            self._wake.clear()


def next_saved(queue, start, is_saved, wrap=False):
    """First queue index at or after `start` whose song is saved (wrapping round
    to the top when `wrap`), or None. Used while offline, when only saved songs play."""
    n = len(queue)
    if n == 0:
        return None
    order = list(range(max(start, 0), n))
    if wrap:
        order += list(range(0, min(max(start, 0), n)))
    for i in order:
        if is_saved(queue[i]):
            return i
    return None
