//! The Home screen's shelves, in Android's order:
//! Because you played, Senvor's Picks, Your top artists, New Finds,
//! Recently played, Trending in India, On repeat. Plus the Daily Mix card.
//!
//! Each shelf builds on its own (the UI loads them in parallel and shows each
//! one as soon as it is ready). An empty shelf is hidden.

use std::sync::Arc;

use rand::{SeedableRng, seq::SliceRandom};

use crate::model::{Artist, Track};
use crate::picks;
use crate::source::MusicSource;
use crate::taste::Taste;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum ShelfKey {
    Daily,
    Because,
    Picks,
    Artists,
    Finds,
    Recent,
    Trending,
    Repeat,
}

impl ShelfKey {
    /// The seven shelves, top to bottom (Daily Mix is the card above them).
    pub const SHELVES: [ShelfKey; 7] = [
        ShelfKey::Because,
        ShelfKey::Picks,
        ShelfKey::Artists,
        ShelfKey::Finds,
        ShelfKey::Recent,
        ShelfKey::Trending,
        ShelfKey::Repeat,
    ];

    pub fn id(self) -> &'static str {
        match self {
            ShelfKey::Daily => "daily",
            ShelfKey::Because => "because",
            ShelfKey::Picks => "picks",
            ShelfKey::Artists => "artists",
            ShelfKey::Finds => "finds",
            ShelfKey::Recent => "recent",
            ShelfKey::Trending => "trending",
            ShelfKey::Repeat => "repeat",
        }
    }

    /// Default title and subtitle (Because you played and Picks fill theirs in).
    pub fn labels(self) -> (&'static str, &'static str) {
        match self {
            ShelfKey::Daily => ("Daily Mix", "Made for today"),
            ShelfKey::Because => ("Because you played", ""),
            ShelfKey::Picks => ("Senvor's Picks", "Hand-picked by Senvor"),
            ShelfKey::Artists => ("Your top artists", "From what you play most"),
            ShelfKey::Finds => ("New Finds", "Fresh artists for you"),
            ShelfKey::Recent => ("Recently played", "Jump back in"),
            ShelfKey::Trending => ("Trending in India", "What everyone is playing"),
            ShelfKey::Repeat => ("On repeat", "Your most played"),
        }
    }
}

#[derive(Debug, Clone)]
pub struct Shelf {
    pub key: ShelfKey,
    pub title: String,
    pub sub: String,
    pub tracks: Vec<Track>,
    /// Only for Your top artists.
    pub artists: Vec<Artist>,
    /// What Play all plays: the tracks, or for top artists their most played songs.
    pub play_all: Vec<Track>,
}

impl Shelf {
    pub fn is_empty(&self) -> bool {
        self.tracks.is_empty() && self.artists.is_empty()
    }
}

/// Builds shelves from your taste and YouTube Music.
pub struct Home {
    pub taste: Arc<Taste>,
    pub source: Arc<dyn MusicSource>,
    /// Where Senvor's Picks come from (tests swap in a fixed file).
    pub picks: Box<dyn Fn() -> picks::PicksFile + Send + Sync>,
    /// Keep resolved picks on disk for the day (off in tests).
    pub cache_picks: bool,
}

impl Home {
    pub fn new(taste: Arc<Taste>, source: Arc<dyn MusicSource>) -> Self {
        Self { taste, source, picks: Box::new(picks::fetch), cache_picks: true }
    }

    /// Songs by the track's artist and the artists YouTube Music links to them.
    pub fn similar_to(&self, t: &Track) -> Vec<Track> {
        if t.artist_id.is_empty() {
            return self.source.search(&t.primary_artist(), 20).unwrap_or_default();
        }
        let Ok((songs, related)) = self.source.artist(&t.artist_id) else { return vec![] };
        let mut pool: Vec<Track> = songs.into_iter().take(6).collect();
        for (rid, _) in related.into_iter().take(4) {
            if let Ok((s, _)) = self.source.artist(&rid) {
                pool.extend(s.into_iter().take(4));
            }
        }
        // interleave a little so it isn't one artist after another
        let mut rnd = rand::rngs::StdRng::seed_from_u64(t.id.bytes().map(u64::from).sum());
        pool.shuffle(&mut rnd);
        crate::model::dedupe(pool, &[t.id.clone()])
    }

