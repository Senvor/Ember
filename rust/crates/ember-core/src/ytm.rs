//! YouTube Music: search, radio, artists, charts and song details.
//!
//! Backed by rustypipe (an InnerTube client written in Rust). Everything here
//! is blocking: the UI calls it from background threads. A small tokio
//! runtime runs rustypipe's async calls.

use std::collections::HashMap;
use std::sync::OnceLock;
use std::time::{Duration, Instant};

use anyhow::{Context, anyhow};
use parking_lot::Mutex;
use rustypipe::client::RustyPipe;
use rustypipe::model::{ArtistId, Thumbnail, TrackItem};

use rustypipe::param::Country;

use crate::model::{Track, format_duration};
use crate::source::{MusicSource, Result};

/// A shared runtime for async libraries, used from blocking code.
pub fn runtime() -> &'static tokio::runtime::Runtime {
    static RT: OnceLock<tokio::runtime::Runtime> = OnceLock::new();
    RT.get_or_init(|| {
        tokio::runtime::Builder::new_multi_thread()
            .worker_threads(2)
            .thread_name("ember-net")
            .enable_all()
            .build()
            .expect("tokio runtime")
    })
}

fn smallest(thumbs: &[Thumbnail]) -> String {
    thumbs
        .iter()
        .min_by_key(|t| t.width.max(1) * t.height.max(1))
        .map(|t| t.url.clone())
        .unwrap_or_default()
}

fn join_artists(a: &[ArtistId]) -> String {
    let names: Vec<&str> = a.iter().map(|x| x.name.as_str()).filter(|n| !n.is_empty()).collect();
    if names.is_empty() { "Unknown".into() } else { names.join(", ") }
}

/// rustypipe's track -> Ember's small track.
pub fn track_from(t: &TrackItem) -> Track {
    let artist_id = t
        .artist_id
        .clone()
        .or_else(|| t.artists.iter().find_map(|a| a.id.clone()))
        .unwrap_or_default();
    Track {
        id: t.id.clone(),
        title: if t.name.is_empty() { "Unknown".into() } else { t.name.clone() },
        artist: join_artists(&t.artists),
        duration: t.duration.map(format_duration).unwrap_or_default(),
        thumb: smallest(&t.cover),
        artist_id,
    }
}

/// YouTube Music, with small in-memory caches.
pub struct Ytm {
    rp: RustyPipe,
    /// When YouTube refuses the "next" endpoint (radio, song details) with 403/429,
    /// stop asking for a while so every shelf doesn't wait on retries.
    next_blocked_until: Mutex<Option<Instant>>,
    search_cache: Mutex<HashMap<String, Vec<Track>>>,
    artist_cache: Mutex<HashMap<String, (Instant, (Vec<Track>, Vec<(String, String)>))>>,
    song_cache: Mutex<HashMap<String, Track>>,
}

/// Where an explicitly placed rustypipe-botguard is: $EMBER_BOTGUARD or `bin/` next to the app.
fn botguard_path() -> Option<std::path::PathBuf> {
    if let Some(p) = std::env::var_os("EMBER_BOTGUARD") {
        return Some(p.into());
    }
    let exe = if cfg!(windows) { "rustypipe-botguard.exe" } else { "rustypipe-botguard" };
    let dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
    [dir.join("bin").join(exe), dir.join(exe)].into_iter().find(|p| p.is_file())
}

impl Ytm {
    pub fn new() -> Result<Self> {
        let cache = crate::storage::path("rustypipe");
        let _ = std::fs::create_dir_all(&cache);
        let mut b = RustyPipe::builder().storage_dir(cache.clone());
        // PO tokens: rustypipe-botguard from $EMBER_BOTGUARD or `bin/` next to the
        // app; otherwise rustypipe looks on PATH by itself.
        if let Some(bg) = botguard_path() {
            b = b.botguard_bin(bg.into_os_string()).botguard_snapshot_file(cache.join("botguard-snapshot.bin"));
        }
        if let Ok(vd) = std::env::var("EMBER_VISITOR_DATA") {
            if !vd.is_empty() {
                b = b.visitor_data(vd);
            }
        }
        let rp = b
            .no_reporter()
            .n_http_retries(1)
            .timeout(Duration::from_secs(20))
            .country(Country::In)
            .build()
            .context("rustypipe")?;
        Ok(Self {
            rp,
            next_blocked_until: Mutex::new(None),
            search_cache: Mutex::new(HashMap::new()),
            artist_cache: Mutex::new(HashMap::new()),
            song_cache: Mutex::new(HashMap::new()),
        })
    }

    fn next_blocked(&self) -> bool {
        self.next_blocked_until.lock().is_some_and(|t| Instant::now() < t)
    }

    /// Remember a refusal (403 Forbidden / 429 Too Many Requests) for ten minutes.
    fn note_refusal(&self, e: &rustypipe::error::Error) {
        if let rustypipe::error::Error::HttpStatus(code, _) = e {
            if *code == 403 || *code == 429 {
                log::warn!("YouTube refused the next endpoint ({code}); using fallbacks for 10 minutes");
                *self.next_blocked_until.lock() = Some(Instant::now() + Duration::from_secs(600));
            }
        }
    }

    pub fn rustypipe(&self) -> &RustyPipe {
        &self.rp
    }

    /// What YouTube Music suggests while someone is still typing.
    pub fn suggest(&self, query: &str) -> Vec<String> {
        let q = query.trim();
        if q.is_empty() {
            return vec![];
        }
        runtime()
            .block_on(self.rp.query().music_search_suggestion(q))
            .map(|s| s.terms.into_iter().take(8).collect())
            .unwrap_or_default()
    }

