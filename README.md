<div align="center">

<img src="assets/logo-256.png" alt="Ember logo" width="128" />

# Ember

**A lightweight YouTube Music player for old PCs.**

A desktop music player that streams from YouTube Music without needing a browser, so it runs smoothly even on a Celeron dual core with 4 GB of DDR2.

</div>

---

> **Status: in progress.** The core player works: search, play, queue, playlists and auto play. Still testing it on real old hardware.

## What is it?

Ember is a small music player made in Python. The YouTube Music website is way too heavy for a low-end PC, so Ember skips the browser completely. It searches YouTube Music, grabs just the audio stream, and plays it with mpv. It uses about 60-120 MB of RAM while playing.

## Features

- **Search YouTube Music** - songs with title, artist and length
- **Audio only streaming** - no video is ever downloaded, so it's light on CPU and data
- **Queue** - add, remove, reorder and clear songs
- **Auto play** - when the queue runs out, it pulls related songs from YouTube Music
- **Playlists** - save the queue as a playlist and load it later (saved as JSON)
- **Album art** - small cached thumbnails
- **Remembers stuff** - volume, last queue and window size are saved between launches
- **Dark theme** - with a fire orange accent
- **Never freezes** - all network work runs in the background

## Controls

| Key | Action |
|---|---|
| **Space** | Play / pause |
| **Ctrl + Right** | Next song |
| **Ctrl + Left** | Previous song |
| **Ctrl + F** | Jump to search |
| **Enter / double click** | Play the selected song |

## Getting Started

### Download

Grab `Ember-windows-x64.zip` from the [Releases](https://github.com/Senvor/Ember/releases) page, extract it and run `Ember.exe`. Windows 10 or 11, 64-bit.

### Running from source

#### Dependencies

- [Python](https://www.python.org/) 3.12 (tick **"Add python.exe to PATH"** when installing)
- libmpv (`libmpv-2.dll`) from [mpv-winbuild](https://github.com/zhongfly/mpv-winbuild/releases). Use the plain `mpv-dev-x86_64` build, not `v3`, since old CPUs don't support it

#### Running it

```
git clone https://github.com/Senvor/Ember.git
cd Ember
pip install -r requirements.txt
```

1. Put `libmpv-2.dll` in the Ember folder, next to `main.py`
2. Double click `run.bat`, or run `python main.py`

On Linux, install `libmpv2` and `python3-tk`, then `python3 main.py`.

### If songs stop playing

YouTube changes things a lot. Run `update.bat` to update yt-dlp, then reopen Ember.

## Tech Stack

- **Python** - the whole app
- **Tkinter (ttk)** - the UI, light and built into Python
- **ytmusicapi** - search, song info and related songs
- **yt-dlp** - gets the audio stream URL
- **mpv (libmpv)** - plays the audio
- **Pillow** - album art thumbnails
- **PyInstaller + GitHub Actions** - builds the Windows release

## Project Structure

```
Ember/
├── main.py              # starts the app
├── ui.py                # Tkinter UI: search, queue, now playing, player bar
├── player.py            # audio playback with mpv
├── ytm.py               # YouTube Music search, related songs, stream URLs
├── storage.py           # settings and playlists (JSON)
├── assets/              # logo and app icon
├── run.bat              # runs Ember without a console window
├── update.bat           # updates yt-dlp
├── requirements.txt     # Python packages
└── .github/workflows/   # Windows build
```

## License

This project is licensed under the [MIT License](LICENSE). You're free to use, modify, and share it, as long as the original copyright notice is kept.