    /// Build one shelf. Blocking (network): call it from a worker thread.
    pub fn shelf(&self, key: ShelfKey) -> Shelf {
        let (title, sub) = key.labels();
        let mut s = Shelf { key, title: title.into(), sub: sub.into(), tracks: vec![], artists: vec![], play_all: vec![] };
        match key {
            ShelfKey::Daily => s.tracks = self.taste.daily_mix(30),
            ShelfKey::Because => {
                if let Some(last) = self.taste.last_played() {
                    s.title = format!("Because you played {}", last.title);
                    let mut r = self.source.radio(&last.id, 25).unwrap_or_default();
                    if r.len() < 5 {
                        // YouTube sometimes refuses radio (rate limits): build a
                        // similar list from the artist and the artists linked to them.
                        r.extend(self.similar_to(&last));
                    }
                    // the radio starts with the song itself
                    r.retain(|t| t.id != last.id);
                    s.tracks = r;
                }
            }
            ShelfKey::Picks => {
                let f = (self.picks)();
                s.title = f.title();
                s.sub = f.subtitle();
                s.tracks = if self.cache_picks { picks::resolve_cached(self.source.as_ref(), &f) } else { picks::resolve_all(self.source.as_ref(), &f) };
            }
            ShelfKey::Artists => {
                s.artists = self.taste.top_artists(8);
                s.play_all = self.taste.artists_songs(&s.artists, 5);
            }
            ShelfKey::Finds => s.tracks = self.taste.new_finds(25),
            ShelfKey::Recent => s.tracks = self.taste.recent(20),
            ShelfKey::Trending => s.tracks = self.taste.trending_india(6, 3),
            ShelfKey::Repeat => s.tracks = self.taste.on_repeat(20),
        }
        if key != ShelfKey::Artists {
            s.play_all = s.tracks.clone();
        }
        s
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::taste::tests::{Fake, taste, tr};

    fn home() -> Home {
        let t = Arc::new(taste());
        let mut h = Home::new(t, Arc::new(Fake));
        h.cache_picks = false;
        h.picks = Box::new(|| picks::PicksFile::parse(r#"{"title":"Senvor's Picks","subtitle":"","songs":[{"id":"p1"},{"q":"abc"}]}"#).unwrap());
        h
    }

    #[test]
    fn empty_history_hides_personal_shelves() {
        let h = home();
        assert!(h.shelf(ShelfKey::Because).is_empty());
        assert!(h.shelf(ShelfKey::Artists).is_empty());
        assert!(h.shelf(ShelfKey::Recent).is_empty());
        assert!(h.shelf(ShelfKey::Repeat).is_empty());
        assert!(!h.shelf(ShelfKey::Picks).is_empty());
        assert!(!h.shelf(ShelfKey::Trending).is_empty());
        assert!(!h.shelf(ShelfKey::Daily).is_empty(), "starter mix from the charts");
    }

    #[test]
    fn all_seven_shelves_with_history() {
        let h = home();
        h.taste.played(&tr("a1", "Artist A", "UCa"));
        h.taste.played(&tr("a2", "Artist A", "UCa"));
        h.taste.played(&tr("a1", "Artist A", "UCa"));
        h.taste.played(&tr("b1", "Artist B", "UCb"));
        for key in ShelfKey::SHELVES {
            let s = h.shelf(key);
            assert!(!s.is_empty(), "{key:?} is empty");
            assert!(!s.play_all.is_empty(), "{key:?} has nothing to Play all");
        }
        let because = h.shelf(ShelfKey::Because);
        assert_eq!(because.title, "Because you played Song b1");
        assert!(because.tracks.iter().all(|t| t.id != "b1"), "the seed song is dropped");
        let picks = h.shelf(ShelfKey::Picks);
        assert_eq!(picks.sub, "Hand-picked by Senvor");
        assert_eq!(picks.tracks[0].id, "p1");
        let arts = h.shelf(ShelfKey::Artists);
        assert_eq!(arts.artists[0].id, "UCa");
        // Play all on top artists plays those artists' most-played songs, artist by artist
        assert_eq!(arts.play_all.iter().map(|t| t.id.as_str()).collect::<Vec<_>>(), vec!["a1", "a2", "b1"]);
        assert_eq!(h.shelf(ShelfKey::Recent).tracks[0].id, "b1");
    }

    struct NoRadio;
    impl MusicSource for NoRadio {
        fn search(&self, q: &str, l: usize) -> crate::source::Result<Vec<Track>> { Fake.search(q, l) }
        fn radio(&self, _: &str, _: usize) -> crate::source::Result<Vec<Track>> { anyhow::bail!("403") }
        fn artist(&self, a: &str) -> crate::source::Result<(Vec<Track>, Vec<(String, String)>)> { Fake.artist(a) }
        fn trending_artists(&self, c: &str) -> crate::source::Result<Vec<String>> { Fake.trending_artists(c) }
        fn song(&self, id: &str) -> crate::source::Result<Track> { Fake.song(id) }
    }

    #[test]
    fn because_you_played_survives_a_radio_refusal() {
        let t = Arc::new(Taste::in_memory(Arc::new(NoRadio), Default::default()));
        t.played(&tr("seed", "Seed Artist", "UCseed"));
        let mut h = Home::new(t, Arc::new(NoRadio));
        h.cache_picks = false;
        let s = h.shelf(ShelfKey::Because);
        assert!(s.tracks.len() >= 5, "fallback filled the shelf");
        assert!(s.tracks.iter().all(|x| x.id != "seed"));
        assert!(s.tracks.iter().any(|x| x.artist_id == "UCseedx"), "includes related artists");
    }

    #[test]
    fn shelf_order_matches_android() {
        let ids: Vec<_> = ShelfKey::SHELVES.iter().map(|k| k.id()).collect();
        assert_eq!(ids, vec!["because", "picks", "artists", "finds", "recent", "trending", "repeat"]);
    }
}
