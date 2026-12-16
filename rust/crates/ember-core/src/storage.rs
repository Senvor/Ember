//! Settings, playlists, history and downloads, kept in the OS app data folder.
//!
//! Same folder and file names as v1, so updating from v1 keeps everything:
//! Windows `%APPDATA%\Ember`, macOS `~/Library/Application Support/Ember`,
//! Linux `~/.local/share/Ember` (`$XDG_DATA_HOME`). `EMBER_DATA` overrides it
//! (the tests use that).

use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::{Map, Value};

use crate::model::Track;

/// Where Ember keeps your stuff.
pub fn data_dir() -> PathBuf {
    if let Some(d) = std::env::var_os("EMBER_DATA") {
        return PathBuf::from(d);
    }
    let root = if cfg!(target_os = "linux") {
        std::env::var_os("XDG_DATA_HOME")
            .map(PathBuf::from)
            .or_else(|| dirs::home_dir().map(|h| h.join(".local").join("share")))
    } else {
        // Roaming AppData on Windows, Application Support on macOS.
        dirs::data_dir()
    };
    root.unwrap_or_else(|| PathBuf::from(".")).join("Ember")
}

/// Downloaded songs: Local AppData on Windows (it doesn't roam), else `Songs/` in the data dir.
pub fn songs_dir() -> PathBuf {
    if cfg!(windows) && std::env::var_os("EMBER_DATA").is_none() {
        if let Some(local) = dirs::data_local_dir() {
            return local.join("Ember").join("Songs");
        }
    }
    data_dir().join("Songs")
}

/// One of Ember's files in the data folder.
pub fn path(name: &str) -> PathBuf {
    data_dir().join(name)
}

/// Read a JSON file, or `default` when it is missing or broken.
pub fn load<T: DeserializeOwned>(path: &Path, default: T) -> T {
    match std::fs::read(path) {
        Ok(bytes) => serde_json::from_slice(&bytes).unwrap_or(default),
        Err(_) => default,
    }
}

/// Write a JSON file atomically: a temp file per thread, then rename, so a crash
/// or two writers never leave a half-written file.
pub fn save<T: Serialize + ?Sized>(path: &Path, data: &T) -> std::io::Result<()> {
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir)?;
    }
    let tmp = path.with_extension(format!(
        "{}.{:?}.tmp",
        std::process::id(),
        std::thread::current().id()
    ).replace(['(', ')'], ""));
    let body = serde_json::to_vec_pretty(data).map_err(std::io::Error::other)?;
    std::fs::write(&tmp, body)?;
    let mut last = None;
    for attempt in 0..5 {
        match std::fs::rename(&tmp, path) {
            Ok(()) => return Ok(()),
            Err(e) => {
                // Windows refuses while an antivirus scan has the file open: wait a moment.
                last = Some(e);
                std::thread::sleep(std::time::Duration::from_millis(50 * (attempt + 1)));
            }
        }
    }
    let _ = std::fs::remove_file(&tmp);
    Err(last.unwrap_or_else(|| std::io::Error::other("rename failed")))
}

/// Where the desktop window was, so it opens the same way next time.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct WindowState {
    pub x: f32,
    pub y: f32,
    pub width: f32,
    pub height: f32,
    #[serde(default)]
    pub maximized: bool,
    #[serde(default)]
    pub fullscreen: bool,
}

fn d_volume() -> i64 { 70 }
fn d_true() -> bool { true }
fn d_cap() -> i64 { 500 }
fn d_theme() -> String { "dark".into() }

/// settings.json. Keys v1 knows keep their names; keys this version doesn't
/// know are kept in `extra` and written back untouched.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Settings {
    #[serde(default = "d_volume")]
    pub volume: i64,
    #[serde(default)]
    pub queue: Vec<Track>,
    #[serde(default = "d_true")]
    pub normalize: bool,
    #[serde(default)]
    pub crossfade: i64,
    #[serde(default = "d_true")]
    pub gapless: bool,
    #[serde(default)]
    pub auto_offline: bool,
    #[serde(default = "d_cap")]
    pub offline_cap_mb: i64,
    #[serde(default = "d_true")]
    pub discord: bool,
    /// "dark" or "glass" (v2 desktop).
    #[serde(default = "d_theme")]
    pub theme: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub window: Option<WindowState>,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

impl Default for Settings {
    fn default() -> Self {
        serde_json::from_str("{}").expect("defaults")
    }
}

impl Settings {
    pub fn load() -> Self {
        load(&path("settings.json"), Settings::default())
    }
    pub fn save(&self) -> std::io::Result<()> {
        save(&path("settings.json"), self)
    }
}

/// playlists.json: name -> tracks, in the order they were saved (newest last).
pub type Playlists = Map<String, Value>;

pub fn load_playlists() -> Vec<(String, Vec<Track>)> {
    let raw: Map<String, Value> = load(&path("playlists.json"), Map::new());
    raw.into_iter()
        .map(|(k, v)| (k, serde_json::from_value::<Vec<Track>>(v).unwrap_or_default()))
        .collect()
}

pub fn save_playlists(pl: &[(String, Vec<Track>)]) -> std::io::Result<()> {
    let mut m = Map::new();
    for (k, v) in pl {
        m.insert(k.clone(), serde_json::to_value(v).unwrap_or(Value::Array(vec![])));
    }
    save(&path("playlists.json"), &m)
}

/// A downloaded song (saved.json: id -> {track, file, added}).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SavedSong {
    pub track: Track,
    pub file: String,
    #[serde(default)]
    pub added: f64,
}

/// saved.json, forgetting songs whose file was deleted outside the app.
pub fn load_saved() -> Vec<(String, SavedSong)> {
    let raw: Map<String, Value> = load(&path("saved.json"), Map::new());
    raw.into_iter()
        .filter_map(|(k, v)| serde_json::from_value::<SavedSong>(v).ok().map(|s| (k, s)))
        .filter(|(_, s)| Path::new(&s.file).is_file())
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn settings_round_trip_keeps_unknown_keys() {
        let s: Settings = serde_json::from_str(r#"{"volume":40,"geometry":"980x600","lastfm":{"a":1}}"#).unwrap();
        assert_eq!(s.volume, 40);
        assert!(s.normalize && s.gapless && s.discord);
        assert_eq!(s.theme, "dark");
        let out = serde_json::to_value(&s).unwrap();
        assert_eq!(out["geometry"], "980x600");
        assert_eq!(out["lastfm"]["a"], 1);
    }

    #[test]
    fn atomic_save_and_load() {
        let dir = tempfile::tempdir().unwrap();
        let p = dir.path().join("x.json");
        save(&p, &serde_json::json!({"a": [1, 2]})).unwrap();
        let v: Value = load(&p, Value::Null);
        assert_eq!(v["a"][1], 2);
        assert_eq!(std::fs::read_dir(dir.path()).unwrap().count(), 1, "no temp files left");
        let missing: Value = load(&dir.path().join("nope.json"), serde_json::json!(5));
        assert_eq!(missing, 5);
    }
}
