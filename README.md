<div align="center">

# Ember

**A lightweight YouTube Music player for old PCs.**

<img src="assets/logo-256.png" alt="Ember logo" width="128" />

What if YouTube Music didn't need a whole browser? It runs fine on a Celeron with 4 GB of RAM, it turns out.

![Hackatime](https://hackatime.hackclub.com/api/v1/badge/U0B4TE3MN1G/Senvor/Ember)

**[Website](https://ember.senvor.dev)**

<a href="https://ember.senvor.dev"><img src="assets/screenshot.png" alt="Ember playing drifting by Blut Own, with a mix open and Up next on the right" width="800" /></a>

</div>

---

## What is it?

Ember is a small Music Player I made in Python. It searches YouTube Music, grabs only the audio, and plays it with mpv, so there's no Browser and no video eating your RAM. While playing it uses about 60-120 MB.

It runs on Windows, Linux and macOS, and there's an Android App too that uses the same Python code for search, mixes and lyrics. It's free, with no ads, no account and no subscription.

## Why I Built It

My PC is a Celeron dual core with 4 GB of DDR2, and the YouTube Music website was way too heavy for it. I wanted something that skips the browser and only grabs the audio, light enough to run smoothly on old hardware.

## Features

- **Audio only**: no video is ever downloaded, so it's light on CPU and data.
- **Queue, shuffle and repeat**, plus Auto play and Radio that keep going with similar songs.
- **Daily Mix and New Finds**, built from what you actually play. Everything stays on your PC.
- **Synced lyrics** that follow the song, from LRCLIB.
- **Library and playlists**: liked songs, playlists, and import from a Spotify link.
- **Downloads**: save songs or whole playlists and play them with no internet.
- **Media keys** and the system's media controls work even in the background.
- **Glass look**: the song's cover blurred behind the panels. One click turns it off.
- **Updates itself** with one click, checked against a SHA-256 checksum first.
- **Extras**: sleep timer, crossfade, even volume, Last.fm and Discord status.

<div align="center">
  <img src="docs/img/android.webp" alt="Ember's Android app on the Home screen with the Daily Mix" width="280" />
  <br/>
  <i>The Android app, with today's Daily Mix on Home.</i>
</div>

## Built for Old PCs

Ember was made on and for a Celeron dual core with 4 GB of DDR2. If it runs well there, it runs well anywhere.

- **RAM:** about 60-120 MB while playing
- **Data:** about 1 MB per minute of music
- **Disk:** around 150 MB, plus any songs you save
- **CPU:** almost nothing while it's minimised

## Privacy

No account, no analytics, no tracking. Your history, playlists and settings stay on your PC. Ember only talks to YouTube Music to play songs, GitHub to check for updates, and LRCLIB for lyrics. Last.fm, Discord and Spotify only if you use them.

## Controls

- **Space** - play / pause
- **Ctrl + Left / Right** - previous / next song
- **Ctrl + Up / Down** - volume
- **Ctrl + S** - shuffle
- **Ctrl + R** - repeat
- **Ctrl + Q** - Up next
- **Ctrl + L** - lyrics
- **F11** - fullscreen
- **F1** - all the shortcuts

## Getting Started

### Dependencies

- Any dual core CPU and 4 GB of RAM
- Windows 10 or 11 (64-bit), Linux (64-bit) or macOS on Apple Silicon
- To run from source: [Python](https://www.python.org/) 3.12 and libmpv (`libmpv-2.dll`) from [mpv-winbuild](https://github.com/zhongfly/mpv-winbuild/releases). Use the plain `x86_64` build, not `v3`

### Installing

Download it from **[ember.senvor.dev](https://ember.senvor.dev)** or the [Releases](https://github.com/Senvor/Ember/releases) page. The Windows installer needs no admin password. There's also a portable `.zip`, a Linux `.tar.gz`, a macOS `.dmg` (or `.zip`) and an Android `.apk`.

Or clone it:

```
git clone https://github.com/Senvor/Ember.git
cd Ember
pip install -r requirements.txt
```

### Running it

- Installed: open Ember from the Start menu.
- From source: put `libmpv-2.dll` next to `main.py`, then run:

```
python main.py
```

On Linux, install `libmpv2` and `python3-tk` first.

## Help

- "Windows protected your PC"? Ember isn't code-signed yet. Click **More info**, then **Run anyway**.
- macOS says it can't be opened? Ember isn't signed yet. Right-click `Ember.app` and choose **Open**, or go to System Settings > Privacy & Security > **Open Anyway**.
- Songs stopped playing? YouTube changes things a lot. Update Ember when it asks.
- Something else broke? Settings > About > **Report a problem**, or [open an issue](https://github.com/Senvor/Ember/issues/new/choose).

## Tech Stack

- **Python** - the whole desktop app
- **Tkinter** - the UI
- **ytmusicapi + yt-dlp** - search and audio streams
- **mpv** - playback
- **Kotlin + Jetpack Compose** - the Android app
- **GitHub Actions** - builds every release

## Project Structure

```
Ember/
├── main.py         # starts the app
├── ui*.py          # the window, pages, player and settings
├── player.py       # playback with mpv
├── ytm.py          # YouTube Music search and streams
├── taste.py        # Daily Mix and New Finds
├── lyrics.py       # synced lyrics
├── updater.py      # self updates
├── android/        # the Android app
├── docs/           # website (ember.senvor.dev)
├── assets/         # logo, icons, fonts and screenshot
├── tests/          # smoke and playback tests
└── LICENSE
```

## What I Learned

- Grabbing just the audio stream from YouTube Music and playing it with mpv
- Keeping RAM use low enough for an old Celeron with 4 GB
- Packaging a Python app into an exe with PyInstaller, and the files it forgets to include
- Fixing crashes from a missing Vulkan driver by bundling the loader
- Building a Daily Mix from what you actually play, all saved on your own PC
- Building for Windows, macOS, Linux and Android with GitHub Actions

## Credits

Built on [ytmusicapi](https://github.com/sigma67/ytmusicapi), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [mpv](https://mpv.io/), [LRCLIB](https://lrclib.net), [NewPipe Extractor](https://github.com/TeamNewPipe/NewPipeExtractor), [Chaquopy](https://chaquo.com/chaquopy/), and the [Space Grotesk](https://github.com/floriankarsten/space-grotesk) and [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) fonts.

Ember isn't affiliated with YouTube or Google.

## License

This project is licensed under the [GNU GPL v3.0](LICENSE). You're free to use, modify, and share it, as long as modified versions stay open source under GPL-3.0.
