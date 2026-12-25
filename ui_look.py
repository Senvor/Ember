"""Styles, themes, the glass backdrop, menus, dialogs and window placement.
Part of the App class in ui.py."""
import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from PIL import Image, ImageTk

import fonts
import glass
import skin
import storage
import theme
import widgets
import winplace
from dpi import px
from ui_base import LYRIC, MAC, THUMB, TRACK


class LookMixin:
    # ---------- look ----------
    def _style(self, p):
        """Every ttk style, from a palette (theme.palette). Called again on theme changes
        and, with the Glass theme, whenever the cover changes."""
        s = ttk.Style(self.root)
        if s.theme_use() != "clam":
            s.theme_use("clam")
        PANEL_, CARD_, BG_, SEL, EDGE = p["PANEL"], p["CARD"], p["BG"], p["SEL"], p["EDGE"]
        FG_, DIM_, ACC = p["FG"], p["DIM"], p["ACCENT"]
        s.configure(".", background=BG_, foreground=FG_, font=fonts.ui(10), borderwidth=0,
                    focuscolor=PANEL_, selectbackground=SEL, selectforeground=FG_,
                    insertcolor=FG_, troughcolor=PANEL_, fieldbackground=CARD_)
        s.configure("TFrame", background=BG_)
        s.configure("Panel.TFrame", background=PANEL_)
        s.configure("Glass.TFrame", background=PANEL_, borderwidth=1, relief="solid",
                    bordercolor=EDGE, lightcolor=PANEL_, darkcolor=PANEL_)
        s.configure("Card.TFrame", background=CARD_)
        s.configure("TLabel", background=BG_, foreground=FG_)
        s.configure("Panel.TLabel", background=PANEL_, foreground=FG_)
        s.configure("Card.TLabel", background=CARD_, foreground=FG_)
        s.configure("Dim.TLabel", background=PANEL_, foreground=DIM_)
        s.configure("CardDim.TLabel", background=CARD_, foreground=DIM_)
        s.configure("Eyebrow.TLabel", background=CARD_, foreground=p["GOLD"], font=fonts.mono(8))
        s.configure("Time.TLabel", background=PANEL_, foreground=DIM_, font=fonts.mono(9))
        s.configure("Title.TLabel", background=CARD_, foreground=FG_, font=fonts.display(18),
                    padding=px((0, 0, 0, 2)))
        # a little room under headings so p, g and y never get clipped
        s.configure("Head.TLabel", background=PANEL_, foreground=FG_,
                    font=fonts.display(15), padding=px((0, 2, 0, 4)))
        s.configure("Big.TLabel", background=PANEL_, foreground=FG_,
                    font=fonts.display(22), padding=px((0, 0, 0, 2)))
        s.configure("Section.TLabel", background=PANEL_, foreground=FG_, font=fonts.display(15))
        s.configure("Sub.TLabel", background=PANEL_, foreground=DIM_, font=fonts.ui(9))
        s.configure("Mini.TLabel", background=PANEL_, foreground=FG_, font=fonts.semi(10))
        s.configure("MiniDim.TLabel", background=PANEL_, foreground=DIM_, font=fonts.ui(9))
        s.configure("Logo.TLabel", background=PANEL_, foreground=FG_, font=fonts.display(16))
        # Buttons are smooth pills (skin.py). width=0: as wide as their text.
        hi, off = p["CARD_HI"], p["FAINT"]
        lift = theme.mix(hi, "#ffffff", 0.08)

        def pill(name, font, pad, fill, over, fg=FG_, fg_over=None, on=PANEL_, dead=CARD_):
            """fill / over: the pill, and the pill under the pointer (None: no pill)."""
            f = tkfont.Font(root=self.root, font=font)
            h = f.metrics("linespace") + 2 * px(pad[1])
            h += h % 2
            fill, over = fill or on, over or on
            box = lambda c, ring=None: skin.slab(h + px(12), h, h / 2, c, ring)  # noqa: E731
            looks = [("", box(fill)), ("disabled", box(dead)), ("pressed", box(theme.mix(over, "#000000", 0.18))),
                     ("focus", box(over, FG_)), ("active", box(over))]
            skin.element(s, name + ".pill", looks, (h // 2, h // 2 - 1))
            s.layout(name, [(name + ".pill", {"sticky": "nswe", "children": [
                ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": ""})]})]})])
            s.configure(name, background=on, foreground=fg, font=font, padding=px(pad), width=0, anchor="center")
            s.map(name, background=[("active", on), ("disabled", on)],
                  foreground=[("disabled", off), ("active", fg_over or fg)])

        for pre, on, card in (("", PANEL_, CARD_), ("Group.", p["CARD_LOW"], hi)):
            pill(pre + "TButton", fonts.semi(10), (16, 6), card, theme.mix(card, "#ffffff", 0.08), on=on)
            pill(pre + "Accent.TButton", fonts.semi(10), (18, 6), ACC, p["ACCENT_HI"], fg="#000000", on=on, dead=card)
            # Chips: a grey pill, inverted (white, black text) when on, like Android's.
            pill(pre + "Tab.TButton", fonts.semi(9), (14, 6), card, theme.mix(card, "#ffffff", 0.08), on=on)
            pill(pre + "TabOn.TButton", fonts.semi(9), (14, 6), "#ffffff", "#e6e6e6", fg="#000000", on=on)
        # The three places in the top bar: bigger pills.
        pill("Nav.TButton", fonts.semi(11), (16, 6), None, CARD_, fg=DIM_, fg_over=FG_)
        pill("NavOn.TButton", fonts.semi(11), (16, 6), hi, lift)
        pill("Link.TButton", fonts.semi(9), (10, 5), None, CARD_, fg=DIM_, fg_over=FG_)

        # Text fields: rounded, with an orange ring while you type.
        for pre, on, fill in (("", PANEL_, CARD_), ("Group.", p["CARD_LOW"], hi)):
            n, r = px(28), px(8)
            skin.element(s, pre + "TEntry.field", [("", skin.slab(n, n, r, fill)),
                                                   ("focus", skin.slab(n, n, r, fill, ACC))], r + 2)
            s.layout(pre + "TEntry", [(pre + "TEntry.field", {"sticky": "nswe", "children": [
                ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
            s.configure(pre + "TEntry", background=on, fieldbackground=fill, foreground=FG_, insertcolor=FG_,
                        padding=px((10, 7)), selectbackground=ACC, selectforeground="#000000", insertwidth=px(2))
        # The search box draws its own pill; the entry in it is bare.
        s.layout("Search.TEntry", [("Entry.padding", {"sticky": "nswe", "children": [
            ("Entry.textarea", {"sticky": "nswe"})]})])
        s.configure("Search.TEntry", background=CARD_, fieldbackground=CARD_, foreground=FG_, insertcolor=FG_,
                    padding=0, selectbackground=ACC, selectforeground="#000000", insertwidth=px(2))

        # Scrollbars: a slim rounded thumb, no arrows, no trough.
        w, gap = px(12), px(3)

        def thumb(c):
            im = Image.new("RGBA", (w, px(24)), theme._rgb(PANEL_) + (0,))
            im.paste(skin.slab(w - 2 * gap, px(24), (w - 2 * gap) / 2, c), (gap, 0))
            return im
        skin.element(s, "Ember.thumb", [("", thumb(THUMB)), ("pressed", thumb("#a0a0a0")),
                                        ("active", thumb("#8a8a8a"))], (0, px(8)))
        s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Ember.thumb", {"expand": "1", "sticky": "nswe"})]})])
        s.configure("Vertical.TScrollbar", background=PANEL_, troughcolor=PANEL_, relief="flat", borderwidth=0,
                    bordercolor=PANEL_, lightcolor=PANEL_, darkcolor=PANEL_)
        # Settings are grouped on cards a shade lighter than the window.
        low = p["CARD_LOW"]
        s.configure("Group.TFrame", background=low)
        s.configure("Group.TLabel", background=low, foreground=FG_, font=fonts.semi(10))
        s.configure("GroupDim.TLabel", background=low, foreground=DIM_, font=fonts.ui(9))
        # Tk's own widgets (menus, listboxes, dialogs built from tk.*) read the option database.
        r = self.root
        for k, v in (("*Menu.background", CARD_), ("*Menu.foreground", FG_),
                     ("*Menu.activeBackground", hi), ("*Menu.activeForeground", FG_),
                     ("*Menu.disabledForeground", DIM_), ("*Menu.selectColor", ACC),
                     ("*Menu.relief", "flat"), ("*Menu.borderWidth", 0),
                     ("*Listbox.background", CARD_), ("*Listbox.foreground", FG_),
                     ("*Toplevel.background", PANEL_)):
            r.option_add(k, v)

    # ---------- theme / glass ----------
    def tint(self, w, role="PANEL"):
        """Remember a tk (not ttk) widget so theme changes repaint it."""
        self._tint.append((w, role))
        return w

    def set_theme(self, name):
        if name == self.theme:
            return
        self.theme = name
        self.settings["theme"] = name
        self.settings["glass"] = name == "glass"
        storage.save_settings(self.settings)
        self._apply_glass()

    def _apply_glass(self, small=None):
        if small is not None:
            self._bd_small = small
            if not self.glass_on and self.pal.get("_theme") == "dark":
                return          # a new cover only matters to the Glass theme
        p = self.pal = theme.palette(self.theme, self._bd_small if self.glass_on else None)
        p["_theme"] = self.theme
        self._style(p)
        self._panel = p["PANEL"]
        widgets.COLORS.update(tip_bg=p["CARD_HI"], tip_fg=p["FG"], hover=p["HOVER"],
                              accent=p["ACCENT"], accent_hi=p["ACCENT_HI"], fg=p["FG"],
                              dim=p["DIM"], faint=p["FAINT"], card=p["CARD"], card_hi=p["CARD_HI"],
                              card_low=p["CARD_LOW"])
        if self.glass_on:
            self._bd_size = None
            self._render_backdrop()
        else:
            self._bd_photo = None
            self._bd_img = None
            self.backdrop.config(image="", bg=p["BG"])
        self._restyle_tables()
        self._round_panels()

    def _render_backdrop(self):
        self._bd_job = None
        if not self.glass_on:
            return
        size = (self.root.winfo_width(), self.root.winfo_height())
        if size == self._bd_size or size[0] < 50:
            return  # nothing changed, skip the work
        self._bd_size = size
        self._bd_img = glass.fill(self._bd_small, *size).convert("RGB")
        self._bd_photo = ImageTk.PhotoImage(self._bd_img)
        self.backdrop.config(image=self._bd_photo)
        self._round_panels()

    def _round_panels(self):
        """The four panels get smooth round corners that show what is behind the window."""
        p, bd = self.pal, getattr(self, "_bd_img", None)
        if bd is not None and bd.size != (self.root.winfo_width(), self.root.winfo_height()):
            return              # mid-resize: the backdrop is drawn again once it settles
        for c in getattr(self, "corners", ()):
            only = None
            if c.panel is self.page_host and self.page == "collection":
                only = ("sw", "se")             # the header's colour reaches the top ones
                c.paint(self._coll_edge(), p["BG"], p["EDGE"], bd, ("nw", "ne"))
            c.paint(p["PANEL"], p["BG"], p["EDGE"], bd, only)

    def _on_resize(self, e):
        # Only the window itself, and only once the drag settles.
        if e.widget is not self.root:
            return
        if self._fit_job:
            self.root.after_cancel(self._fit_job)
        self._fit_job = self.root.after(60, self._fit)
        if self.glass_on:
            if self._bd_job:
                self.root.after_cancel(self._bd_job)
            self._bd_job = self.root.after(200, self._render_backdrop)

    def _fit(self):
        """Small windows: squeeze the layout instead of cutting things off."""
        self._fit_job = None
        try:
            bw = self.bar.winfo_width()
            if bw < px(940):
                self.vol.grid_remove()
            else:
                self.vol.config(width=px(112 if bw >= px(1120) else 72))
                self.vol.grid()
            # the mini title gets what's left of its column, in one line
            # (cover, its gap, the equaliser and the heart are measured, so the heart is
            # never pushed under the controls column)
            self._mini_w = max(px(80), self.mini.winfo_width() - self.art_px - px(10) - self.eq.winfo_reqwidth()
                               - px(6) - self.heart.winfo_reqwidth() - px(6) - px(4))
            self._set_np_title()
            self._home_fit()
            self._grid_fit()
            # the side panel gives way on a narrow window
            if self.side_open and self.root.winfo_width() < px(900):
                self.close_side()
            self._round_panels()
        except (tk.TclError, AttributeError):
            pass

    def _restyle_tables(self):
        p = self.pal
        for tl in self._lists():
            tl.restyle(p)
        keep = []
        for w, role in self._tint:
            try:
                if not w.winfo_exists():
                    continue
                c = p[role]
                if hasattr(w, "recolor"):
                    w.recolor(c)
                else:
                    w.config(bg=c)
                keep.append((w, role))
            except tk.TclError:
                pass
        self._tint = keep
        if hasattr(self, "seek"):
            self.seek.recolor(p["PANEL"], TRACK)
            self.vol.recolor(p["PANEL"], TRACK)
            self.eq.config(bg=p["PANEL"])
        if hasattr(self, "lyr_text"):
            self.lyr_text.config(bg=p["PANEL"], fg=LYRIC, selectbackground=p["PANEL"],
                                 inactiveselectbackground=p["PANEL"])
            self.lyr_text.tag_configure("cur", foreground=p["ACCENT"])
            self.lyr_text.tag_configure("note", foreground=p["DIM"])
            self.lyr_text.tag_configure("src", foreground=p["DIM"])
        if hasattr(self, "search_box"):
            self.search_box.recolor(p["PANEL"])
            self.sugg.recolor(p)
        if hasattr(self, "daily"):
            self._daily_draw()
        if getattr(self, "coll_head", None) is not None:
            self._coll_header()
        if getattr(self, "npf", None) is not None:
            self._npf_colors()

    def _lists(self):
        return [x for x in (getattr(self, "res_list", None), getattr(self, "lib_list", None),
                            getattr(self, "coll_list", None), getattr(self, "q_list", None)) if x]

    # ---------- menus and dialogs ----------
    def _menu(self):
        p = self.pal
        return tk.Menu(self.root, tearoff=0, bg=p["CARD"], fg=p["FG"],
                       activebackground=p["CARD_HI"], activeforeground=p["FG"],
                       disabledforeground=p["DIM"], selectcolor=p["ACCENT"], bd=0,
                       relief="flat", font=fonts.ui(10))

    def _popup(self, menu, widget=None, event=None):
        try:
            if event is not None:
                menu.tk_popup(event.x_root, event.y_root)
            else:
                menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())
        finally:
            menu.grab_release()

    def _fill(self, m, acts):
        """acts: (label, fn), None for a separator, (label, [sub acts]) for a submenu."""
        for a in acts:
            if a is None:
                m.add_separator()
            elif isinstance(a[1], list):
                sub = self._menu()
                self._fill(sub, a[1])
                m.add_cascade(label=fonts.safe(a[0]), menu=sub)
            elif a[1] is None:
                m.add_command(label=fonts.safe(a[0]), state="disabled")
            else:
                m.add_command(label=fonts.safe(a[0]), command=a[1])
        return m

    def _dialog(self, title):
        p = self.pal
        win = tk.Toplevel(self.root, bg=p["PANEL"])
        win.title(title)
        win.transient(self.root)
        win.resizable(False, False)
        self._dark_title(win)
        body = ttk.Frame(win, style="Panel.TFrame", padding=px(18))
        body.pack(fill="both", expand=True)
        return win, body

    def _dark_title(self, win):
        """A title bar as dark as Ember, instead of the system's white one."""
        try:
            if os.name == "nt":
                import ctypes
                if win is not self.root:
                    win.withdraw()      # until _center() has put it in place: no white flash
                win.update_idletasks()
                hwnd, on = ctypes.c_void_p(int(win.wm_frame(), 16)), ctypes.c_int(1)
                dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
                if dwm(hwnd, 20, ctypes.byref(on), 4):          # Windows 10 before 2004 calls it 19
                    dwm(hwnd, 19, ctypes.byref(on), 4)
                bar = ctypes.c_int(0x121212 if win is self.root else 0x181818)
                dwm(hwnd, 35, ctypes.byref(bar), 4)             # Windows 11: exactly Ember's grey
            elif MAC:
                win.tk.call("::tk::unsupported::MacWindowStyle", "appearance", win, "darkaqua")
        except Exception:
            pass                        # an older system: its own title bar is fine

    def _center(self, win, third=False, size=None):
        """Put a window over Ember, whole on the screen. size: (w, h) if not what it asks for."""
        win.update_idletasks()
        w, h = size or (win.winfo_reqwidth(), win.winfo_reqheight())
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - h) // (3 if third else 2))
        if self.root.winfo_rooty() + h > self.root.winfo_screenheight() - px(60):      # a tall one: up it goes
            y = min(y, self.root.winfo_screenheight() - h - px(90))
        win.geometry((f"{w}x{h}" if size else "") + f"+{max(x, 0)}+{max(y, 0)}")
        if win.state() == "withdrawn":
            win.deiconify()
            win.update_idletasks()

    def _modal(self, win):
        try:
            win.grab_set()
        except tk.TclError:
            pass
        win.wait_window()

    def _ask(self, title, prompt, initial=""):
        """A themed text prompt (Tk's simpledialog is grey on Linux). None if cancelled."""
        win, body = self._dialog(title)
        out = [None]
        ttk.Label(body, text=prompt, style="Panel.TLabel", wraplength=px(360)).pack(anchor="w")
        var = tk.StringVar(value=initial)
        e = ttk.Entry(body, textvariable=var, width=40, font=fonts.ui(11))
        e.pack(fill="x", pady=px((8, 14)))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.pack(anchor="e")

        def ok(ev=None):
            out[0] = var.get()
            win.destroy()
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="left", padx=px((0, 8)))
        ttk.Button(row, text="OK", style="Accent.TButton", command=ok).pack(side="left")
        e.bind("<Return>", ok)
        win.bind("<Escape>", lambda ev: win.destroy())
        self._center(win, third=True)
        e.focus_set()
        e.select_range(0, "end")
        self._modal(win)
        return out[0]

    def _confirm(self, title, text, ok="Delete"):
        win, body = self._dialog(title)
        out = [False]
        ttk.Label(body, text=text, style="Panel.TLabel", wraplength=px(380),
                  justify="left").pack(anchor="w", pady=px((0, 14)))
        row = ttk.Frame(body, style="Panel.TFrame")
        row.pack(anchor="e")

        def yes():
            out[0] = True
            win.destroy()
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="left", padx=px((0, 8)))
        b = ttk.Button(row, text=ok, style="Accent.TButton", command=yes)
        b.pack(side="left")
        win.bind("<Escape>", lambda ev: win.destroy())
        win.bind("<Return>", lambda ev: yes())
        self._center(win, third=True)
        b.focus_set()
        self._modal(win)
        return out[0]

    # ---------- window placement ----------
    def _place_window(self, frame=None):
        """Open fully inside the work area of a monitor that exists (not under the
        taskbar, title bar never above the top), centred unless a saved spot is valid."""
        got = winplace.parse(self.settings.get("geometry")) or (px(980), px(600), None, None)
        w, h, x, y = got
        if w < 200 or h < 150:     # a minimised window's size was saved once: start fresh
            w, h, x, y = px(980), px(600), None, None
        works, primary = winplace.monitors(self.root)
        frame = frame or (px(8), px(31))
        w, h, x, y = winplace.place(w, h, x, y, works, primary, frame=frame,
                                    min_size=(px(760), px(480)))
        self.root.geometry(winplace.geometry(w, h, x, y))
        if frame == (px(8), px(31)):
            # Once it's on screen, measure the real border and title bar and fix up.
            self.root.after(200, self._check_placement)

    def _check_placement(self):
        try:
            self.root.update_idletasks()
            if self.root.state() != "normal":
                return
            border = max(0, self.root.winfo_rootx() - self.root.winfo_x())
            title = max(0, self.root.winfo_rooty() - self.root.winfo_y())
            w, h = self.root.winfo_width(), self.root.winfo_height()
            x, y = self.root.winfo_x(), self.root.winfo_y()
            works, primary = winplace.monitors(self.root)
            nw, nh, nx, ny = winplace.place(w, h, x, y, works, primary,
                                            frame=(border, max(title, 1)),
                                            min_size=(px(760), px(480)))
            if (nw, nh, nx, ny) != (w, h, x, y):
                self.root.geometry(winplace.geometry(nw, nh, nx, ny))
        except tk.TclError:
            pass
        finally:
            if self.settings.get("zoomed"):
                try:
                    if os.name == "nt":
                        self.root.state("zoomed")
                    else:
                        self.root.attributes("-zoomed", True)
                except tk.TclError:
                    pass

    def _is_zoomed(self):
        try:
            if self.root.state() == "zoomed":
                return True
            return os.name != "nt" and bool(self.root.attributes("-zoomed"))
        except tk.TclError:
            return False
