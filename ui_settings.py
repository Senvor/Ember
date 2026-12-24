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
import storage
import theme
import updater
import ytupdate
from dpi import px
from ui_base import ACCENT, ISSUES, MAC, TRACK
from version import VERSION
from widgets import NeonSlider, ScrollFrame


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
        keys = (("Space", "play / pause"), ("Ctrl + \u2192 / \u2190", "next / previous"),
                ("Ctrl + \u2191 / \u2193", "volume"), ("Ctrl + S", "shuffle"),
                ("Ctrl + R", "repeat"), ("Ctrl + F", "search"), ("Ctrl + 1 / 2 / 3", "Home / Search / Library"),
                ("Ctrl + Q", "Up next"), ("Ctrl + L", "lyrics"), ("Ctrl + N", "full player"),
                ("Ctrl + T", "sleep timer"),
                ("F11" if not MAC else "F11 / Ctrl + Cmd + F", "fullscreen"), ("Esc", "close / leave fullscreen"),
                ("Backspace", "back"), ("Double-click", "play / open"),
                ("Right-click" if not MAC else "Right-click / Ctrl-click", "more options"),
                ("Media keys", "play / pause, next, previous"))
        grid = tk.Frame(body, bg=p["PANEL"])
        grid.pack(anchor="w")
        for i, (k, what) in enumerate(keys):
            tk.Label(grid, text=k, bg=p["PANEL"], fg=p["ACCENT"], font=fonts.mono(10)
                     ).grid(row=i, column=0, sticky="w", padx=px((0, 14)))
            tk.Label(grid, text=what, bg=p["PANEL"], fg=p["FG"], font=fonts.ui(10)
                     ).grid(row=i, column=1, sticky="w")
        win.bind("<Escape>", lambda e: win.destroy())
        self._center(win, third=True)

    def show_settings(self):
        if getattr(self, "_settings_win", None) and self._settings_win.winfo_exists():
            self._settings_win.lift()
            return
        p = self.pal
        win = self._settings_win = tk.Toplevel(self.root, bg=p["PANEL"])
        win.title("Ember settings")
        win.transient(self.root)
        win.resizable(False, True)
        sf = ScrollFrame(win, bg=p["PANEL"])
        sf.pack(fill="both", expand=True)
        body = ttk.Frame(sf.inner, style="Panel.TFrame", padding=px(18))
        body.pack(fill="both", expand=True)
        st = self.settings

        def head(text):
            ttk.Label(body, text=text, style="Head.TLabel").pack(anchor="w", pady=px((10, 2)))

        def note(text):
            ttk.Label(body, text=text, style="Dim.TLabel", wraplength=px(380),
                      justify="left").pack(anchor="w", pady=px((0, 4)))

        def check(text, key, then=None, default=False):
            var = tk.BooleanVar(value=bool(st.get(key, default)))

            def flip():
                st[key] = var.get()
                storage.save_settings(st)
                if then:
                    then()
            ttk.Checkbutton(body, text=text, variable=var, command=flip).pack(anchor="w", pady=px(2))
            return var

        head("Appearance")
        tvar = tk.StringVar(value=self.theme)
        for key, name in theme.THEMES:
            ttk.Radiobutton(body, text=name, value=key, variable=tvar,
                            command=lambda k=key: (self.set_theme(k), self._settings_recolor())
                            ).pack(anchor="w", pady=px(2))
        note("Glass tints the panels with the playing song's cover. Both keep every text readable.")

        head("Playback")

        def norm_changed():
            if not st["normalize"]:
                self.player.set_gain(0.0)
            elif self.current:
                self.player.set_gain(self._gain_now(self.current["id"]))
        check("Even out volume between songs (uses YouTube's loudness)", "normalize", norm_changed, default=True)
        check("Gapless playback", "gapless", self._drop_gapless, default=True)
        row = ttk.Frame(body, style="Panel.TFrame")
        row.pack(anchor="w", fill="x", pady=px((4, 0)))
        xf_lbl = ttk.Label(row, style="Panel.TLabel", width=18)
        xf_lbl.pack(side="left")
        xf = tk.DoubleVar(value=float(st.get("crossfade", 0) or 0))

        def set_xf(v):
            n = int(round(float(v) / 100 * 8))
            st["crossfade"] = n
            xf_lbl.config(text=f"Crossfade: {n} s" if n else "Crossfade: off")
            storage.save_settings(st)
        xf.set(float(st.get("crossfade", 0) or 0) / 8 * 100)
        set_xf(xf.get())
        self._xf_slider = NeonSlider(row, xf, ACCENT, TRACK, p["PANEL"], length=200, command=set_xf)
        self._xf_slider.pack(side="left")

        head("Smart offline")
        check("Keep today's Daily Mix and On repeat downloaded", "auto_offline",
              lambda: st["auto_offline"] and self.root.after(500, self._auto_offline_now))
        cap_row = ttk.Frame(body, style="Panel.TFrame")
        cap_row.pack(anchor="w", pady=px((2, 0)))
        ttk.Label(cap_row, text="Use up to", style="Panel.TLabel").pack(side="left")
        cap = tk.StringVar(value=str(st.get("offline_cap_mb", 500)))
        sp = tk.Spinbox(cap_row, from_=100, to=10000, increment=100, width=6, textvariable=cap,
                        bg=p["CARD"], fg=p["FG"], buttonbackground=p["CARD"], insertbackground=p["FG"],
                        highlightthickness=0, relief="flat", font=fonts.ui(10))
        sp.pack(side="left", padx=px(6))
        self._cap_spin = sp
        ttk.Label(cap_row, text="MB. Songs you download yourself never count.",
                  style="Dim.TLabel").pack(side="left")

        def set_cap(*_):
            try:
                st["offline_cap_mb"] = max(50, int(cap.get()))
                storage.save_settings(st)
            except ValueError:
                pass
        cap.trace_add("write", set_cap)

        head("Connections")
        check("Show what I'm listening to on Discord", "discord", self._presence, default=True)
        if not discord_rpc.DISCORD_CLIENT_ID:
            note("Rich Presence needs Ember's Discord app ID, which this build doesn't have yet.")

        conf, info = lastfm.load(), lastfm.status()
        lf_status = ttk.Label(body, style="Dim.TLabel", wraplength=px(380), justify="left")

        def show_status():
            i = lastfm.status()
            lf_status.config(text=(f"Scrobbling as {i['user']}" if i["linked"] and i["on"]
                                   else f"Linked to {i['user']}, paused" if i["linked"]
                                   else "Not linked. Use your own API key from "
                                        "last.fm/api/account/create")
                             + (f"  \u00b7  {i['pending']} waiting to send" if i["pending"] else ""))
        on = tk.BooleanVar(value=info["on"])

        def flip_on():
            lastfm.set_on(on.get())
            self._lfm_on = lastfm.enabled()
            show_status()
        ttk.Checkbutton(body, text="Scrobble to Last.fm", variable=on,
                        command=flip_on).pack(anchor="w", pady=px(2))
        grid = ttk.Frame(body, style="Panel.TFrame")
        grid.pack(anchor="w", pady=px((4, 2)))
        fields = {}
        for r, (key, label, hide, val) in enumerate((
                ("key", "API key", False, conf.get("key", "")),
                ("secret", "Shared secret", True, conf.get("secret", "")),
                ("user", "Username", False, conf.get("user", "")),
                ("password", "Password", True, ""))):
            ttk.Label(grid, text=label, style="Panel.TLabel").grid(row=r, column=0, sticky="w",
                                                                   padx=px((0, 8)), pady=px(2))
            e = ttk.Entry(grid, width=34, show="\u2022" if hide else "")
            e.insert(0, val)
            e.grid(row=r, column=1, sticky="w", pady=px(2))
            fields[key] = e
        btns = ttk.Frame(body, style="Panel.TFrame")
        btns.pack(anchor="w", pady=px((4, 2)))

        def link():
            vals = {k: e.get() for k, e in fields.items()}
            if not all(vals.values()):
                return lf_status.config(text="Fill in all four fields to link Last.fm")
            lf_status.config(text="Linking\u2026")

            def ok(user):
                fields["password"].delete(0, "end")
                on.set(True)
                self._lfm_on = lastfm.enabled()
                show_status()
                self.status(f"Last.fm linked: {user}")
            self.run_bg(lastfm.login, (vals["key"], vals["secret"], vals["user"], vals["password"]),
                        done=ok, fail=lambda e: lf_status.config(text=f"Last.fm: {str(e)[:120]}"))

        def unlink():
            lastfm.logout()
            on.set(False)
            self._lfm_on = False
            show_status()
        ttk.Button(btns, text="Link account", style="Accent.TButton", command=link).pack(side="left")
        ttk.Button(btns, text="Unlink", command=unlink).pack(side="left", padx=px(6))
        lf_status.pack(anchor="w", pady=px((2, 0)))
        show_status()
        note("Only a session key is kept. Your password is sent to Last.fm once and never saved.")

        head("About")
        ttk.Label(body, text=f"Ember {VERSION}  \u00b7  free and open source (GPL-3.0)",
                  style="Panel.TLabel").pack(anchor="w")
        note("Not affiliated with YouTube or Google. Your settings, playlists and history stay "
             "on this computer.")
        about = ttk.Frame(body, style="Panel.TFrame")
        about.pack(anchor="w", pady=px((4, 2)))
        ttk.Button(about, text="Shortcuts", command=self.show_help).pack(side="left")
        ttk.Button(about, text="Report a problem",
                   command=lambda: webbrowser.open(ISSUES)).pack(side="left", padx=px(6))
        ttk.Button(about, text="Open log", command=lambda: self._open_path(
            crashlog.LOG if os.path.exists(crashlog.LOG) else storage.DATA)).pack(side="left")
        ttk.Button(about, text="Data folder", command=lambda: self._open_path(storage.DATA)
                   ).pack(side="left", padx=px((6, 0)))
        ttk.Button(body, text="Done", style="Accent.TButton", command=win.destroy
                   ).pack(anchor="e", pady=px((14, 0)))
        win.bind("<Escape>", lambda e: win.destroy())
        self._settings_sf = sf
        win.update_idletasks()
        w = body.winfo_reqwidth() + px(16)
        h = min(body.winfo_reqheight() + px(4), self.root.winfo_screenheight() - px(140))
        win.geometry(f"{w}x{h}")
        self._center(win, third=True)

    def _settings_recolor(self):
        """The settings window follows a theme switch made inside it."""
        win = getattr(self, "_settings_win", None)
        if not win or not win.winfo_exists():
            return
        p = self.pal
        win.config(bg=p["PANEL"])
        self._settings_sf.recolor(p["PANEL"])
        self._xf_slider.recolor(p["PANEL"], TRACK)
        self._cap_spin.config(bg=p["CARD"], fg=p["FG"], buttonbackground=p["CARD"], insertbackground=p["FG"])
