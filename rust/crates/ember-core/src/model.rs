//! The small track and artist records shared by every part of Ember.
//!
//! They are serialised exactly like the Python v1 dicts (`id`, `title`, `artist`,
//! `duration`, `thumb`, `artist_id`), so v2 reads the same `history.json`,
//! `playlists.json` and `settings.json` that v1 wrote.

use serde::{Deserialize, Serialize};

/// One song.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Track {
    #[serde(default, deserialize_with = "de_string")]
    pub id: String,
    #[serde(default, deserialize_with = "de_string")]
    pub title: String,
    #[serde(default, deserialize_with = "de_string")]
    pub artist: String,
    /// "3:45", or empty when unknown.
    #[serde(default, deserialize_with = "de_string")]
    pub duration: String,
    /// Smallest cover YouTube Music gave (about 60 px). See [`art_url`].
    #[serde(default, deserialize_with = "de_string")]
    pub thumb: String,
    #[serde(default, deserialize_with = "de_string")]
    pub artist_id: String,
}

impl Track {
    /// Length in seconds, 0 when unknown.
    pub fn seconds(&self) -> u32 {
        parse_duration(&self.duration)
    }

    /// The first credited artist: "A, B & C" -> "A".
    pub fn primary_artist(&self) -> String {
        primary_artist(&self.artist)
    }

    /// A cover of about `size` pixels.
    pub fn art(&self, size: u32) -> String {
        art_url(&self.thumb, &self.id, size)
    }
}

/// An artist on the "Your top artists" shelf.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Artist {
    pub id: String,
    pub name: String,
    pub thumb: String,
}

/// v1 sometimes stored numbers or nulls where strings were expected; accept them.
fn de_string<'de, D: serde::Deserializer<'de>>(d: D) -> Result<String, D::Error> {
    let v = serde_json::Value::deserialize(d)?;
    Ok(match v {
        serde_json::Value::String(s) => s,
        serde_json::Value::Null => String::new(),
        other => other.to_string(),
    })
}

/// "3:45" -> 225, "1:02:03" -> 3723, anything else -> 0.
pub fn parse_duration(d: &str) -> u32 {
    let d = d.trim();
    if d.is_empty() {
        return 0;
    }
    let mut total: u32 = 0;
    for part in d.split(':') {
        let p = part.trim();
        if p.is_empty() || !p.chars().all(|c| c.is_ascii_digit()) {
            return 0;
        }
        total = total.saturating_mul(60).saturating_add(p.parse::<u32>().unwrap_or(0));
    }
    total
}

/// 225 -> "3:45", 3723 -> "1:02:03".
pub fn format_duration(secs: u32) -> String {
    let (h, m, s) = (secs / 3600, (secs / 60) % 60, secs % 60);
    if h > 0 {
        format!("{h}:{m:02}:{s:02}")
    } else {
        format!("{m}:{s:02}")
    }
}

/// The first credited artist: "A, B & C" -> "A".
pub fn primary_artist(artist: &str) -> String {
    let mut a = artist;
    for sep in [", ", " & ", " x ", " feat. ", " ft. "] {
        if let Some(i) = a.find(sep) {
            a = &a[..i];
        }
    }
    a.trim().to_string()
}

/// A cover of about `size` pixels for a track (its thumb is the smallest one).
/// Same rules as `ytm.art_url` in v1 and `Track.art()` on Android.
pub fn art_url(thumb: &str, video_id: &str, size: u32) -> String {
    if thumb.contains("googleusercontent.com") || thumb.contains("ggpht.com") {
        let re = regex::Regex::new(r"=w\d+-h\d+.*$").expect("static regex");
        let big = re
            .replace(thumb, format!("=w{size}-h{size}-l90-rj").as_str())
            .into_owned();
        if big.contains(&format!("=w{size}")) {
            return big;
        }
        return format!("{thumb}=w{size}-h{size}");
    }
    if thumb.contains("ytimg.com") || thumb.is_empty() {
        if !video_id.is_empty() {
            return format!("https://i.ytimg.com/vi/{video_id}/hqdefault.jpg");
        }
        return thumb.to_string();
    }
    thumb.to_string()
}

/// "1 song" / "3 songs".
pub fn songs(n: usize) -> String {
    if n == 1 { "1 song".into() } else { format!("{n} songs") }
}

/// Keep the first track with each id, dropping empty ids and anything in `skip`.
pub fn dedupe(tracks: impl IntoIterator<Item = Track>, skip: &[String]) -> Vec<Track> {
    let mut seen: std::collections::HashSet<String> = skip.iter().cloned().collect();
    let mut out = Vec::new();
    for t in tracks {
        if !t.id.is_empty() && seen.insert(t.id.clone()) {
            out.push(t);
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn durations() {
        assert_eq!(parse_duration("3:45"), 225);
        assert_eq!(parse_duration("1:02:03"), 3723);
        assert_eq!(parse_duration(""), 0);
        assert_eq!(parse_duration("abc"), 0);
        assert_eq!(format_duration(225), "3:45");
        assert_eq!(format_duration(3723), "1:02:03");
        assert_eq!(format_duration(5), "0:05");
    }

    #[test]
    fn artists() {
        assert_eq!(primary_artist("A, B & C"), "A");
        assert_eq!(primary_artist("Lil Peep & XXXTENTACION"), "Lil Peep");
        assert_eq!(primary_artist("X feat. Y"), "X");
    }

    #[test]
    fn art() {
        let g = "https://lh3.googleusercontent.com/abc=w60-h60-l90-rj";
        assert_eq!(art_url(g, "v", 544), "https://lh3.googleusercontent.com/abc=w544-h544-l90-rj");
        assert_eq!(art_url("https://lh3.googleusercontent.com/abc", "v", 300),
                   "https://lh3.googleusercontent.com/abc=w300-h300");
        assert_eq!(art_url("https://i.ytimg.com/vi/x/default.jpg", "vid", 544),
                   "https://i.ytimg.com/vi/vid/hqdefault.jpg");
        assert_eq!(art_url("", "vid", 544), "https://i.ytimg.com/vi/vid/hqdefault.jpg");
    }

    #[test]
    fn reads_v1_dicts() {
        let t: Track = serde_json::from_str(r#"{"id":"a","title":"T","artist":"A","duration":null,"thumb":"","artist_id":"","extra":1}"#).unwrap();
        assert_eq!(t.id, "a");
        assert_eq!(t.duration, "");
        let t: Track = serde_json::from_str(r#"{"id":"b"}"#).unwrap();
        assert_eq!(t.title, "");
    }

    #[test]
    fn dedupes() {
        let mk = |id: &str| Track { id: id.into(), ..Default::default() };
        let out = dedupe(vec![mk("a"), mk("b"), mk("a"), mk(""), mk("c")], &["c".into()]);
        assert_eq!(out.iter().map(|t| t.id.as_str()).collect::<Vec<_>>(), vec!["a", "b"]);
    }
}
