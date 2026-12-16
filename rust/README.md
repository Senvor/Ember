# Ember 2 (Rust)

The Rust rewrite of Ember, following the Discord "Phoenix" model:

- **`crates/ember-core`** — all the logic, no UI: YouTube Music search, radio,
  artists and charts (RustyPipe), stream resolving (RustyPipe first, the yt-dlp
  sidecar as fallback), history and taste (Daily Mix, New Finds, Trending in
  India), the Home shelves, Senvor's Picks (read live from `picks.json` on main),
  the Library arrangement, the play queue, synced lyrics (LRCLIB) and Last.fm.
  It reads and writes the same files as v1 (`history.json`, `settings.json`,
  `playlists.json`, `saved.json`), so your history carries over.
- **`crates/ember-desktop`** — the desktop app in [GPUI](https://www.gpui.rs/)
  (Zed's GPU UI framework) for Windows, Linux and macOS. Audio through rodio +
  Symphonia, Discord Rich Presence, media keys (MPRIS / SMTC / Now Playing).
- **Android** keeps its Jetpack Compose UI (`../android`). A later milestone binds
  `ember-core` through UniFFI and replaces the Kotlin/Python logic piece by
  piece, keeping NewPipeExtractor as the stream fallback.

## Build

```sh
cd rust
cargo test -p ember-core            # unit tests (no network)
cargo test -p ember-core -- --ignored   # live YouTube Music checks
cargo run -p ember-desktop          # the desktop app
```

Linux needs: `libasound2-dev libxkbcommon-x11-dev libwayland-dev libx11-xcb-dev
libxcb-xkb-dev libfontconfig1-dev libvulkan-dev` (and a Vulkan driver).
For the stream fallback, put `yt-dlp` on PATH or in `bin/` next to the binary.

## Keys

| Key | Does |
| --- | --- |
| Space | Play / pause |
| F11 (Ctrl+Cmd+F on macOS) | Full screen; Esc leaves it |
| Ctrl+N | Open / close Now Playing (Esc closes it) |
| Ctrl+→ / Ctrl+← | Next / previous |
| → / ← | Seek 5 s |
| Ctrl+↑ / Ctrl+↓ | Volume |
| Ctrl+R or F5 | Refresh Home |

The window remembers its size, position, maximised and full-screen state.
