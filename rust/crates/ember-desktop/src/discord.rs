//! Discord Rich Presence: "Listening to Ember" with the song, artist and cover
//! while Discord is open. Runs on its own thread and reconnects by itself.

use std::sync::mpsc::{Receiver, Sender, channel};
use std::time::Duration;

use discord_rich_presence::activity::{Activity, ActivityType, Assets, Timestamps};
use discord_rich_presence::{DiscordIpc, DiscordIpcClient};

/// Ember's Discord application ("Ember", discord.com/developers/applications).
pub const APP_ID: &str = "1582717515233234978";

#[derive(Clone, Debug, PartialEq)]
pub struct Presence {
    pub title: String,
    pub artist: String,
    pub cover: String,
    /// Unix seconds the song started (adjusted for seeks), None when paused.
    pub started: Option<i64>,
    pub length: Option<i64>,
}

pub struct Rpc {
    tx: Sender<Option<Presence>>,
    last: Option<Option<Presence>>,
}

impl Rpc {
    pub fn start() -> Self {
        let (tx, rx) = channel();
        std::thread::Builder::new().name("ember-discord".into()).spawn(move || run(rx)).ok();
        Self { tx, last: None }
    }

    /// Show a song (or clear with None). Repeats are ignored.
    pub fn set(&mut self, p: Option<Presence>) {
        if self.last.as_ref() == Some(&p) {
            return;
        }
        self.last = Some(p.clone());
        let _ = self.tx.send(p);
    }
}

fn run(rx: Receiver<Option<Presence>>) {
    let mut client = DiscordIpcClient::new(APP_ID);
    let mut connected = false;
    let mut want: Option<Presence> = None;
    let mut dirty = false;
    loop {
        match rx.recv_timeout(Duration::from_secs(15)) {
            Ok(p) => {
                want = p;
                dirty = true;
            }
            Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {}
            Err(_) => {
                let _ = client.close();
                return;
            }
        }
        if !connected {
            connected = client.connect().is_ok();
            dirty |= connected;
        }
        if !connected || !dirty {
            continue;
        }
        let res = match &want {
            None => client.clear_activity(),
            Some(p) => {
                let large = if p.cover.starts_with("https://") { p.cover.as_str() } else { "ember" };
                let mut a = Activity::new()
                    .activity_type(ActivityType::Listening)
                    .details(p.title.as_str())
                    .state(p.artist.as_str())
                    .assets(Assets::new().large_image(large).large_text(p.title.as_str()).small_image("ember").small_text("Ember"));
                if let Some(s) = p.started {
                    // Discord wants milliseconds.
                    let mut t = Timestamps::new().start(s * 1000);
                    if let Some(l) = p.length {
                        t = t.end((s + l) * 1000);
                    }
                    a = a.timestamps(t);
                }
                client.set_activity(a)
            }
        };
        match res {
            Ok(()) => dirty = false,
            Err(_) => connected = false, // Discord closed: try again later
        }
    }
}
