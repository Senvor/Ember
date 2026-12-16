//! Senvor's Picks: the hand-picked shelf, read live from `picks.json` on the
//! repo's main branch (edit it there and every copy of Ember sees the new list,
//! no release needed). The copy in the repo at build time is the offline
//! fallback. Ember only ever reads this file.

use serde::Deserialize;

use crate::model::{Track, dedupe};
use crate::source::{MusicSource, Result};

pub const PICKS_URL: &str = "https://raw.githubusercontent.com/Senvor/Ember/main/picks.json";
/// The picks.json that was in the repo when this build was made.
pub const BUNDLED: &str = include_str!("../../../../picks.json");

#[derive(Debug, Clone, Deserialize)]
pub struct PicksFile {
    #[serde(default)]
    pub title: String,
    #[serde(default)]
    pub subtitle: String,
    #[serde(default)]
    pub songs: Vec<serde_json::Value>,
}

/// One entry: {"id": videoId, "t": "artist - title"} or {"q": "search words"}.
#[derive(Debug, Clone, PartialEq)]
pub enum Entry {
    Id { id: String, hint: String },
    Query(String),
}

impl PicksFile {
    pub fn parse(raw: &str) -> Result<Self> {
        Ok(serde_json::from_str(raw)?)
    }

    pub fn entries(&self) -> Vec<Entry> {
        self.songs
            .iter()
            .filter_map(|e| {
                let o = e.as_object()?;
                if let Some(id) = o.get("id").and_then(|v| v.as_str()).filter(|s| !s.is_empty()) {
                    let hint = o.get("t").and_then(|v| v.as_str()).unwrap_or("").to_string();
                    return Some(Entry::Id { id: id.into(), hint });
                }
                o.get("q").and_then(|v| v.as_str()).filter(|s| !s.trim().is_empty()).map(|q| Entry::Query(q.into()))
            })
            .collect()
    }

    pub fn title(&self) -> String {
        if self.title.is_empty() { "Senvor's Picks".into() } else { self.title.clone() }
    }
    pub fn subtitle(&self) -> String {
        if self.subtitle.is_empty() { "Hand-picked by Senvor".into() } else { self.subtitle.clone() }
    }
}

/// Today's picks.json from the repo, or the bundled copy when offline.
pub fn fetch() -> PicksFile {
    let live = reqwest::blocking::Client::builder()
        .user_agent("Ember")
        .timeout(std::time::Duration::from_secs(8))
        .build()
        .ok()
        .and_then(|c| c.get(PICKS_URL).send().ok())
        .and_then(|r| r.error_for_status().ok())
        .and_then(|r| r.text().ok())
        .and_then(|t| PicksFile::parse(&t).ok());
    live.unwrap_or_else(|| PicksFile::parse(BUNDLED).expect("bundled picks.json is valid"))
}

fn resolve(src: &dyn MusicSource, e: &Entry) -> Option<Track> {
    match e {
        Entry::Id { id, hint } => match src.song(id) {
            Ok(t) if !t.id.is_empty() => Some(t),
            _ if !hint.is_empty() => src.search(hint, 5).ok()?.into_iter().find(|t| &t.id == id).or_else(|| {
                // The id didn't resolve: keep the entry with what the file says.
                let (artist, title) = hint.split_once(" - ").unwrap_or(("", hint));
                Some(Track { id: id.clone(), title: title.into(), artist: artist.into(), ..Default::default() })
            }),
            _ => None,
        },
        Entry::Query(q) => src.search(q, 5).ok()?.into_iter().next(),
    }
}

/// Resolved picks are kept for a day (per version of picks.json), so Home
/// shows them at once on the next launch.
pub fn resolve_cached(src: &dyn MusicSource, file: &PicksFile) -> Vec<Track> {
    let key = format!("{:x}", md5::compute(serde_json::to_vec(&file.songs).unwrap_or_default()));
    let path = crate::storage::path("picks_cache.json");
    let cached: serde_json::Value = crate::storage::load(&path, serde_json::Value::Null);
    if cached["key"] == key.as_str() && cached["date"] == crate::taste::today().as_str() {
        if let Ok(t) = serde_json::from_value::<Vec<Track>>(cached["tracks"].clone()) {
            if !t.is_empty() {
                return t;
            }
        }
    }
    let tracks = resolve_all(src, file);
    if tracks.len() * 2 >= file.entries().len() {
        let _ = crate::storage::save(&path, &serde_json::json!({"key": key, "date": crate::taste::today(), "tracks": tracks}));
    }
    tracks
}

/// Resolve every entry, a few at a time, keeping picks.json's order.
pub fn resolve_all(src: &dyn MusicSource, file: &PicksFile) -> Vec<Track> {
    let entries = file.entries();
    let mut found: Vec<Option<Track>> = vec![None; entries.len()];
    let workers = 8.min(entries.len().max(1));
    std::thread::scope(|s| {
        let chunks: Vec<Vec<(usize, &Entry)>> = (0..workers)
            .map(|w| entries.iter().enumerate().filter(|(i, _)| i % workers == w).collect())
            .collect();
        let handles: Vec<_> = chunks
            .into_iter()
            .map(|chunk| s.spawn(move || chunk.into_iter().map(|(i, e)| (i, resolve(src, e))).collect::<Vec<_>>()))
            .collect();
        for h in handles {
            if let Ok(v) = h.join() {
                for (i, t) in v {
                    found[i] = t;
                }
            }
        }
    });
    dedupe(found.into_iter().flatten(), &[])
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::taste::tests::Fake;

    #[test]
    fn bundled_file_parses_with_both_entry_kinds() {
        let f = PicksFile::parse(BUNDLED).unwrap();
        let e = f.entries();
        assert!(e.len() >= 10, "picks.json has entries");
        assert!(e.iter().any(|x| matches!(x, Entry::Id { .. })));
        assert!(e.iter().any(|x| matches!(x, Entry::Query(_))));
        assert_eq!(f.title(), "Senvor's Picks");
    }

    #[test]
    fn resolves_in_order() {
        let f = PicksFile::parse(r#"{"title":"T","songs":[{"id":"aaa","t":"X - Y"},{"q":"hello"},{"bad":1},{"id":"aaa"}]}"#).unwrap();
        let out = resolve_all(&Fake, &f);
        assert_eq!(out.iter().map(|t| t.id.as_str()).collect::<Vec<_>>(), vec!["aaa", "q-5"]);
        assert_eq!(f.subtitle(), "Hand-picked by Senvor");
    }
}
