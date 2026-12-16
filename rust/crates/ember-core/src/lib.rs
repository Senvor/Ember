//! Ember's core: everything that isn't drawing pixels.
//!
//! YouTube Music search and stream resolve (rustypipe, yt-dlp sidecar
//! fallback), your library and history, taste and mixes, the Home shelves,
//! the play queue, lyrics and Last.fm. The desktop app (GPUI) uses it
//! directly; Android will bind it through UniFFI.

pub mod home;
pub mod lastfm;
pub mod library;
pub mod lyrics;
pub mod model;
pub mod picks;
pub mod queue;
pub mod source;
pub mod storage;
pub mod stream;
pub mod taste;
pub mod ytm;

pub use model::{Artist, Track};

use std::sync::Arc;

/// Everything wired together, ready for an app to use.
pub struct Core {
    pub ytm: Arc<ytm::Ytm>,
    pub taste: Arc<taste::Taste>,
    pub home: Arc<home::Home>,
    pub resolver: Arc<stream::Resolver>,
}

impl Core {
    pub fn new() -> anyhow::Result<Self> {
        let _ = std::fs::create_dir_all(storage::data_dir());
        let ytm = Arc::new(ytm::Ytm::new()?);
        let source: Arc<dyn source::MusicSource> = ytm.clone();
        let taste = Arc::new(taste::Taste::load(source.clone()));
        let home = Arc::new(home::Home::new(taste.clone(), source));
        let resolver = Arc::new(stream::Resolver::new(ytm.rustypipe().clone()));
        Ok(Self { ytm, taste, home, resolver })
    }
}

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
