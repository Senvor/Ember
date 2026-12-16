//! Builds every Home shelf against live YouTube Music and prints how long each
//! took and what it holds. Uses EMBER_DATA for history.
//! cargo run -p ember-core --example shelves

use std::time::Instant;

use ember_core::home::ShelfKey;

fn main() -> anyhow::Result<()> {
    let core = ember_core::Core::new()?;
    let mut keys = vec![ShelfKey::Daily];
    keys.extend(ShelfKey::SHELVES);
    std::thread::scope(|s| {
        for key in keys {
            let home = core.home.clone();
            s.spawn(move || {
                let t = Instant::now();
                let sh = home.shelf(key);
                let first: Vec<String> = sh.tracks.iter().take(3).map(|t| format!("{} - {}", t.artist, t.title)).collect();
                println!(
                    "{:<9} {:>5.1}s  {:>2} tracks {:>2} artists, play all {:>2} | {} | {:?}",
                    key.id(), t.elapsed().as_secs_f32(), sh.tracks.len(), sh.artists.len(), sh.play_all.len(), sh.title, first
                );
            });
        }
    });
    Ok(())
}
