//! Learns what you like from what you play, and builds the Daily Mix, New Finds
//! and Trending shelves. A port of v1's taste.py, reading and writing the same
//! `history.json`.
//!
//! Scores decay with a two-week half life; plays add 1, early skips take 0.7
//! off, a heart counts like three plays. Mixes are built once a day and cached.

use std::collections::{HashMap, HashSet};
use std::path::PathBuf;
use std::sync::Arc;

use parking_lot::Mutex;
use rand::{SeedableRng, rngs::StdRng, seq::SliceRandom, seq::IndexedRandom};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::model::{Artist, Track, dedupe};
use crate::source::MusicSource;
use crate::storage;

/// A play counts half as much after two weeks.
pub const HALF_LIFE: f64 = 14.0 * 86400.0;
pub const LIKE_SONG: f64 = 3.0;
pub const LIKE_ARTIST: f64 = 1.5;

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct SongEntry {
    #[serde(default)]
    pub track: Track,
    pub score: f64,
    pub last: f64,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct ArtistEntry {
    #[serde(default)]
    pub name: String,
    pub score: f64,
    pub last: f64,
}

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct Mix {
    #[serde(default)]
    pub date: String,
    #[serde(default)]
    pub tracks: Vec<Track>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub starter: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub region: Option<String>,
}

/// history.json. Unknown keys are kept.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct History {
    #[serde(default)]
    pub songs: indexmap_like::Ordered<SongEntry>,
    #[serde(default)]
    pub artists: indexmap_like::Ordered<ArtistEntry>,
    #[serde(default)]
    pub mixes: Map<String, Value>,
    #[serde(default)]
    pub recent: Vec<Track>,
    #[serde(default)]
    pub liked: Vec<Track>,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

/// serde_json's preserve_order Map keeps insertion order; this wraps it with
/// typed values so the file round-trips in the same order v1 wrote it.
pub mod indexmap_like {
    use serde::{Deserialize, Deserializer, Serialize, Serializer, de::DeserializeOwned};
    use serde_json::{Map, Value};

    #[derive(Debug, Clone)]
    pub struct Ordered<T> {
        pub keys: Vec<String>,
        pub map: std::collections::HashMap<String, T>,
    }

    impl<T> Default for Ordered<T> {
        fn default() -> Self {
            Self { keys: Vec::new(), map: Default::default() }
        }
    }

    impl<T> Ordered<T> {
        pub fn get(&self, k: &str) -> Option<&T> {
            self.map.get(k)
        }
        pub fn get_mut(&mut self, k: &str) -> Option<&mut T> {
            self.map.get_mut(k)
        }
        pub fn contains(&self, k: &str) -> bool {
            self.map.contains_key(k)
        }
        pub fn insert(&mut self, k: String, v: T) {
            if !self.map.contains_key(&k) {
                self.keys.push(k.clone());
            }
            self.map.insert(k, v);
        }
        pub fn iter(&self) -> impl Iterator<Item = (&String, &T)> {
            self.keys.iter().filter_map(|k| self.map.get(k).map(|v| (k, v)))
        }
        pub fn values(&self) -> impl Iterator<Item = &T> {
            self.iter().map(|(_, v)| v)
        }
        pub fn len(&self) -> usize {
            self.map.len()
        }
        pub fn is_empty(&self) -> bool {
            self.map.is_empty()
        }
    }

    impl<T: Serialize> Serialize for Ordered<T> {
        fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
            let mut m = Map::new();
            for (k, v) in self.iter() {
                m.insert(k.clone(), serde_json::to_value(v).map_err(serde::ser::Error::custom)?);
            }
            m.serialize(s)
        }
    }

    impl<'de, T: DeserializeOwned> Deserialize<'de> for Ordered<T> {
        fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
            let m = Map::<String, Value>::deserialize(d)?;
            let mut out = Ordered::default();
            for (k, v) in m {
                // Skip entries v1 wrote in a shape we can't read rather than failing the file.
                if let Ok(t) = serde_json::from_value::<T>(v) {
                    out.insert(k, t);
                }
            }
            Ok(out)
        }
    }
}

fn now() -> f64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

/// Today's local date, "2026-12-16".
pub fn today() -> String {
    chrono::Local::now().format("%Y-%m-%d").to_string()
}

