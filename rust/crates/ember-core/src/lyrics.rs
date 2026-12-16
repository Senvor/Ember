//! Song lyrics: synced (karaoke) lines from LRCLIB, cached on disk so a song is
//! only looked up once and its lyrics still show offline. Port of v1 lyrics.py
//! (the YouTube Music lyrics fallback arrives with the rustypipe lyrics call).

use serde::{Deserialize, Serialize};

use crate::model::{Track, parse_duration};
use crate::storage;

const LRCLIB: &str = "https://lrclib.net/api";
const UA: &str = "Ember (https://github.com/Senvor/Ember)";

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct Lyrics {
    pub synced: bool,
    /// [seconds, text] pairs, sorted by time (0 for plain lyrics).
    pub lines: Vec<(f64, String)>,
    pub plain: String,
    pub source: String,
}

impl Lyrics {
    /// Index of the line being sung at `secs`.
    pub fn line_at(&self, secs: f64) -> Option<usize> {
        if !self.synced {
            return None;
        }
        let mut cur = None;
        for (i, (t, _)) in self.lines.iter().enumerate() {
            if *t <= secs + 0.05 {
                cur = Some(i);
            } else {
                break;
            }
        }
        cur
    }
}

/// Title without "(Official Video)", "[Lyrics]", "feat. X" and the like.
pub fn clean_title(title: &str) -> String {
    let noise = regex::Regex::new(r"(?i)\s*[\(\[](?:official|lyric|lyrics|audio|video|visualizer|music video|full song|hd|4k|remaster(?:ed)?|explicit)[^\)\]]*[\)\]]").expect("re");
    let t = noise.replace_all(title, "").into_owned();
    let feat = regex::Regex::new(r"(?i)\s+[\(\[]?(?:feat\.?|ft\.?|featuring)\s").expect("re");
    let t = feat.split(&t).next().unwrap_or("").to_string();
    let t = t.split(" | ").next().unwrap_or("").trim_matches(|c: char| c == ' ' || c == '-').to_string();
    if t.is_empty() { title.to_string() } else { t }
}

pub fn first_artist(artist: &str) -> String {
    let re = regex::Regex::new(r"(?i),| & | x | feat\.? ").expect("re");
    re.split(artist).next().unwrap_or("").trim().to_string()
}

/// LRC text -> [[seconds, line]] sorted by time.
pub fn parse_lrc(text: &str) -> Vec<(f64, String)> {
    let stamp = regex::Regex::new(r"\[(\d+):(\d+(?:\.\d+)?)\]").expect("re");
    let mut out = Vec::new();
    for raw in text.lines() {
        let stamps: Vec<(f64, f64)> = stamp
            .captures_iter(raw)
            .filter_map(|c| Some((c[1].parse().ok()?, c[2].parse().ok()?)))
            .collect();
        if stamps.is_empty() {
            continue;
        }
        let words = stamp.replace_all(raw, "").trim().to_string();
        for (m, s) in stamps {
            out.push((((m * 60.0 + s) * 100.0).round() / 100.0, words.clone()));
        }
    }
    out.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
    out
}

#[derive(Deserialize)]
struct Hit {
    #[serde(default, rename = "syncedLyrics")]
    synced: Option<String>,
    #[serde(default, rename = "plainLyrics")]
    plain: Option<String>,
    #[serde(default)]
    duration: Option<f64>,
}

fn from_hit(h: &Hit) -> Option<Lyrics> {
    let synced = parse_lrc(h.synced.as_deref().unwrap_or(""));
    let plain = h.plain.clone().unwrap_or_default();
    if !synced.is_empty() {
        let p = if plain.is_empty() { synced.iter().map(|x| x.1.clone()).collect::<Vec<_>>().join("\n") } else { plain };
        return Some(Lyrics { synced: true, lines: synced, plain: p, source: "LRCLIB".into() });
    }
    if !plain.trim().is_empty() {
        return Some(Lyrics { synced: false, lines: plain.lines().map(|l| (0.0, l.to_string())).collect(), plain, source: "LRCLIB".into() });
    }
    None
}

