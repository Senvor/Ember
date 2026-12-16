//! What the taste and Home logic need from YouTube Music, as a trait so the
//! logic can be unit tested with a fake catalogue and no network.

use crate::model::Track;

pub type Result<T> = anyhow::Result<T>;

pub trait MusicSource: Send + Sync {
    /// Songs matching a query.
    fn search(&self, query: &str, limit: usize) -> Result<Vec<Track>>;
    /// A YouTube Music radio started from one song (the song itself first).
    fn radio(&self, video_id: &str, limit: usize) -> Result<Vec<Track>>;
    /// An artist's top songs, and the (id, name) of artists YouTube Music links to them.
    fn artist(&self, artist_id: &str) -> Result<(Vec<Track>, Vec<(String, String)>)>;
    /// Artist ids on a country's chart ("IN", "GB").
    fn trending_artists(&self, country: &str) -> Result<Vec<String>>;
    /// One song's details by video id.
    fn song(&self, video_id: &str) -> Result<Track>;
}
