<p align="center"><img src="assets/logo-256.png" width="128" alt="Ember logo"></p>

<h1 align="center">Ember</h1>

A lightweight YouTube Music player for old PCs (made for a Celeron dual core with 4 GB DDR2).
Python + Tkinter + mpv. No Electron, no browser. Uses around 60-120 MB of RAM while playing.

## Setup on Windows 10

1. **Python**: install Python 3.12 from python.org.
   - 32-bit Windows: get the "Windows installer (32-bit)".
   - 64-bit Windows: get the "Windows installer (64-bit)".
   - Tick **"Add python.exe to PATH"** during install.
2. **Packages**: open Command Prompt in this folder and run
   `python -m pip install -r requirements.txt`
3. **mpv**: download libmpv from https://sourceforge.net/projects/mpv-player-windows/files/libmpv/
   - 64-bit: `mpv-dev-x86_64-...7z`. 32-bit: `mpv-dev-i686-...7z`.
     (Use the plain x86_64 build, not "v3", since an old Celeron doesn't support it.)
   - Extract it and copy **libmpv-2.dll** into this folder, next to main.py.
4. **Run**: double-click `run.bat`, or use `python main.py`.

On Linux, install mpv with `sudo apt install libmpv2 python3-tk`, then run step 2 and `python3 main.py`.

## Shortcuts
- Space: play/pause
- Ctrl + Right / Left: next / previous
- Ctrl + F: search
- Enter or double-click: play

## If songs stop playing
YouTube changes things often. Run `update.bat` (it updates yt-dlp), then reopen the app.

## Make a single .exe
```
python -m pip install pyinstaller
pyinstaller --noconsole --onefile --name Ember --icon assets/logo.ico --add-binary "libmpv-2.dll;." --add-data "assets;assets" main.py
```
Copy `libmpv-2.dll` next to `dist\Ember.exe` too. Settings and playlists save next to the exe.
