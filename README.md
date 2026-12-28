<div align="center">

# Ember

**A lightweight YouTube Music player for old PCs.**

<img src="assets/logo-256.png" alt="Ember logo" width="128" />

A Desktop Music Player that streams from YouTube Music without needing a browser, so it runs smoothly even on a Celeron dual core with 4 GB of DDR2.

![Hackatime](https://hackatime.hackclub.com/api/v1/badge/U0B4TE3MN1G/Senvor/Ember)

**[Website](https://ember.senvor.dev)**

<a href="https://ember.senvor.dev"><img src="assets/screenshot.png" alt="Ember playing drifting by Blut Own, with a mix open and Up next on the right" width="800" /></a>

</div>

---

## What is it?

Ember is a small Music Player I made in Python. The YouTube Music website is way too heavy for a low-end PC, so Ember skips the Browser completely. It searches YouTube Music, grabs just the audio stream, and plays it with mpv. It uses about 60-120 MB of RAM while playing.

It runs on Windows, Linux and macOS, and there's an Android App too that shares the same Python code for search, mixes, lyrics and Spotify import. It's free, with no ads, no account and no subscription.

## Why I Built It

The YouTube Music website is way too heavy for a low-end PC. I wanted a player that skips the browser and only grabs the audio, light enough to run smoothly on old hardware like a Celeron dual core with 4 GB of DDR2.

## Features

### Playing music

- **Search YouTube Music**: songs with title, artist and length.
- **Audio only streaming**: no video is ever downloaded, so it's light on CPU and data.
- **Queue**: add, remove, reorder and clear songs. **Up next** opens in a panel on the side (Ctrl + Q). Double-click to jump, drag a song to move it, press Delete to remove it.
- **Synced lyrics**: **Lyrics** opens on the side too (Ctrl + L), with karaoke-style lyrics that follow the song (from LRCLIB, with YouTube Music's lyrics as a fallback). Click a line to jump there. Lyrics are cached, so they show offline too.
- **Liked Songs**: press the heart on the playing song, or right-click any song. They're pinned on top of your Library and count extra in your Daily Mix.
- **Even volume**: loudness normalisation uses YouTube's own loudness number for each song, so nothing is suddenly loud or quiet (on by default, in Settings).
- **Gapless and crossfade**: songs run straight into each other, or fade into the next over 1-8 seconds (Settings, off by default).
- **Shuffle and repeat**: shuffle mixes up what's next in the queue, and repeat goes through the queue again or loops one song.
- **Sleep timer**: stop the music after 15 to 60 minutes, or at the end of the song. It's the moon in the full player, or Ctrl + T.
- **Auto play**: when the queue runs out, it pulls related songs from YouTube Music.
- **Radio**: start a radio from any song and it keeps playing that song while Ember fills Up next with similar ones. Your current song never restarts, shuffle switches off so the radio plays in order, and if the radio can't load, your queue stays exactly as it was.
- **Faster starts**: the next song's link is fetched while the current one plays, so skipping is quick.
- **Full-window Now Playing**: click the cover or title in Now Playing (or the empty part of the player bar, or the **▴** button, or Ctrl + N) and a big cover slides up over the window. Drag it down, or press Esc or **▾**, to slide it away. You can also drag the cover up to open it.

### Mixes and your taste

- **Daily Mix**: a fresh mix every day, built from the songs and artists you play the most.
- **New Finds**: artists similar to your taste that you haven't listened to yet.
- **Learns your taste**: a song counts as liked once you play past 30 seconds, and skips in the first 15 seconds count against it. Old plays slowly fade, so the mixes follow what you're into now. Everything stays on your PC in `history.json`.

### Library, playlists and downloads

- **Library**: arranged like Spotify. Liked Songs and Downloaded are pinned on top, then your playlists, with Playlists / Artists / Downloaded chips and one Sort button (Recent or A-Z, remembered). Double-click a playlist to open it, press Play to start it, right-click anything for more (add to queue, download, remove download, delete). Backspace goes back.
- **Playlists**: save the queue as a playlist, or keep one from Search. Each playlist has its own page with **Download playlist**. Every song is saved for offline (already-saved songs are skipped), songs added later download too, and **Remove download** frees the space.
- **Download and save**: press Download on any song to keep it, or download a whole playlist from its page. Library → Downloaded lists your downloaded playlists and songs, and they play from disk with no internet. The audio is saved as YouTube sends it, so nothing is re-encoded.
- **Playlists in a file**: export one playlist or all of them, and import the file on another PC or on Android (Library → ⋯).
- **Import from Spotify**: paste a public Spotify playlist or album link and Ember finds each song on YouTube Music and saves it as a playlist. No Spotify account needed (up to about 100 songs per link).
- **Smart offline**: optionally keeps today's Daily Mix and your On repeat songs downloaded, within a size cap you choose, and cleans up old ones (Settings).
- **Goes offline gracefully**: Ember checks the connection every ~17 seconds (and right after a network error). If it drops while you're on Home or Search, it switches to **Library → Downloaded** and shows a "You're offline" banner with your saved songs. Next skips songs that aren't saved and Auto play pauses until you're back. When the connection returns you see "Back online" and stay where you are.

### Extras

- **Last.fm scrobbling**: optional, with your own Last.fm API key. It scrobbles after half a song or 4 minutes, and keeps scrobbles made offline until they can be sent.
  - Your Last.fm API secret and session key are kept in your OS keychain (Windows Credential Manager, macOS Keychain, or Secret Service on Linux) through the `keyring` package. If no keychain is available (Android, or a Linux desktop without one), they fall back to `lastfm.json` in Ember's data folder, so keep that folder private. Your password is never stored.
- **Discord Rich Presence**: shows "Listening to Ember" with the song and artist while Discord is open (toggle in Settings).
- **Media controls**: the song, its cover and the buttons show in the system's own media controls (the Windows volume overlay, Linux desktops through MPRIS, the Mac's Now Playing), and your keyboard's media keys work even when Ember is in the background.
- **Updates itself**: Ember checks for a new release on launch, downloads it in the background and checks it against the release's SHA-256 checksum (`SHA256SUMS.txt`). Then one click on **Restart to update** installs it. If the checksum is missing or doesn't match, the button opens the Releases page instead.
- **Help built in**: press F1 for all the shortcuts. **Report a problem** and your log file are in Settings > About.
- **Remembers stuff**: volume, last queue and window size are saved between launches.
- **Keeps your data in AppData**: settings, playlists and history go in `%APPDATA%\Ember`, and downloaded songs go in `%LOCALAPPDATA%\Ember\Songs`, so updating Ember never touches them. On macOS that's `~/Library/Application Support/Ember`, and on Linux it's `~/.local/share/Ember`. Files from older versions move over on first launch.
- **Never freezes**: all network work runs in the background.

### The look

- **New look**: a layered near-black palette (Spotify / YouTube Music style) with white text, light-grey secondary text, Ember orange for actions, and pills that turn white when selected. Every text colour meets WCAG AA contrast.
- **Glass look**: the current song's cover is blurred behind frosted panels that take on its colour. The blur runs on a tiny image, so it stays light on old PCs. If you don't want it, pick **Dark** as the theme in Settings.
- **Dark theme** with a fire orange accent.
- **Album art**: sharp cached covers.
- **Clean fonts**: Space Grotesk for the interface and JetBrains Mono for times, bundled and loaded just for Ember, so nothing gets installed on your PC.
- **Sharp on any screen**: text stays crisp at 125%, 150% and higher display scaling.

### On Android

The Android app (in `android/`) shares Ember's Python code for search, mixes, lyrics and Spotify import, and adds:

- **One player, from mini to full screen**: the miniplayer and Now Playing are one surface, like YouTube Music. Drag the miniplayer up and it follows your finger into full screen (the cover grows into place, the controls fade in, the bottom bar slides away). Drag down from the top or the cover to shrink it back over Home. Let go and it springs open or closed by how far and how fast you swiped. Tap the miniplayer to open, Back or the chevron to close.
- **Up next sheet**: one draggable surface like the player. With the player open, swipe up from the Up next handle (or anywhere low on the player) and the queue follows your finger, while the cover and controls shrink, fade and lift behind a dimming scrim. Let go and it springs open or closed by distance and speed. Swipe down on the queue (once its list is at the top) to pull it back the same way. Back closes the queue first, then the player. Tap to jump, drag the handle to reorder, swipe a song away to remove it.
- **Offline mode**: if the connection drops while you're on Home or Search, Ember moves you to Library → Downloaded with a "You're offline" banner about your saved songs (never while Now Playing, Settings or a sheet is open). Songs that aren't saved are skipped, and a saved song that's playing is never interrupted. When you're back online you get "Back online", stay where you are, and Home quietly refreshes.
- **Redesigned look**: layered near-black surfaces, white titles and grey subtitles, bold section headers, 8dp rounded covers and round artist photos, white "selected" pills, a bottom bar that fades into the page, an art-tinted miniplayer, and cover-colour gradients on Now Playing, playlist and artist headers. Text meets WCAG AA contrast throughout.
- **Library**: one quiet page like Spotify / YouTube Music. Playlists, Artists and Downloaded chips with a single sort and view button (Recent or A-Z, list or grid, remembered), Liked Songs, Downloaded and Up next pinned on top, then your playlists with mosaic covers. Tap anything to open its page (cover, Play, Shuffle, songs). The ⋮ menu or a long press has the rest. **+** saves the queue as a playlist or imports from Spotify.
- **Downloadable playlists**: **Download** on a playlist's page (or on a playlist from Search) keeps every song on the phone, skips ones already saved, shows progress, and catches up on songs added later. Downloaded playlists get their own list under Library → Downloaded, apart from single songs.
- **Lyrics** in Now Playing, and the **heart** on the player and in song menus (Liked Songs is pinned in Library).
- **Radio**: start a radio from the song that's playing and it carries on without a gap, while Up next fills with similar songs.
- **Playlists in a file**: the **+** menu in Library exports your playlists and imports them, from a phone or a PC.
- **Home-screen widget**: cover, title, artist, previous, play/pause and next.
- **Android Auto**: browse Daily Mix, On repeat, Recently played, Liked Songs and your playlists in the car.
- **Smart offline** on Wi-Fi by default, plus even volume, crossfade, Spotify import and Last.fm, all in Settings.

<div align="center">
  <img src="docs/img/android.webp" alt="Ember's Android app on the Home screen with the Daily Mix" width="280" />
  <br/>
  <i>The Android app, with today's Daily Mix on Home.</i>
</div>

## Controls

| Key | Action |
|---|---|
| **Space** | Play / pause |
| **Ctrl + Right** | Next song |
| **Ctrl + Left** | Previous song |
| **Ctrl + Up / Down** | Volume up / down |
| **Ctrl + S** | Shuffle on / off |
| **Ctrl + R** | Repeat: off, all, one |
| **Ctrl + F** | Jump to search |
| **Ctrl + 1 / 2 / 3** | Home / Search / Library |
| **Ctrl + Q** | Open / close Up next |
| **Ctrl + L** | Open / close the lyrics |
| **Ctrl + N** | Open / close the full-window Now Playing |
| **Ctrl + T** | Sleep timer |
| **F11** | Fullscreen on / off (Ctrl + Cmd + F on a Mac) |
| **Esc** | Close the full-window Now Playing, then leave fullscreen, then close the side panel |
| **Backspace** | Go back |
| **F1** | All the shortcuts |
| **Media keys** | Play / pause, next, previous |
| **Enter / double click** | Play the selected song |

The tabs at the top switch between **Home**, **Search** and **Library**. Daily Mix, New Finds and the other mixes are on Home, and **Play all** puts the whole list into the queue. Before you've played anything, the mixes start from popular songs (UK charts).

## Getting Started

### Dependencies

Ember is made for old hardware like this:

- **CPU:** any dual core (made for an Intel Celeron)
- **RAM:** 4 GB (Ember itself uses about 60-120 MB)
- **OS:** Windows 10 or 11 (64-bit), Linux (64-bit) or macOS on Apple Silicon
- **Internet:** about 1 MB per minute of music

To run it from source you also need:

- [Python](https://www.python.org/) 3.12 (tick **"Add python.exe to PATH"** when installing)
- libmpv (`libmpv-2.dll`) from [mpv-winbuild](https://github.com/zhongfly/mpv-winbuild/releases). Use the plain `mpv-dev-x86_64` build, not `v3`, since old CPUs don't support it

### Installing

Download Ember from **[ember.senvor.dev](https://ember.senvor.dev)**, or grab `Ember-Setup-x64.exe` from the [Releases](https://github.com/Senvor/Ember/releases) page and run it. It installs for just you, so no admin password is needed, and it adds Ember to the Start menu. Windows 10 or 11, 64-bit.

Ember isn't code-signed yet, so Windows may show a blue "Windows protected your PC" box. Click **More info**, then **Run anyway**.

If the installer won't run on your PC, grab `Ember-portable-x64.zip` instead, extract it anywhere and run `Ember.exe` from inside the folder. The portable version doesn't update itself, so download new versions from Releases.

- **Linux:** grab `Ember-linux-x64.tar.gz`, extract it and run `Ember/Ember`.
- **macOS (Apple Silicon):** grab `Ember-macos-arm64.zip`, unzip it and move `Ember.app` to Applications. The app isn't signed, so the first time, right-click it and choose **Open**.

On Linux and macOS, Ember tells you when there's a new version and opens the Releases page.

### Running it

The installed app runs from the Start menu (or `Ember.exe`, `Ember/Ember` or `Ember.app`). To run it from source:

```
git clone https://github.com/Senvor/Ember.git
cd Ember
pip install -r requirements.txt
```

1. Put `libmpv-2.dll` in the Ember folder, next to `main.py`
2. Double click `run.bat`, or run `python main.py`

On Linux, install `libmpv2` and `python3-tk`, then `python3 main.py`.

To check a change without opening the window: `python tests/smoke_test.py` (it also runs in the Windows build).

### Building the exe yourself

```
pip install -r requirements.txt pyinstaller
pyinstaller --noconsole --name Ember --icon assets/logo.ico --add-binary "libmpv-2.dll;." --add-binary "bin/qjs.exe;bin" --add-data "assets;assets" --collect-data ytmusicapi --collect-data yt_dlp_ejs main.py
```

Put `qjs.exe` from [QuickJS](https://github.com/quickjs-ng/quickjs/releases) in a `bin` folder first. YouTube needs a JavaScript runtime to hand out audio links, and QuickJS is the smallest one. If Deno or Node is installed, Ember uses that instead.

The app ends up in `dist/Ember`. GitHub Actions does the same thing on every push.

## Help

- "Windows protected your PC" when installing? Ember isn't code-signed, so Windows doesn't know the publisher. Click **More info**, then **Run anyway**. It's safe, and the code is all here.
- macOS says Ember "can't be opened"? Right-click `Ember.app` and choose **Open**, then **Open** again.
- "YouTube blocked the stream" or songs stop playing? YouTube changes things a lot. The desktop app fetches a newer yt-dlp by itself when there is one, so restart Ember when it says so. From source, run `update.bat`.
- Ember won't start from source (libmpv error)? `libmpv-2.dll` has to be next to `main.py`. Use the plain `x86_64` build, not `v3`.
- Auto play stopped? Related songs couldn't load. Pick another song and it starts again.
- Something else broke? Open Settings > About in Ember and press **Report a problem**. Attach your log (**Open log** is right next to it) so it can be fixed quickly. You can also [open an issue](https://github.com/Senvor/Ember/issues/new/choose) here.

### FAQ

**Is Ember free?** Yes, completely. No ads, no account, no subscription.

**Do I need a YouTube or Google account?** No. Ember plays without signing in.

**Is it safe?** The whole source code is in this repo, and every download on the Releases page is built from it by GitHub Actions. Windows warns about it only because it isn't code-signed.

**Does it work offline?** Songs you've downloaded play with no internet. Everything else streams.

**How do I uninstall it?** Windows: Settings > Apps > Installed apps > Ember > Uninstall. Your settings stay in `%APPDATA%\Ember` and songs in `%LOCALAPPDATA%\Ember\Songs`, so delete those folders too if you want everything gone. Portable, Linux and macOS: just delete the folder or app.

### Privacy

Ember has no account, no analytics and no tracking. Your listening history, playlists and settings are saved only on your PC. Ember only talks to the services it needs:

- **YouTube and YouTube Music** to search and play songs.
- **GitHub** to check for updates and get the Senvor's Picks list. When there's a newer yt-dlp, the desktop app downloads it from PyPI.
- **LRCLIB** while Lyrics is open. It gets the song's title, artist and length, so it can find the lyrics.
- **Spotify**, only when you import a playlist or album link.
- **Last.fm**, only if you connect it. It gets the songs you play.
- **Discord**, if it's open on your PC. It shows the song and artist, and you can turn that off in Settings.

To know if you're online, the desktop app also tries to connect to YouTube Music every ~17 seconds, or to `1.1.1.1` and `8.8.8.8` if that doesn't answer. The log file (`ember.log`) stays on your PC unless you choose to share it.

## Tech Stack

- **Python** - the whole app
- **Tkinter (ttk)** - the UI, light and built into Python
- **ytmusicapi** - search, song info and related songs
- **yt-dlp** - gets the audio stream URL
- **mpv (libmpv)** - plays the audio
- **Pillow** - album art thumbnails
- **PyInstaller + GitHub Actions** - builds the Windows release
- **Kotlin + Jetpack Compose** - the Android app and its UI
- **AndroidX Media3 / ExoPlayer** - playback on Android
- **NewPipe Extractor** - audio streams on Android
- **Chaquopy** - runs Ember's Python code (ytmusicapi, yt-dlp) on Android
- **Coil** - artwork loading on Android

## Project Structure

```
Ember/
├── main.py              # starts the app
├── ui.py                # the window: starts everything, keys, layout, the clock
├── ui_base.py           # colours and helpers shared by the ui_ files
├── ui_list.py           # the song list: covers, artists, marks, dragging
├── ui_look.py           # styles, themes, menus, dialogs, window placement
├── ui_pages.py          # Home, Search, and playlist / mix / artist pages
├── ui_library.py        # Library, playlists, downloads, imports, smart offline
├── ui_player.py         # player bar, side panel, full player, lyrics
├── ui_playback.py       # queue, gapless, skips, shuffle, offline, sleep timer
├── ui_settings.py       # settings, help, updates
├── widgets.py           # icon buttons, slider, switches, cover tiles, scrolling
├── icons.py             # the icons, as line drawings
├── skin.py              # smooth round shapes and icons for the window
├── covers.py            # cover art fetched, cropped and cached in the background
├── theme.py             # colour tokens shared with the Android app
├── library.py           # how the Library tab is arranged
├── taste.py             # learns your taste, builds Daily Mix and New Finds
├── winplace.py          # keeps the window fully on screen
├── player.py            # audio playback with mpv
├── ytm.py               # YouTube Music search, related songs, stream URLs
├── storage.py           # settings and playlists (JSON)
├── glass.py             # blurred backdrop and glass panel colours
├── updater.py           # checks GitHub Releases and installs updates
├── fonts.py             # loads the bundled fonts
├── mediacontrols.py     # the system's media controls (Windows, Linux, macOS)
├── mediakeys.py         # keyboard media keys on Windows when those aren't there
├── playlistfile.py      # playlists in a file: export and import
├── crashlog.py          # writes errors to ember.log
├── dpi.py               # sharp text on scaled Windows displays
├── lyrics.py            # synced lyrics (LRCLIB, YouTube Music), cached on disk
├── spotify.py           # reads public Spotify playlists and matches them on YouTube Music
├── lastfm.py            # optional Last.fm scrobbling with an offline queue
├── discord_rpc.py       # Discord Rich Presence over Discord's local IPC
├── netwatch.py          # background internet check and the offline queue rules
├── installer/ember.iss  # Inno Setup script for Ember-Setup-x64.exe
├── version.py           # app version
├── ytupdate.py          # fetches a newer yt-dlp for the built app
├── ytdlp.json           # the yt-dlp version (and checksums) built apps should use
├── picks.json           # songs for the Senvor's Picks shelf
├── tests/
│   ├── smoke_test.py    # headless check: imports every module, tests the logic (no window, no internet)
│   ├── playback_test.py # playback stress test with a fake mpv
│   ├── mpris_test.py    # Linux media controls over a real D-Bus (used by CI)
│   ├── screens.py       # screenshots of every main view (used by CI)
│   └── set_resolution.py # sets the screen size on the Windows CI runner
├── scripts/
│   ├── bump_ytdlp.py    # points ytdlp.json at a new yt-dlp release
│   ├── get_vulkan.py    # downloads the Vulkan loader for the Windows build
│   └── make_logo.py     # draws the logo and icon sizes into assets/
├── android/             # Android app (Kotlin, Jetpack Compose, Chaquopy)
├── docs/                # website (ember.senvor.dev)
├── assets/              # logo, icons, fonts and screenshot
├── run.bat              # runs Ember without a console window
├── update.bat           # updates yt-dlp
├── requirements.txt     # Python packages
├── .github/             # builds, tests, release notes and issue templates
└── LICENSE              # GNU GPL v3.0
```

## What I Learned

- Grabbing just the audio stream from YouTube Music and playing it with mpv
- Keeping RAM use low enough for an old Celeron with 4 GB
- Packaging a Python app into an exe with PyInstaller, and the files it forgets to include
- Fixing crashes from a missing Vulkan driver by bundling the loader
- Building a Daily Mix from what you actually play, all saved on your own PC
- Building for Windows, macOS, Linux and Android with GitHub Actions

## AI Usage

Ember is my idea and I built it for my own old PC. I used AI coding tools throughout to help write, refactor and debug parts of the Python desktop app and the Kotlin Android app. I also used an AI assistant for this README (it wrote the Why I Built It and What I Learned sections in my voice from what I told it), the GitHub preview image, and repo chores like badges and CI reruns. I tested it myself and decided what went in.

## Credits

Ember wouldn't exist without these projects:

- [ytmusicapi](https://github.com/sigma67/ytmusicapi) - YouTube Music search and related songs
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) - audio stream URLs
- [mpv](https://mpv.io/) and [python-mpv](https://github.com/jaseg/python-mpv) - playback
- [mpv-winbuild](https://github.com/zhongfly/mpv-winbuild) - Windows builds of libmpv
- [LRCLIB](https://lrclib.net) - synced lyrics
- [NewPipe Extractor](https://github.com/TeamNewPipe/NewPipeExtractor) - audio streams on Android (GPL-3.0)
- [Chaquopy](https://chaquo.com/chaquopy/) - runs ytmusicapi and yt-dlp on Android
- [AndroidX Media3 / ExoPlayer](https://github.com/androidx/media) - playback on Android
- [Coil](https://github.com/coil-kt/coil) - artwork loading on Android
- [Space Grotesk](https://github.com/floriankarsten/space-grotesk) and [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) - fonts, under the SIL Open Font License (in `assets/fonts`)

## Disclaimer

Ember isn't affiliated with, endorsed by or connected to YouTube or Google. YouTube and YouTube Music are trademarks of Google LLC. Ember is a personal project made for learning, and you're responsible for following YouTube's terms where you live.

## License

This project is licensed under the [GNU GPL v3.0](LICENSE). You're free to use, modify, and share it, as long as modified versions stay open source under GPL-3.0. Ember moved from MIT to GPL-3.0 in December 2026, because the Android app builds on NewPipe Extractor, which is GPL-3.0.