fn seeded(seed: &str) -> StdRng {
    // FNV-1a: stable across runs and platforms, so a day's mix stays the same.
    let mut h: u64 = 0xcbf29ce484222325;
    for b in seed.bytes() {
        h ^= b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    StdRng::seed_from_u64(h)
}

fn decayed(score: f64, last: f64, now: f64) -> f64 {
    score * 0.5f64.powf((now - last) / HALF_LIFE)
}

fn small(t: &Track) -> Track {
    t.clone()
}

/// Your taste, backed by history.json.
pub struct Taste {
    pub source: Arc<dyn MusicSource>,
    h: Mutex<History>,
    file: Option<PathBuf>,
}

impl Taste {
    /// Load history.json from the data folder.
    pub fn load(source: Arc<dyn MusicSource>) -> Self {
        let file = storage::path("history.json");
        let h = storage::load(&file, History::default());
        Self { source, h: Mutex::new(h), file: Some(file) }
    }

    /// An in-memory taste (tests, previews). Never touches disk.
    pub fn in_memory(source: Arc<dyn MusicSource>, h: History) -> Self {
        Self { source, h: Mutex::new(h), file: None }
    }

    pub fn snapshot(&self) -> History {
        self.h.lock().clone()
    }

    fn save(&self, h: &History) {
        if let Some(f) = &self.file {
            let _ = storage::save(f, h);
        }
    }

    fn bump_song(h: &mut History, key: &str, amount: f64, track: Option<Track>) {
        let t = now();
        if let Some(e) = h.songs.get_mut(key) {
            e.score = decayed(e.score, e.last, t) + amount;
            e.last = t;
            if let Some(tr) = track {
                e.track = tr;
            }
        } else if amount > 0.0 {
            h.songs.insert(key.to_string(), SongEntry { track: track.unwrap_or_default(), score: amount, last: t });
        }
    }

    fn bump_artist(h: &mut History, key: &str, amount: f64, name: Option<String>) {
        let t = now();
        if let Some(e) = h.artists.get_mut(key) {
            e.score = decayed(e.score, e.last, t) + amount;
            e.last = t;
            if let Some(n) = name {
                e.name = n;
            }
        } else if amount > 0.0 {
            h.artists.insert(key.to_string(), ArtistEntry { name: name.unwrap_or_default(), score: amount, last: t });
        }
    }

    fn first_name(artist: &str) -> String {
        artist.split(',').next().unwrap_or("").to_string()
    }

    // ---------- learning ----------

    /// A song played for a while (past 30 s): you probably like it.
    pub fn played(&self, t: &Track) {
        if t.id.is_empty() {
            return;
        }
        let mut h = self.h.lock();
        let track = small(t);
        Self::bump_song(&mut h, &t.id, 1.0, Some(track.clone()));
        if !t.artist_id.is_empty() {
            Self::bump_artist(&mut h, &t.artist_id, 1.0, Some(Self::first_name(&t.artist)));
        }
        let mut recent: Vec<Track> = h.recent.iter().filter(|r| r.id != track.id).cloned().collect();
        recent.insert(0, track);
        recent.truncate(50);
        h.recent = recent;
        self.save(&h);
    }

    /// Skipped in the first few seconds: probably not your thing.
    pub fn skipped(&self, t: &Track) {
        let mut h = self.h.lock();
        Self::bump_song(&mut h, &t.id, -0.7, None);
        if !t.artist_id.is_empty() {
            Self::bump_artist(&mut h, &t.artist_id, -0.3, None);
        }
        self.save(&h);
    }

    // ---------- likes ----------

    pub fn liked(&self) -> Vec<Track> {
        self.h.lock().liked.clone()
    }

    pub fn is_liked(&self, id: &str) -> bool {
        self.h.lock().liked.iter().any(|t| t.id == id)
    }

    /// A heart counts like a few plays: the song and its artist show up more in mixes.
    pub fn like(&self, t: &Track) -> bool {
        let mut h = self.h.lock();
        if t.id.is_empty() || h.liked.iter().any(|x| x.id == t.id) {
            return false;
        }
        let track = small(t);
        h.liked.insert(0, track.clone());
        Self::bump_song(&mut h, &t.id, LIKE_SONG, Some(track));
        if !t.artist_id.is_empty() {
            Self::bump_artist(&mut h, &t.artist_id, LIKE_ARTIST, Some(Self::first_name(&t.artist)));
        }
        self.save(&h);
        true
    }

    /// Takes the heart's boost back off again.
    pub fn unlike(&self, id: &str) -> bool {
        let mut h = self.h.lock();
        let Some(hit) = h.liked.iter().find(|t| t.id == id).cloned() else { return false };
        h.liked.retain(|t| t.id != id);
        if h.songs.contains(id) {
            Self::bump_song(&mut h, id, -LIKE_SONG, None);
        }
        if !hit.artist_id.is_empty() && h.artists.contains(&hit.artist_id) {
            Self::bump_artist(&mut h, &hit.artist_id, -LIKE_ARTIST, None);
        }
        self.save(&h);
        true
    }

    /// Returns true if the song is liked afterwards.
    pub fn toggle_like(&self, t: &Track) -> bool {
        if self.is_liked(&t.id) {
            self.unlike(&t.id);
            false
        } else {
            self.like(t);
            true
        }
    }

    fn top_songs(h: &History, n: usize) -> Vec<(String, SongEntry)> {
        let t = now();
        let mut v: Vec<(String, SongEntry, f64)> = h
            .songs
            .iter()
            .map(|(k, e)| (k.clone(), e.clone(), decayed(e.score, e.last, t)))
            .collect();
        v.sort_by(|a, b| b.2.partial_cmp(&a.2).unwrap_or(std::cmp::Ordering::Equal));
        v.into_iter().filter(|x| x.2 > 0.2).take(n).map(|x| (x.0, x.1)).collect()
    }

    fn top_artist_ids(h: &History, n: usize) -> Vec<(String, ArtistEntry)> {
        let t = now();
        let mut v: Vec<(String, ArtistEntry, f64)> = h
            .artists
            .iter()
            .map(|(k, e)| (k.clone(), e.clone(), decayed(e.score, e.last, t)))
            .collect();
        v.sort_by(|a, b| b.2.partial_cmp(&a.2).unwrap_or(std::cmp::Ordering::Equal));
        v.into_iter().filter(|x| x.2 > 0.2).take(n).map(|x| (x.0, x.1)).collect()
    }

    pub fn has_history(&self) -> bool {
        let h = self.h.lock();
        !Self::top_songs(&h, 1).is_empty() || !h.liked.is_empty()
    }

    // ---------- home sections ----------

    /// The last songs you played, newest first, each once.
    pub fn recent(&self, n: usize) -> Vec<Track> {
        self.h.lock().recent.iter().take(n).cloned().collect()
    }

    /// The song you played most recently, or None.
    pub fn last_played(&self) -> Option<Track> {
        let h = self.h.lock();
        h.songs
            .values()
            .filter(|v| !v.track.id.is_empty())
            .max_by(|a, b| a.last.partial_cmp(&b.last).unwrap_or(std::cmp::Ordering::Equal))
            .map(|v| v.track.clone())
    }

    /// "On repeat": your most played songs right now.
    pub fn on_repeat(&self, n: usize) -> Vec<Track> {
        let h = self.h.lock();
        Self::top_songs(&h, n).into_iter().map(|(_, e)| e.track).filter(|t| !t.id.is_empty()).collect()
    }

    /// Your most played artists, with the cover of their most played song.
    pub fn top_artists(&self, n: usize) -> Vec<Artist> {
        let h = self.h.lock();
        let t = now();
        Self::top_artist_ids(&h, n)
            .into_iter()
            .map(|(aid, v)| {
                let best = h
                    .songs
                    .values()
                    .filter(|s| s.track.artist_id == aid)
                    .max_by(|a, b| {
                        decayed(a.score, a.last, t)
                            .partial_cmp(&decayed(b.score, b.last, t))
                            .unwrap_or(std::cmp::Ordering::Equal)
                    });
                Artist {
                    id: aid,
                    name: if v.name.is_empty() { "Unknown".into() } else { v.name },
                    thumb: best.map(|b| b.track.thumb.clone()).unwrap_or_default(),
                }
            })
            .collect()
    }

    /// Your most played songs by each artist, artist by artist in the order
    /// given: what Play all on the top artists shelf plays.
    pub fn artists_songs(&self, artists: &[Artist], per: usize) -> Vec<Track> {
        let h = self.h.lock();
        let t = now();
        let mut out = Vec::new();
        let mut seen = HashSet::new();
        for a in artists {
            let mut mine: Vec<&SongEntry> = h.songs.values().filter(|s| s.track.artist_id == a.id).collect();
            mine.sort_by(|x, y| {
                decayed(y.score, y.last, t)
                    .partial_cmp(&decayed(x.score, x.last, t))
                    .unwrap_or(std::cmp::Ordering::Equal)
            });
            for s in mine.into_iter().take(per) {
                if !s.track.id.is_empty() && seen.insert(s.track.id.clone()) {
                    out.push(s.track.clone());
                }
            }
        }
        out
    }

    // ---------- mixes ----------

    fn mix(&self, name: &str) -> Option<Mix> {
        let h = self.h.lock();
        h.mixes.get(name).and_then(|v| serde_json::from_value(v.clone()).ok())
    }

    fn cached(&self, name: &str) -> Option<Vec<Track>> {
        let m = self.mix(name)?;
        if m.date != today() || m.tracks.is_empty() {
            return None;
        }
        if m.starter == Some(true) && m.region.as_deref() != Some("GB") {
            return None; // older starter mix from the India charts
        }
        if m.starter == Some(true) && self.has_history() {
            return None; // you've played stuff since, make a real one
        }
        Some(m.tracks)
    }

    fn store(&self, name: &str, tracks: Vec<Track>) -> Vec<Track> {
        if !tracks.is_empty() {
            let starter = !self.has_history();
            let mut h = self.h.lock();
            let m = Mix { date: today(), tracks: tracks.clone(), starter: Some(starter), region: Some("GB".into()) };
            h.mixes.insert(name.into(), serde_json::to_value(m).unwrap_or(Value::Null));
            self.save(&h);
        }
        tracks
    }

    /// Forget today's Daily Mix and New Finds so the next build is fresh (Refresh).
    pub fn drop_mixes(&self) {
        let mut h = self.h.lock();
        h.mixes.remove("daily");
        h.mixes.remove("new");
    }

    /// Songs like the ones you play most, plus a few of your favourites.
    pub fn daily_mix(&self, size: usize) -> Vec<Track> {
        if let Some(hit) = self.cached("daily") {
            return hit;
        }
        let mut rnd = seeded(&today());
        if !self.has_history() {
            let t = self.trending_start(&mut rnd, size);
            return self.store("daily", t);
        }
        let (seeds, artists, favs, liked) = {
            let h = self.h.lock();
            (
                Self::top_songs(&h, 6),
                Self::top_artist_ids(&h, 3),
                Self::top_songs(&h, 20).into_iter().map(|(_, v)| v.track).collect::<Vec<_>>(),
                h.liked.iter().take(40).cloned().collect::<Vec<_>>(),
            )
        };
        let mut pool = Vec::new();
        let picked: Vec<_> = seeds.choose_multiple(&mut rnd, seeds.len().min(3)).cloned().collect();
        for (sid, _) in picked {
            if let Ok(r) = self.source.radio(&sid, 20) {
                pool.extend(r.into_iter().skip(1));
            }
        }
        for (aid, _) in artists {
            if let Ok((songs, _)) = self.source.artist(&aid) {
                pool.extend(songs.into_iter().take(5));
            }
        }
        pool.extend(favs.choose_multiple(&mut rnd, favs.len().min(5)).cloned());
        pool.extend(liked.choose_multiple(&mut rnd, liked.len().min(4)).cloned());
        pool.shuffle(&mut rnd);
        let mut out = dedupe(pool, &[]);
        out.truncate(size);
        self.store("daily", out)
    }

    /// Artists close to your favourites that you haven't played yet.
    pub fn new_finds(&self, size: usize) -> Vec<Track> {
        if let Some(hit) = self.cached("new") {
            return hit;
        }
        let mut rnd = seeded(&(today() + "new"));
        if !self.has_history() {
            let t = self.trending_start(&mut rnd, size);
            return self.store("new", t);
        }
        let (known, names, heard, tops) = {
            let h = self.h.lock();
            let known: HashSet<String> = h.artists.iter().map(|(k, _)| k.clone()).collect();
            let names: HashSet<String> = h.artists.values().map(|v| v.name.clone()).filter(|n| !n.is_empty()).collect();
            let heard: HashSet<String> = h.songs.iter().map(|(k, _)| k.clone()).collect();
            (known, names, heard, Self::top_artist_ids(&h, 4))
        };
        let mut fresh: Vec<String> = Vec::new();
        for (aid, _) in tops {
            if let Ok((_, related)) = self.source.artist(&aid) {
                for (rid, _) in related {
                    if !known.contains(&rid) && !fresh.contains(&rid) {
                        fresh.push(rid);
                    }
                }
            }
        }
        fresh.shuffle(&mut rnd);
        let mut pool = Vec::new();
        for aid in fresh.into_iter().take(8) {
            if let Ok((songs, _)) = self.source.artist(&aid) {
                let ok: Vec<Track> = songs
                    .into_iter()
                    .filter(|s| !heard.contains(&s.id) && !names.iter().any(|n| s.artist.contains(n.as_str())))
                    .take(3)
                    .collect();
                pool.extend(ok);
            }
        }
        pool.shuffle(&mut rnd);
        let mut out = dedupe(pool, &[]);
        out.truncate(size);
        self.store("new", out)
    }

    /// What's charting in India today: a few top songs from each trending artist.
    pub fn trending_india(&self, artists: usize, per_artist: usize) -> Vec<Track> {
        if let Some(m) = self.mix("trend_in") {
            if m.date == today() && !m.tracks.is_empty() {
                return m.tracks;
            }
        }
        let mut rnd = seeded(&(today() + "trend_in"));
        let mut pool = Vec::new();
        for aid in self.source.trending_artists("IN").unwrap_or_default().into_iter().take(artists) {
            if let Ok((songs, _)) = self.source.artist(&aid) {
                pool.extend(songs.into_iter().take(per_artist));
            }
        }
        pool.shuffle(&mut rnd);
        let tracks = dedupe(pool, &[]);
        if !tracks.is_empty() {
            let mut h = self.h.lock();
            let m = Mix { date: today(), tracks: tracks.clone(), starter: None, region: None };
            h.mixes.insert("trend_in".into(), serde_json::to_value(m).unwrap_or(Value::Null));
            self.save(&h);
        }
        tracks
    }

    /// No history yet: start from what's popular worldwide in English (UK charts).
    fn trending_start(&self, rnd: &mut StdRng, size: usize) -> Vec<Track> {
        let mut pool = Vec::new();
        for aid in self.source.trending_artists("GB").unwrap_or_default().into_iter().take(8) {
            if let Ok((songs, _)) = self.source.artist(&aid) {
                pool.extend(songs.into_iter().take(4));
            }
        }
        pool.shuffle(rnd);
        let mut out = dedupe(pool, &[]);
        out.truncate(size);
        out
    }

    /// Scores for tests and debugging: id -> decayed score.
    pub fn song_scores(&self) -> HashMap<String, f64> {
        let h = self.h.lock();
        let t = now();
        h.songs.iter().map(|(k, e)| (k.clone(), decayed(e.score, e.last, t))).collect()
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::source::Result;

    /// A fake catalogue: artist "A{n}" has songs "A{n}s{k}" and links to the next artists.
    pub struct Fake;

    pub fn tr(id: &str, artist: &str, aid: &str) -> Track {
        Track { id: id.into(), title: format!("Song {id}"), artist: artist.into(), duration: "3:00".into(),
                thumb: format!("https://i.ytimg.com/vi/{id}/default.jpg"), artist_id: aid.into() }
    }

    impl MusicSource for Fake {
        fn search(&self, q: &str, _: usize) -> Result<Vec<Track>> {
            Ok(vec![tr(&format!("q-{}", q.len()), "Searcher", "UCs")])
        }
        fn radio(&self, id: &str, limit: usize) -> Result<Vec<Track>> {
            let mut v = vec![tr(id, "Seed", "UCseed")];
            v.extend((0..limit).map(|i| tr(&format!("{id}-r{i}"), "Radio Artist", "UCradio")));
            Ok(v)
        }
        fn artist(&self, aid: &str) -> Result<(Vec<Track>, Vec<(String, String)>)> {
            let songs = (0..6).map(|i| tr(&format!("{aid}s{i}"), &format!("Name {aid}"), aid)).collect();
            Ok((songs, vec![(format!("{aid}x"), format!("Rel {aid}"))]))
        }
        fn trending_artists(&self, c: &str) -> Result<Vec<String>> {
            Ok((0..10).map(|i| format!("UC{c}{i}")).collect())
        }
        fn song(&self, id: &str) -> Result<Track> {
            Ok(tr(id, "Single", "UCsingle"))
        }
    }

    pub fn taste() -> Taste {
        Taste::in_memory(Arc::new(Fake), History::default())
    }

    #[test]
    fn plays_skips_and_recent() {
        let t = taste();
        assert!(!t.has_history());
        let a = tr("a", "Lil Peep, Other", "UCpeep");
        t.played(&a);
        t.played(&tr("b", "B", "UCb"));
        t.played(&a);
        assert!(t.has_history());
        assert_eq!(t.recent(10).iter().map(|x| x.id.as_str()).collect::<Vec<_>>(), vec!["a", "b"]);
        assert_eq!(t.last_played().unwrap().id, "a");
        let s = t.song_scores();
        assert!((s["a"] - 2.0).abs() < 0.01);
        t.skipped(&a);
        assert!((t.song_scores()["a"] - 1.3).abs() < 0.01);
        assert_eq!(t.snapshot().artists.get("UCpeep").unwrap().name, "Lil Peep");
        // a skip never creates an entry
        t.skipped(&tr("z", "Z", ""));
        assert!(!t.song_scores().contains_key("z"));
    }

    #[test]
    fn likes_boost_and_undo() {
        let t = taste();
        let a = tr("a", "A", "UCa");
        assert!(t.toggle_like(&a));
        assert!(t.is_liked("a"));
        assert!((t.song_scores()["a"] - LIKE_SONG).abs() < 0.01);
        assert!(!t.like(&a), "liking twice does nothing");
        assert!(!t.toggle_like(&a));
        assert!(t.liked().is_empty());
        assert!(t.song_scores()["a"].abs() < 0.01);
    }

    #[test]
    fn decay_halves_after_two_weeks() {
        let old = now() - HALF_LIFE;
        assert!((decayed(4.0, old, now()) - 2.0).abs() < 0.01);
    }

    #[test]
    fn top_artists_and_play_all() {
        let t = taste();
        for i in 0..3 {
            t.played(&tr(&format!("x{i}"), "X", "UCx"));
        }
        t.played(&tr("x0", "X", "UCx"));
        t.played(&tr("y0", "Y", "UCy"));
        let arts = t.top_artists(8);
        assert_eq!(arts[0].id, "UCx");
        assert_eq!(arts[0].thumb, "https://i.ytimg.com/vi/x0/default.jpg", "cover of their most played song");
        let all = t.artists_songs(&arts, 5);
        assert_eq!(all[0].id, "x0", "most played first");
        assert_eq!(all.len(), 4);
        assert_eq!(all.last().unwrap().id, "y0", "artist by artist");
    }

    #[test]
    fn on_repeat_orders_by_score() {
        let t = taste();
        t.played(&tr("a", "A", ""));
        for _ in 0..3 {
            t.played(&tr("b", "B", ""));
        }
        let r = t.on_repeat(20);
        assert_eq!(r[0].id, "b");
        assert_eq!(r.len(), 2);
    }

    #[test]
    fn daily_mix_with_and_without_history() {
        let t = taste();
        let starter = t.daily_mix(30);
        assert!(!starter.is_empty());
        assert!(starter.iter().all(|s| s.artist_id.starts_with("UCGB")), "starter uses UK charts");
        // cached for today
        assert_eq!(t.daily_mix(30), starter);
        // after playing something, the starter mix is replaced by a real one
        t.played(&tr("seed1", "S", "UCs1"));
        let real = t.daily_mix(30);
        assert!(real.iter().any(|s| s.id.starts_with("seed1-r")), "radio from your songs");
        assert!(real.len() <= 30);
        let ids: HashSet<_> = real.iter().map(|s| &s.id).collect();
        assert_eq!(ids.len(), real.len(), "no duplicates");
    }

    #[test]
    fn new_finds_skips_known_artists() {
        let t = taste();
        t.played(&tr("k", "Known", "UCk"));
        let finds = t.new_finds(25);
        assert!(!finds.is_empty());
        assert!(finds.iter().all(|s| s.artist_id == "UCkx"), "only the related artist");
        assert!(finds.len() <= 3);
    }

    #[test]
    fn trending_india_uses_in_chart() {
        let t = taste();
        let tr_ = t.trending_india(6, 3);
        assert_eq!(tr_.len(), 18);
        assert!(tr_.iter().all(|s| s.artist_id.starts_with("UCIN")));
    }

    #[test]
    fn history_file_round_trips_v1_shape() {
        let v1 = r#"{"songs":{"a":{"track":{"id":"a","title":"T","artist":"A","duration":"3:00","thumb":"","artist_id":"UCa"},"score":2.0,"last":1.0}},
                    "artists":{"UCa":{"name":"A","score":1.0,"last":1.0}},"mixes":{"daily":{"date":"2020-01-01","tracks":[]}},
                    "recent":[],"liked":[],"custom":true}"#;
        let h: History = serde_json::from_str(v1).unwrap();
        assert_eq!(h.songs.len(), 1);
        let out = serde_json::to_value(&h).unwrap();
        assert_eq!(out["custom"], true);
        assert_eq!(out["songs"]["a"]["score"], 2.0);
    }
}
