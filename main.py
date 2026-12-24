"""Ember - a lightweight YouTube Music player for low-end PCs."""
import updater


def _wait_for_update():
    """Opened while an update installs: say so instead of crashing, then
    leave. The updater starts Ember again once it's done."""
    import tkinter as tk
    root = tk.Tk()
    root.title("Ember")
    root.configure(bg="#161616")
    root.resizable(False, False)
    tk.Label(root, text="Ember is updating", bg="#161616", fg="#ff6a1a",
             font=("Segoe UI", 13, "bold")).pack(padx=28, pady=(20, 4))
    tk.Label(root, text="It will open by itself in a few seconds.", bg="#161616",
             fg="#cfcfcf", font=("Segoe UI", 10)).pack(padx=28, pady=(0, 20))
    root.eval("tk::PlaceWindow . center")

    def poll():
        if updater.updating():
            root.after(500, poll)
        else:
            root.destroy()
    root.after(500, poll)
    root.after(6000, root.destroy)  # don't hold files the installer needs
    root.mainloop()


if __name__ == "__main__":
    import crashlog
    crashlog.setup()
    if updater.updating():
        _wait_for_update()
    else:
        import ytupdate
        ytupdate.activate()  # before ui: it imports yt_dlp
        from ui import App
        App().run()