fn client() -> reqwest::blocking::Client {
    reqwest::blocking::Client::builder()
        .user_agent(UA)
        .timeout(std::time::Duration::from_secs(10))
        .build()
        .expect("http client")
}

/// Best LRCLIB match, preferring synced lyrics close to the song's length.
pub fn lrclib(title: &str, artist: &str, duration: u32) -> Option<Lyrics> {
    let (name, who) = (clean_title(title), first_artist(artist));
    let http = client();
    if duration > 0 {
        let url = format!("{LRCLIB}/get?track_name={}&artist_name={}&duration={duration}",
                          urlencoding::encode(&name), urlencoding::encode(&who));
        if let Ok(h) = http.get(url).send().and_then(|r| r.error_for_status()).and_then(|r| r.json::<Hit>()) {
            if let Some(l) = from_hit(&h).filter(|l| l.synced) {
                return Some(l);
            }
        }
    }
    let mut plain = None;
    for q in [
        format!("track_name={}&artist_name={}", urlencoding::encode(&name), urlencoding::encode(&who)),
        format!("q={}", urlencoding::encode(&format!("{who} {name}"))),
    ] {
        let Ok(hits) = http.get(format!("{LRCLIB}/search?{q}")).send().and_then(|r| r.json::<Vec<Hit>>()) else { continue };
        let hits: Vec<&Hit> = if duration > 0 {
            hits.iter().filter(|h| (h.duration.unwrap_or(0.0) - duration as f64).abs() <= 8.0).collect()
        } else {
            hits.iter().collect()
        };
        for h in hits {
            if let Some(l) = from_hit(h) {
                if l.synced {
                    return Some(l);
                }
                plain.get_or_insert(l);
            }
        }
        if plain.is_some() {
            break;
        }
    }
    plain
}

fn cache_path(id: &str) -> std::path::PathBuf {
    let safe: String = id.chars().map(|c| if c.is_ascii_alphanumeric() || c == '_' || c == '-' { c } else { '_' }).collect();
    storage::path("lyrics").join(format!("{safe}.json"))
}

/// Lyrics for a track. Never fails: None when nothing was found.
pub fn get(t: &Track) -> Option<Lyrics> {
    if !t.id.is_empty() {
        if let Ok(b) = std::fs::read(cache_path(&t.id)) {
            // v1 cache: {"synced", "lines": [[s, text]], "plain", "source"}
            if let Ok(l) = serde_json::from_slice::<Lyrics>(&b) {
                return Some(l);
            }
        }
    }
    let res = lrclib(&t.title, &t.artist, parse_duration(&t.duration));
    if let (Some(l), false) = (&res, t.id.is_empty()) {
        let _ = storage::save(&cache_path(&t.id), l);
    }
    res
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_lrc() {
        let l = parse_lrc("[00:01.50]one\n[00:00.00][00:03.00]zero and three\nno stamp\n");
        assert_eq!(l, vec![(0.0, "zero and three".into()), (1.5, "one".into()), (3.0, "zero and three".into())]);
        let ly = Lyrics { synced: true, lines: l, plain: String::new(), source: String::new() };
        assert_eq!(ly.line_at(0.5), Some(0));
        assert_eq!(ly.line_at(2.0), Some(1));
        assert_eq!(ly.line_at(99.0), Some(2));
    }

    #[test]
    fn cleans_titles() {
        assert_eq!(clean_title("nuts (Official Video)"), "nuts");
        assert_eq!(clean_title("Song feat. Someone"), "Song");
        assert_eq!(clean_title("Song | Album"), "Song");
        assert_eq!(first_artist("Lil Peep & XXX"), "Lil Peep");
    }

    #[test]
    fn reads_v1_cache_shape() {
        let l: Lyrics = serde_json::from_str(r#"{"synced":true,"lines":[[1.5,"a"]],"plain":"a","source":"LRCLIB"}"#).unwrap();
        assert_eq!(l.lines[0].1, "a");
    }
}
