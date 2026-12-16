//! Media keys and the OS "now playing" controls: MPRIS on Linux, the System
//! Media Transport Controls on Windows, Now Playing on macOS (souvlaki).
//! Key presses arrive on a channel the UI drains every tick.

use std::sync::mpsc::{Receiver, channel};

use souvlaki::{MediaControlEvent, MediaControls, MediaMetadata, MediaPlayback, MediaPosition, PlatformConfig};

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Key {
    Play,
    Pause,
    Toggle,
    Next,
    Previous,
    Seek(f64),
}

pub struct Media {
    controls: MediaControls,
    rx: Receiver<Key>,
    last: Option<(String, bool)>,
}

impl Media {
    pub fn start(hwnd: Option<*mut std::ffi::c_void>) -> Option<Self> {
        let config = PlatformConfig { display_name: "Ember", dbus_name: "ember", hwnd };
        let mut controls = MediaControls::new(config).map_err(|e| log::warn!("media keys unavailable: {e:?}")).ok()?;
        let (tx, rx) = channel();
        controls
            .attach(move |e: MediaControlEvent| {
                let k = match e {
                    MediaControlEvent::Play => Key::Play,
                    MediaControlEvent::Pause => Key::Pause,
                    MediaControlEvent::Toggle => Key::Toggle,
                    MediaControlEvent::Next => Key::Next,
                    MediaControlEvent::Previous => Key::Previous,
                    MediaControlEvent::SetPosition(MediaPosition(d)) => Key::Seek(d.as_secs_f64()),
                    _ => return,
                };
                let _ = tx.send(k);
            })
            .map_err(|e| log::warn!("media keys: {e:?}"))
            .ok()?;
        Some(Self { controls, rx, last: None })
    }

    pub fn poll(&self) -> Vec<Key> {
        self.rx.try_iter().collect()
    }

    pub fn update(&mut self, title: &str, artist: &str, cover: &str, playing: bool, pos: std::time::Duration, len: Option<std::time::Duration>) {
        let key = (format!("{title}\u{1}{artist}"), playing);
        if self.last.as_ref() == Some(&key) {
            return;
        }
        if self.last.as_ref().map(|l| &l.0) != Some(&key.0) {
            let _ = self.controls.set_metadata(MediaMetadata {
                title: Some(title),
                artist: Some(artist),
                album: None,
                cover_url: if cover.is_empty() { None } else { Some(cover) },
                duration: len,
            });
        }
        let progress = Some(MediaPosition(pos));
        let _ = self.controls.set_playback(if playing { MediaPlayback::Playing { progress } } else { MediaPlayback::Paused { progress } });
        self.last = Some(key);
    }
}
