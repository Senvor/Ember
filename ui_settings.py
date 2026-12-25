"""The settings window, help, and updates of Ember and yt-dlp.
Part of the App class in ui.py."""
import os
import subprocess
import sys
import tkinter as tk
import webbrowser
from tkinter import ttk

import crashlog
import discord_rpc
import fonts
import lastfm
import skin
import storage
import theme
import updater
import ytupdate
from dpi import px
from ui_base import ACCENT, ISSUES, MAC, TRACK
from version import VERSION
from widgets import Corners, IconButton, NeonSlider, ScrollFrame, Switch


class SettingsMixin:
    def _got_update(self, found):
        """Like VS Code: the installed app fetches the update in the background,
        then one click on "Restart to update" installs it."""
        if not found:
            return
        tag, url, sums = found
        if not url or not updater.can_self_update():
            self.update_btn.config(text=f"Get {tag}")
            self.update_btn.pack(side="right", padx=px((0, 10)))
            return

        def ready(new):
            self.update_file = new
            self.update_btn.config(state="normal", text="Restart to update")
            self.update_btn.pack(side="right", padx=px((0, 10)))
            self.status(f"Ember {tag} is ready. Click Restart to update.")
        def failed(e):
            # Cut off or checksum mismatch: nothing is installed, the button
            # just opens the Releases page.
            self.update_btn.config(text=f"Get {tag}")
            self.update_btn.pack(side="right", padx=px((0, 10)))
        self.run_bg(updater.download, (url, sums, None), done=ready, fail=failed)

    def _check_ytdlp(self, tell=False):
        """Get a newer yt-dlp when there is one (installed app only, see ytupdate.py).
        tell: a song just failed, so say how it went either way."""
        if self._ytdlp_ready:
            return self._ytdlp_note()
        if self._ytdlp_busy:
            return
        self._ytdlp_busy = True

        def done(v):
            self._ytdlp_busy = False
            self._ytdlp_ready = v
            if v:
                self._ytdlp_note()
            elif tell:
                self.status("YouTube blocked the stream and there's no fix yet. Try again later")

        def fail(e):
            self._ytdlp_busy = False
            crashlog.log.warning("yt-dlp update: %s", e)
            if tell:
                self.status("YouTube blocked the stream. Couldn't check for a fix")
        self.run_bg(ytupdate.update, done=done, fail=fail)

    def _ytdlp_note(self):
        self.status("YouTube support was updated. Restart Ember to use it")

    def do_update(self):
        new = getattr(self, "update_file", None)
        if not new:
            webbrowser.open(updater.PAGE)
            return
        self.update_btn.config(state="disabled", text="Restarting\u2026")
        try:
            updater.install(new)
        except Exception:
            crashlog.log.exception("Couldn't start the update")
            self.update_file = None
            self.update_btn.config(state="normal", text="Get the update")
            self.status("Couldn't start the update. Get it from the Releases page")
            return
        self.quit()

    def _open_path(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            self.status(f"Couldn't open it: {str(e)[:60]}")

    def show_help(self):
        """Keyboard shortcuts (F1, or Settings > About). Everything else about Ember
        lives once, in Settings > About."""
        if getattr(self, "_help", None) and self._help.winfo_exists():
            self._help.lift()
            return
        win, body = self._dialog("Keyboard shortcuts")
        self._help = win
        p = self.pal
        groups = (("Playing", (("Space", "Play / pause"), ("Ctrl + \u2192", "Next song"),
                               ("Ctrl + \u2190", "Previous song"), ("Ctrl + \u2191 / \u2193", "Volume"),
                               ("Ctrl + S", "Shuffle"), ("Ctrl + R", "Repeat"), ("Ctrl + T", "Sleep timer"),
                               ("Media keys", "Play / pause, next, previous"))),
                  ("Getting around", (("Ctrl + F", "Search"), ("Ctrl + 1 / 2 / 3", "Home / Search / Library"),
                                      ("Ctrl + Q", "Up next"), ("Ctrl + L", "Lyrics"), ("Ctrl + N", "Full player"),
                                      ("F11" if not MAC else "F11 / Ctrl + Cmd + F", "Fullscreen"),
                                      ("Backspace", "Back"), ("Esc", "Close / leave fullscreen"))),
                  ("With the mouse", (("Double-click", "Play / open"),
                                      ("Right-click" if not MAC else "Right-click / Ctrl-click", "More options"))))
        self._caps = []

        def caps(parent, keys):
            """ "Ctrl + S" as two little keys."""
            row = tk.Frame(parent, bg=p["PANEL"])
            for part in keys.split(" "):
                if part in ("+", "/"):
                    tk.Label(row, text=part, bg=p["PANEL"], fg=p["DIM"], font=fonts.ui(9), bd=0
                             ).pack(side="left", padx=px(3))
                    continue
                lab = tk.Label(row, text=part, bg=p["PANEL"], fg=p["FG"], font=fonts.mono(9), bd=0,
                               padx=px(8), pady=px(4), compound="center")
                w, h = max(lab.winfo_reqwidth(), px(26)), lab.winfo_reqheight()
                ph = skin.box_photo(lab, w, h, px(6), p["CARD"], line=p["LINE_SOFT"], line_w=1)
                self._caps.append(ph)
                lab.config(image=ph, padx=0, pady=0)
                lab.pack(side="left")
            return row
        for col, part in enumerate((groups[:1], groups[1:])):
            side = tk.Frame(body, bg=p["PANEL"])
            side.grid(row=0, column=col, sticky="n", padx=(0 if col == 0 else px(36), 0))
            for title, keys in part:
                tk.Label(side, text=title, bg=p["PANEL"], fg=p["DIM"], font=fonts.semi(10)).pack(
                    anchor="w", pady=px((6, 4)))
                grid = tk.Frame(side, bg=p["PANEL"])
                grid.pack(anchor="w", pady=px((0, 8)))
                grid.columnconfigure(0, minsize=px(150 if col == 0 else 166))
                for i, (k, what) in enumerate(keys):
                    caps(grid, k.replace("Media keys", "Media\u00a0keys")).grid(row=i, column=0, sticky="w", pady=px(3))
                    tk.Label(grid, text=what, bg=p["PANEL"], fg=p["FG"], font=fonts.ui(10)
                             ).grid(row=i, column=1, sticky="w", padx=px((12, 0)))
        win.bind("<Escape>", lambda e: win.destroy())
        self._center(win, third=True)

    # ---------- the settings window ----------
    def show_settings(self):
        if getattr(self, "_settings_win", None) and self._settings_win.winfo_exists():
            self._settings_win.lift()
            return
        win = self._settings_win = tk.Toplevel(self.root, bg=self.pal["PANEL"])
        win.title("Ember settings")
        win.transient(self.root)
        win.resizable(False, True)
        self._dark_title(win)
        sf = self._settings_sf = ScrollFrame(win, bg=self.pal["PANEL"])
        sf.pack(fill="both", expand=True)
        win.bind("<Escape>", lambda e: win.destroy())
        body = self._settings_fill()
        win.update_idletasks()
        w = body.winfo_reqwidth() + px(12)
        h = min(body.winfo_reqheight() + px(4), self.root.winfo_screenheight() - px(140), px(720))
        self._center(win, third=True, size=(w, h))

    def _settings_recolor(self):
        """The settings window follows a theme switch made inside it."""
        win = getattr(self, "_settings_win", None)
        if not win or not win.winfo_exists():
            return
        at = self._settings_sf.canvas.yview()[0]
        win.config(bg=self.pal["PANEL"])
        self._settings_sf.recolor(self.pal["PANEL"])
        self._settings_fill()
        win.update_idletasks()
        self._settings_sf.canvas.yview_moveto(at)

    def _settings_fill(self):
        """Everything in the settings window, on one card per subject."""
        p, st, inner = self.pal, self.settings, self._settings_sf.inner
        for w in inner.winfo_children():
            w.destroy()
        low = p["CARD_LOW"]
        body = ttk.Frame(inner, style="Panel.TFrame", padding=px((20, 14, 8, 20)))
        body.pack(fill="both", expand=True)
        WRAP = px(330)

        def card(title):
            ttk.Label(body, text=title, style="Section.TLabel").pack(anchor="w", pady=px((12, 8)))
            f = ttk.Frame(body, style="Group.TFrame", padding=px((16, 6)))
            f.pack(fill="x")
            f.corners = Corners(f, px(12))
            f.corners.paint(low, p["PANEL"])
            return f

        def row(parent, title, sub="", control=None):
            """A line of a card: what it is on the left, its control on the right."""
            r = ttk.Frame(parent, style="Group.TFrame")
            r.pack(fill="x", pady=px(8))
            r.columnconfigure(0, weight=1)
            t = ttk.Label(r, text=title, style="Group.TLabel", wraplength=WRAP, justify="left")
            t.grid(row=0, column=0, sticky="sw" if sub else "w")
            s = None
            if sub:
                s = ttk.Label(r, text=sub, style="GroupDim.TLabel", wraplength=WRAP, justify="left")
                s.grid(row=1, column=0, sticky="nw", pady=px((1, 0)))
                r.rowconfigure(0, weight=1)
                r.rowconfigure(1, weight=1)
            if control:
                control(r).grid(row=0, column=1, rowspan=2, sticky="e", padx=px((20, 0)))
            return r, t, s

        def switch(parent, title, sub, get, put):
            """An on/off line; a click anywhere on it flips the switch."""
            var = tk.BooleanVar(value=bool(get()))
            made = []

            def control(r):
                made.append(Switch(r, var, lambda: put(var.get()), bg=low))
                return made[0]
            r, t, s = row(parent, title, sub, control)
            for w in (r, t, s):
                if w is not None:
                    w.config(cursor="hand2")
                    w.bind("<ButtonRelease-1>", lambda e: made[0].flip())
            return var, s

        def saved(key, then=None, default=False):
            def put(v):
                st[key] = v
                storage.save_settings(st)
                if then:
                    then()
            return (lambda: st.get(key, default)), put

        def buttons(parent, *what):
            r = ttk.Frame(parent, style="Group.TFrame")
            r.pack(anchor="w", pady=px((8, 8)))
            for i, (text, fn, style) in enumerate(what):
                ttk.Button(r, text=text, style=style, command=fn).pack(side="left", padx=(0 if i == 0 else px(8), 0))

        # ---- appearance ----
        c = card("Appearance")

        def themes(r):
            f = ttk.Frame(r, style="Group.TFrame")
            for i, (key, name) in enumerate(theme.THEMES):
                def pick(k=key):
                    if k != self.theme:
                        self.set_theme(k)
                        self.root.after_idle(self._settings_recolor)
                ttk.Button(f, text=name.split(" (")[0], command=pick,
                           style="Group.TabOn.TButton" if key == self.theme else "Group.Tab.TButton"
                           ).pack(side="left", padx=(0 if i == 0 else px(6), 0))
            return f
        row(c, "Theme", "Glass tints the window with the playing song's cover", themes)

        # ---- playback ----
        c = card("Playback")

        def norm_changed():
            if not st["normalize"]:
                self.player.set_gain(0.0)
            elif self.current:
                self.player.set_gain(self._gain_now(self.current["id"]))
        switch(c, "Even out volume", "Quiet and loud songs play about as loud as each other",
               *saved("normalize", norm_changed, True))
        switch(c, "Gapless playback", "The next song starts with no silence in between",
               *saved("gapless", self._drop_gapless, True))
        xf = tk.DoubleVar(value=float(st.get("crossfade", 0) or 0) / 8 * 100)

        def xf_text():
            n = int(st.get("crossfade", 0) or 0)
            return f"Songs overlap for {n} second{'s' if n != 1 else ''}" if n else "Off"

        def set_xf(v):
            st["crossfade"] = int(round(float(v) / 100 * 8))
            xf_sub.config(text=xf_text())
            storage.save_settings(st)
        _, _, xf_sub = row(c, "Crossfade", xf_text(), lambda r: NeonSlider(
            r, xf, ACCENT, TRACK, low, length=150, command=set_xf, height=24))

        # ---- offline ----
        c = card("Smart offline")
        switch(c, "Keep your mixes downloaded", "Today's Daily Mix and On repeat play without internet",
               *saved("auto_offline", lambda: st["auto_offline"] and self.root.after(500, self._auto_offline_now)))

        def stepper(r):
            f = ttk.Frame(r, style="Group.TFrame")
            lab = ttk.Label(f, style="Group.TLabel", anchor="center", width=8)

            def show():
                mb = int(st.get("offline_cap_mb", 500) or 500)
                lab.config(text=f"{mb / 1000:g} GB" if mb >= 1000 else f"{mb} MB")

            def step(d):
                mb = int(st.get("offline_cap_mb", 500) or 500)
                by = 100 if mb < 1000 or (mb == 1000 and d < 0) else 500
                mb = (mb // by + 1) * by if d > 0 else -(-mb // by) * by - by      # the next round number
                st["offline_cap_mb"] = max(100, min(10000, mb))
                storage.save_settings(st)
                show()
            for icon, d, tip in (("minus", -1, "Less"), ("plus", 1, "More")):
                b = IconButton(f, icon, lambda d=d: step(d), tip=tip, glyph=14, bg=low)
                b.grid(row=0, column=0 if d < 0 else 2)
            lab.grid(row=0, column=1)
            show()
            return f
        row(c, "Space it may use", "Songs you download yourself never count", stepper)

        # ---- connections ----
        c = card("Connections")
        switch(c, "Show what I'm listening to on Discord",
               "" if discord_rpc.DISCORD_CLIENT_ID else
               "Needs Ember's Discord app ID, which this build doesn't have yet",
               *saved("discord", self._presence, True))

        conf, info = lastfm.load(), lastfm.status()

        def lf_text():
            i = lastfm.status()
            return ((f"Scrobbling as {i['user']}" if i["linked"] and i["on"]
                     else f"Linked to {i['user']}, paused" if i["linked"]
                     else "Not linked. Use your own API key from last.fm/api/account/create")
                    + (f"  \u00b7  {i['pending']} waiting to send" if i["pending"] else ""))

        def flip_on(v):
            lastfm.set_on(v)
            self._lfm_on = lastfm.enabled()
            show_status(lf_text())

        def show_status(text):
            try:
                lf_status.config(text=text)
            except tk.TclError:
                pass                    # the window was closed meanwhile
        on, lf_status = switch(c, "Scrobble to Last.fm", lf_text(), lambda: info["on"], flip_on)
        grid = ttk.Frame(c, style="Group.TFrame")
        grid.pack(fill="x", pady=px((4, 2)))
        grid.columnconfigure(1, weight=1)
        fields = {}
        for r, (key, label, hide, val) in enumerate((
                ("key", "API key", False, conf.get("key", "")),
                ("secret", "Shared secret", True, conf.get("secret", "")),
                ("user", "Username", False, conf.get("user", "")),
                ("password", "Password", True, ""))):
            ttk.Label(grid, text=label, style="GroupDim.TLabel").grid(row=r, column=0, sticky="w",
                                                                      padx=px((0, 16)), pady=px(3))
            e = ttk.Entry(grid, style="Group.TEntry", font=fonts.ui(10), show="\u2022" if hide else "")
            e.insert(0, val)
            e.grid(row=r, column=1, sticky="ew", pady=px(3))
            fields[key] = e

        def link():
            vals = {k: e.get() for k, e in fields.items()}
            if not all(vals.values()):
                return show_status("Fill in all four fields to link Last.fm")
            show_status("Linking\u2026")

            def ok(user):
                self._lfm_on = lastfm.enabled()
                try:
                    fields["password"].delete(0, "end")
                    on.set(True)
                except tk.TclError:
                    pass
                show_status(lf_text())
                self.status(f"Last.fm linked: {user}")
            self.run_bg(lastfm.login, (vals["key"], vals["secret"], vals["user"], vals["password"]),
                        done=ok, fail=lambda e: show_status(f"Last.fm: {str(e)[:120]}"))

        def unlink():
            lastfm.logout()
            on.set(False)
            self._lfm_on = False
            show_status(lf_text())
        buttons(c, ("Link account", link, "Group.Accent.TButton"), ("Unlink", unlink, "Group.TButton"))
        ttk.Label(c, text="Only a session key is kept. Your password is sent to Last.fm once and never saved.",
                  style="GroupDim.TLabel", wraplength=px(420), justify="left").pack(anchor="w", pady=px((0, 8)))

        # ---- about ----
        c = card("About")
        row(c, f"Ember {VERSION}", "Free and open source (GPL-3.0). Not affiliated with YouTube or Google. Your "
            "settings, playlists and history stay on this computer.")
        buttons(c, ("Shortcuts", self.show_help, "Group.TButton"),
                ("Report a problem", lambda: webbrowser.open(ISSUES), "Group.TButton"),
                ("Open log", lambda: self._open_path(crashlog.LOG if os.path.exists(crashlog.LOG) else storage.DATA),
                 "Group.TButton"),
                ("Data folder", lambda: self._open_path(storage.DATA), "Group.TButton"))
        return body
