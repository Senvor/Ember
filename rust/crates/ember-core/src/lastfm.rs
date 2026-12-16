//! Last.fm scrobbling with your own API key (off unless set up). Same files as
//! v1: `lastfm.json` (key, secret, user, session) and `scrobbles.json` (scrobbles
//! waiting for the internet). The password is only sent once, to log in.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::model::{Track, parse_duration};
use crate::storage;

const API: &str = "https://ws.audioscrobbler.com/2.0/";

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct Conf {
    #[serde(default)]
    pub on: bool,
    #[serde(default)]
    pub key: String,
    #[serde(default)]
    pub secret: String,
    #[serde(default)]
    pub user: String,
    #[serde(default)]
    pub session: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Scrobble {
    pub artist: String,
    pub track: String,
    pub timestamp: i64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub duration: Option<u32>,
}

pub fn load() -> Conf {
    storage::load(&storage::path("lastfm.json"), Conf::default())
}

pub fn enabled() -> bool {
    let c = load();
    c.on && !c.key.is_empty() && !c.secret.is_empty() && !c.session.is_empty()
}

/// Last.fm's signature: md5 of the sorted params (minus format/callback) + secret.
pub fn sign(params: &[(String, String)], secret: &str) -> String {
    let mut p: Vec<&(String, String)> = params.iter().filter(|(k, _)| k != "format" && k != "callback").collect();
    p.sort_by(|a, b| a.0.cmp(&b.0));
    let raw: String = p.iter().map(|(k, v)| format!("{k}{v}")).collect::<String>() + secret;
    format!("{:x}", md5::compute(raw.as_bytes()))
}

/// Last.fm's rule: over 30 s long, and played half of it or 4 minutes.
pub fn should_scrobble(played: f64, duration: u32) -> bool {
    if duration > 0 && duration < 30 {
        return false;
    }
    let need = if duration > 0 { (duration as f64 / 2.0).min(240.0) } else { 240.0 };
    played >= need
}

fn artist_of(t: &Track) -> String {
    let a = t.artist.split(',').next().unwrap_or("").trim().to_string();
    if a.is_empty() { "Unknown".into() } else { a }
}

fn call(mut params: Vec<(String, String)>, secret: &str) -> anyhow::Result<Value> {
    let sig = sign(&params, secret);
    params.push(("api_sig".into(), sig));
    params.push(("format".into(), "json".into()));
    let out: Value = reqwest::blocking::Client::builder()
        .user_agent("Ember")
        .timeout(std::time::Duration::from_secs(12))
        .build()?
        .post(API)
        .form(&params)
        .send()?
        .json()?;
    if out.get("error").is_some() {
        anyhow::bail!("{}", out.get("message").and_then(|m| m.as_str()).unwrap_or("Last.fm error"));
    }
    Ok(out)
}

fn base(c: &Conf, method: &str) -> Vec<(String, String)> {
    vec![("method".into(), method.into()), ("api_key".into(), c.key.clone()), ("sk".into(), c.session.clone())]
}

/// Tell Last.fm what's playing. Quietly does nothing when off or offline.
pub fn now_playing(t: &Track) -> bool {
    if !enabled() {
        return false;
    }
    let c = load();
    let mut p = base(&c, "track.updateNowPlaying");
    p.push(("artist".into(), artist_of(t)));
    p.push(("track".into(), t.title.clone()));
    let d = parse_duration(&t.duration);
    if d > 0 {
        p.push(("duration".into(), d.to_string()));
    }
    call(p, &c.secret).is_ok()
}

/// Queue a scrobble and try to send everything waiting. Returns how many went out.
pub fn scrobble(t: &Track, started_at: i64) -> usize {
    if !enabled() {
        return 0;
    }
    let d = parse_duration(&t.duration);
    let item = Scrobble { artist: artist_of(t), track: t.title.clone(), timestamp: started_at, duration: (d > 0).then_some(d) };
    let qp = storage::path("scrobbles.json");
    let mut q: Vec<Scrobble> = storage::load(&qp, vec![]);
    q.push(item);
    let keep = q.len().saturating_sub(2000);
    let _ = storage::save(&qp, &q[keep..]);
    flush()
}

/// Send waiting scrobbles, 50 at a time. Keeps them if Last.fm can't be reached.
pub fn flush() -> usize {
    if !enabled() {
        return 0;
    }
    let c = load();
    let qp = storage::path("scrobbles.json");
    let mut q: Vec<Scrobble> = storage::load(&qp, vec![]);
    let mut sent = 0;
    while !q.is_empty() {
        let n = q.len().min(50);
        let mut p = base(&c, "track.scrobble");
        for (i, s) in q[..n].iter().enumerate() {
            p.push((format!("artist[{i}]"), s.artist.clone()));
            p.push((format!("track[{i}]"), s.track.clone()));
            p.push((format!("timestamp[{i}]"), s.timestamp.to_string()));
            if let Some(d) = s.duration {
                p.push((format!("duration[{i}]"), d.to_string()));
            }
        }
        if call(p, &c.secret).is_err() {
            break;
        }
        q.drain(..n);
        sent += n;
    }
    let _ = storage::save(&qp, &q);
    sent
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signature_matches_lastfm_spec() {
        let p = vec![("method".to_string(), "auth.getMobileSession".to_string()), ("api_key".into(), "k".into()),
                     ("format".into(), "json".into())];
        // md5("api_keykmethodauth.getMobileSessionsecret")
        assert_eq!(sign(&p, "secret"), format!("{:x}", md5::compute(b"api_keykmethodauth.getMobileSessionsecret")));
    }

    #[test]
    fn scrobble_rule() {
        assert!(!should_scrobble(100.0, 20), "too short");
        assert!(should_scrobble(100.0, 200));
        assert!(!should_scrobble(99.0, 200));
        assert!(should_scrobble(240.0, 900), "4 minutes is enough");
        assert!(!should_scrobble(200.0, 0));
    }
}
