"""Keyboard media keys (play/pause, next, previous) on Windows, even when
Ember is in the background. If another app already owns a key, Ember skips
it quietly. Other systems get the keys while Ember's window is focused."""
import os
import threading

VK = {0xB3: "toggle", 0xB0: "next", 0xB1: "prev", 0xB2: "stop"}


def start(post):
    """post(name) is called from a background thread with toggle/next/prev/stop."""
    if os.name != "nt":
        return
    threading.Thread(target=_loop, args=(post,), daemon=True).start()


def _loop(post):
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        got = {}
        for i, vk in enumerate(VK, start=1):
            if user32.RegisterHotKey(None, i, 0x4000, vk):  # MOD_NOREPEAT
                got[i] = VK[vk]
        if not got:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and msg.wParam in got:  # WM_HOTKEY
                post(got[msg.wParam])
    except Exception:
        pass
