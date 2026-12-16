//! Builds a small, real listening history (for screenshots and smoke runs):
//! searches YouTube Music for a few songs and counts plays for them, in the
//! data folder given by EMBER_DATA. Never run this against your real data.
//!
//! cargo run -p ember-core --example seed_history -- "query one" "query two" ...

use std::sync::Arc;

use ember_core::source::MusicSource;

fn main() -> anyhow::Result<()> {
    anyhow::ensure!(std::env::var_os("EMBER_DATA").is_some(), "set EMBER_DATA to a scratch folder first");
    let ytm = Arc::new(ember_core::ytm::Ytm::new()?);
    let taste = ember_core::taste::Taste::load(ytm.clone());
    let queries: Vec<String> = std::env::args().skip(1).collect();
    let mut queue = Vec::new();
    for (i, q) in queries.iter().enumerate() {
        let hits = ytm.search(q, 3)?;
        let Some(t) = hits.into_iter().next() else { continue };
        // earlier queries get more plays
        for _ in 0..(queries.len() - i).min(4) {
            taste.played(&t);
        }
        if i % 3 == 0 {
            taste.like(&t);
        }
        println!("{} - {} [{}] artist_id={}", t.artist, t.title, t.id, t.artist_id);
        queue.push(t);
    }
    let mut s = ember_core::storage::Settings::load();
    s.queue = queue;
    s.save()?;
    Ok(())
}