    /// Songs YouTube Music would play next after `video_id` (autoplay).
    pub fn related(&self, video_id: &str, limit: usize) -> Result<Vec<Track>> {
        let mut r = self.radio(video_id, limit + 1)?;
        r.retain(|t| t.id != video_id);
        r.truncate(limit);
        Ok(r)
    }
}

impl MusicSource for Ytm {
    fn search(&self, query: &str, limit: usize) -> Result<Vec<Track>> {
        let key = query.trim().to_lowercase();
        if key.is_empty() {
            return Ok(vec![]);
        }
        if let Some(hit) = self.search_cache.lock().get(&key) {
            return Ok(hit.clone());
        }
        let res = runtime().block_on(self.rp.query().music_search_tracks(query.trim()))?;
        let tracks: Vec<Track> = res.items.items.iter().filter(|t| !t.id.is_empty()).take(limit).map(track_from).collect();
        if !tracks.is_empty() {
            // never remember an empty answer: it may just have been a bad moment
            self.search_cache.lock().insert(key, tracks.clone());
        }
        Ok(tracks)
    }

    fn radio(&self, video_id: &str, limit: usize) -> Result<Vec<Track>> {
        if self.next_blocked() {
            return Err(anyhow!("radio unavailable right now"));
        }
        let p = runtime().block_on(self.rp.query().music_radio_track(video_id)).inspect_err(|e| self.note_refusal(e))?;
        Ok(p.items.iter().filter(|t| !t.id.is_empty()).take(limit).map(track_from).collect())
    }

    fn artist(&self, artist_id: &str) -> Result<(Vec<Track>, Vec<(String, String)>)> {
        if let Some((at, v)) = self.artist_cache.lock().get(artist_id) {
            if at.elapsed() < Duration::from_secs(3600) {
                return Ok(v.clone());
            }
        }
        let a = runtime().block_on(self.rp.query().music_artist(artist_id, false))?;
        let songs: Vec<Track> = a
            .tracks
            .iter()
            .filter(|t| !t.id.is_empty())
            .map(|t| {
                let mut tr = track_from(t);
                tr.artist_id = artist_id.to_string(); // featured songs can list someone else first
                tr
            })
            .collect();
        let related = a.similar_artists.iter().map(|r| (r.id.clone(), r.name.clone())).collect();
        let out = (songs, related);
        self.artist_cache.lock().insert(artist_id.to_string(), (Instant::now(), out.clone()));
        Ok(out)
    }

    fn trending_artists(&self, country: &str) -> Result<Vec<String>> {
        let c = match country.to_ascii_uppercase().as_str() {
            "IN" => Country::In,
            "GB" => Country::Gb,
            "US" => Country::Us,
            other => return Err(anyhow!("unsupported chart country {other}")),
        };
        let charts = runtime().block_on(self.rp.query().music_charts(Some(c)))?;
        Ok(charts.artists.into_iter().map(|a| a.id).filter(|id| id.starts_with("UC")).collect())
    }

    fn song(&self, video_id: &str) -> Result<Track> {
        if let Some(t) = self.song_cache.lock().get(video_id) {
            return Ok(t.clone());
        }
        if self.next_blocked() {
            return Err(anyhow!("song details unavailable right now"));
        }
        let d = runtime().block_on(self.rp.query().music_details(video_id)).inspect_err(|e| self.note_refusal(e))?;
        let t = track_from(&d.track);
        self.song_cache.lock().insert(video_id.to_string(), t.clone());
        Ok(t)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn maps_rustypipe_tracks() {
        // rustypipe's structs are non_exhaustive: build one the way it would deserialize it.
        let t: TrackItem = serde_json::from_value(serde_json::json!({
            "id": "abc", "name": "nuts", "duration": 185,
            "cover": [{"url": "big", "width": 544, "height": 544}, {"url": "small", "width": 60, "height": 60}],
            "artists": [{"id": null, "name": "Lil Peep"}, {"id": "UCx", "name": "Rainy Bear"}],
            "artist_id": null, "album": null, "view_count": null, "track_type": "track", "track_nr": null, "by_va": false
        })).unwrap();
        let m = track_from(&t);
        assert_eq!(m.title, "nuts");
        assert_eq!(m.artist, "Lil Peep, Rainy Bear");
        assert_eq!(m.artist_id, "UCx");
        assert_eq!(m.duration, "3:05");
        assert_eq!(m.thumb, "small");
    }

    /// Live YouTube Music checks. Run with `cargo test -- --ignored` (needs internet).
    #[test]
    #[ignore]
    fn live_search_radio_artist_charts() {
        let y = Ytm::new().unwrap();
        let s = y.search("lil peep nuts", 10).unwrap();
        assert!(!s.is_empty(), "search found nothing");
        eprintln!("search: {:?}", s.iter().take(3).map(|t| format!("{} - {} [{}]", t.artist, t.title, t.id)).collect::<Vec<_>>());
        let r = y.radio(&s[0].id, 20).unwrap();
        assert!(r.len() > 5, "radio too short");
        let aid = s.iter().find(|t| !t.artist_id.is_empty()).map(|t| t.artist_id.clone()).unwrap();
        let (songs, related) = y.artist(&aid).unwrap();
        assert!(!songs.is_empty());
        eprintln!("artist songs {} related {}", songs.len(), related.len());
        let c = y.trending_artists("IN").unwrap();
        assert!(!c.is_empty(), "no IN chart artists");
        let d = y.song("jOLT6ukrQSg").unwrap();
        eprintln!("song: {d:?}");
        assert!(!d.title.is_empty());
    }
}
