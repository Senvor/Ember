//! Turning a video id into a playable audio URL.
//!
//! First rustypipe's player (InnerTube, with its own signature deobfuscation);
//! if that fails or gives no AAC stream, the yt-dlp sidecar (`yt-dlp` next to
//! the app in `bin/`, or on PATH). AAC in MP4 (itag 140) is preferred because
//! symphonia decodes it natively on every OS. URLs live ~6 h; they are cached
//! for 5 h.

use std::collections::HashMap;
use std::path::PathBuf;
use std::process::Command;
use std::time::{Duration, Instant};

use anyhow::{Context, anyhow, bail};
use parking_lot::Mutex;
use rustypipe::client::RustyPipe;
use rustypipe::model::AudioCodec;

use crate::source::Result;
use crate::ytm::runtime;

const TTL: Duration = Duration::from_secs(5 * 3600);

#[derive(Debug, Clone, PartialEq)]
pub enum Via {
    RustyPipe,
    YtDlp,
}

#[derive(Debug, Clone)]
pub struct StreamInfo {
    pub url: String,
    /// Headers the player must send (yt-dlp gives a user agent YouTube expects).
    pub headers: Vec<(String, String)>,
    /// "audio/mp4" etc.
    pub mime: String,
    /// Bytes, when known (needed for seeking).
    pub size: Option<u64>,
    pub duration_ms: Option<u64>,
    /// How loud YouTube measured the song, in dB against its target (positive = louder).
    pub loudness_db: Option<f32>,
    pub via: Via,
}

/// Gain (dB) that brings a song to YouTube's target loudness: loud songs come
/// down, quiet ones up a little (never enough to clip hard).
pub fn gain_for(db: Option<f32>) -> f32 {
    match db {
        Some(db) => (-db).clamp(-12.0, 4.0),
        None => 0.0,
    }
}

pub struct Resolver {
    rp: RustyPipe,
    cache: Mutex<HashMap<String, (StreamInfo, Instant)>>,
    /// Serialises lookups of the same song (prefetch + click) so one waits for the other.
    busy: Mutex<()>,
    pub use_rustypipe: bool,
}

/// Where the yt-dlp sidecar is: $EMBER_YTDLP, `bin/` next to the app, or PATH.
pub fn ytdlp_path() -> Option<PathBuf> {
    if let Some(p) = std::env::var_os("EMBER_YTDLP") {
        return Some(PathBuf::from(p));
    }
    let exe = if cfg!(windows) { "yt-dlp.exe" } else { "yt-dlp" };
    if let Ok(me) = std::env::current_exe() {
        if let Some(dir) = me.parent() {
            for cand in [dir.join("bin").join(exe), dir.join(exe), dir.join("../Resources/bin").join(exe)] {
                if cand.is_file() {
                    return Some(cand);
                }
            }
        }
    }
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path).map(|d| d.join(exe)).find(|p| p.is_file())
}

/// A JavaScript runtime yt-dlp can use to unlock stream URLs (deno, node, bun or a bundled qjs).
fn js_runtime_args() -> Vec<String> {
    let path = std::env::var_os("PATH").unwrap_or_default();
    for (name, exe) in [("deno", "deno"), ("node", "node"), ("bun", "bun")] {
        let exe = if cfg!(windows) { format!("{exe}.exe") } else { exe.to_string() };
        if let Some(p) = std::env::split_paths(&path).map(|d| d.join(&exe)).find(|p| p.is_file()) {
            return vec!["--js-runtimes".into(), format!("{name}:{}", p.display())];
        }
    }
    if let Ok(me) = std::env::current_exe() {
        if let Some(dir) = me.parent() {
            for q in ["qjs", "qjs.exe"] {
                let p = dir.join("bin").join(q);
                if p.is_file() {
                    return vec!["--js-runtimes".into(), format!("quickjs:{}", p.display())];
                }
            }
        }
    }
    vec![]
}

impl Resolver {
    pub fn new(rp: RustyPipe) -> Self {
        let use_rustypipe = std::env::var("EMBER_STREAM").map(|v| v != "ytdlp").unwrap_or(true);
        Self { rp, cache: Mutex::new(HashMap::new()), busy: Mutex::new(()), use_rustypipe }
    }

    pub fn cached(&self, id: &str) -> Option<StreamInfo> {
        let c = self.cache.lock();
        c.get(id).filter(|(_, at)| at.elapsed() < TTL).map(|(s, _)| s.clone())
    }

    /// Forget a URL that stopped working (403 mid-song) so the next resolve is fresh.
    pub fn invalidate(&self, id: &str) {
        self.cache.lock().remove(id);
    }

    /// A playable URL for a song. Tries rustypipe, then yt-dlp.
    pub fn resolve(&self, id: &str) -> Result<StreamInfo> {
        let _one_at_a_time = self.busy.lock();
        // Test hook: EMBER_TEST_STREAM=<url> plays that file for every song (for
        // checking the audio pipeline on networks where YouTube refuses streams).
        if let Ok(url) = std::env::var("EMBER_TEST_STREAM") {
            return Ok(StreamInfo { url, headers: vec![], mime: "audio/mp4".into(), size: None, duration_ms: None, loudness_db: None, via: Via::YtDlp });
        }
        if let Some(s) = self.cached(id) {
            return Ok(s);
        }
        let mut errors = Vec::new();
        if self.use_rustypipe {
            match self.via_rustypipe(id) {
                Ok(s) => return Ok(self.remember(id, s)),
                Err(e) => {
                    log::warn!("rustypipe stream failed for {id}: {e:#}");
                    errors.push(format!("rustypipe: {e:#}"));
                }
            }
        }
        match self.via_ytdlp(id) {
            Ok(s) => Ok(self.remember(id, s)),
            Err(e) => {
                log::warn!("yt-dlp stream failed for {id}: {e:#}");
                errors.push(format!("yt-dlp: {e:#}"));
                Err(anyhow!("couldn't get this song's audio ({})", errors.join("; ")))
            }
        }
    }

    fn remember(&self, id: &str, s: StreamInfo) -> StreamInfo {
        self.cache.lock().insert(id.to_string(), (s.clone(), Instant::now()));
        s
    }

    pub fn via_rustypipe(&self, id: &str) -> Result<StreamInfo> {
        let p = runtime().block_on(self.rp.query().player(id))?;
        let best = p
            .audio_streams
            .iter()
            .filter(|a| a.codec == AudioCodec::Mp4a && a.drm_track_type.is_none())
            .max_by_key(|a| a.bitrate)
            .context("no AAC audio stream")?;
        Ok(StreamInfo {
            url: best.url.clone(),
            headers: vec![],
            mime: best.mime.clone(),
            size: (best.size > 0).then_some(best.size),
            duration_ms: best.duration_ms.map(u64::from).or(Some(p.details.duration as u64 * 1000)),
            loudness_db: best.loudness_db,
            via: Via::RustyPipe,
        })
    }

    pub fn via_ytdlp(&self, id: &str) -> Result<StreamInfo> {
        let bin = ytdlp_path().context("yt-dlp isn't installed")?;
        let js = js_runtime_args();
        match run_ytdlp(&bin, id, &js) {
            // An older yt-dlp doesn't know --js-runtimes: try once without it.
            Err(e) if !js.is_empty() && format!("{e}").contains("no such option") => run_ytdlp(&bin, id, &[]),
            other => other,
        }
    }
}

fn run_ytdlp(bin: &std::path::Path, id: &str, js: &[String]) -> Result<StreamInfo> {
    let mut cmd = Command::new(bin);
    cmd.args(["-f", "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]", "-J", "--no-playlist", "--no-warnings"])
        .args(js)
        .arg(format!("https://music.youtube.com/watch?v={id}"));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let out = cmd.output().with_context(|| format!("running {}", bin.display()))?;
    if !out.status.success() {
        let err = String::from_utf8_lossy(&out.stderr);
        let line = err.lines().rev().find(|l| l.contains("ERROR") || l.contains("error:")).unwrap_or(err.trim());
        bail!("{}", line.chars().take(300).collect::<String>());
    }
    parse_ytdlp_json(&out.stdout)
}

/// yt-dlp's `-J` output -> StreamInfo.
pub fn parse_ytdlp_json(raw: &[u8]) -> Result<StreamInfo> {
    let v: serde_json::Value = serde_json::from_slice(raw).context("yt-dlp output")?;
    // With -f, the chosen format's fields are at the top level (or under requested_formats).
    let f = v.get("requested_formats").and_then(|r| r.get(0)).unwrap_or(&v);
    let url = f.get("url").and_then(|u| u.as_str()).context("no url in yt-dlp output")?.to_string();
    let headers = f
        .get("http_headers")
        .and_then(|h| h.as_object())
        .map(|m| m.iter().filter_map(|(k, v)| v.as_str().map(|s| (k.clone(), s.to_string()))).collect())
        .unwrap_or_default();
    let ext = f.get("ext").and_then(|e| e.as_str()).unwrap_or("m4a");
    let size = f.get("filesize").and_then(|s| s.as_u64()).or_else(|| f.get("filesize_approx").and_then(|s| s.as_u64()));
    let duration_ms = v.get("duration").and_then(|d| d.as_f64()).map(|d| (d * 1000.0) as u64);
    let loudness_db = f.get("loudness").or_else(|| v.get("loudness")).and_then(|l| l.as_f64()).map(|l| l as f32);
    Ok(StreamInfo {
        url,
        headers,
        mime: if ext == "webm" { "audio/webm".into() } else { "audio/mp4".into() },
        size,
        duration_ms,
        loudness_db,
        via: Via::YtDlp,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_ytdlp() {
        let j = br#"{"id":"x","duration":185.2,"url":"https://rr1.googlevideo.com/videoplayback?a=1","ext":"m4a","filesize":2999000,
                     "http_headers":{"User-Agent":"Mozilla/5.0","Accept":"*/*"}}"#;
        let s = parse_ytdlp_json(j).unwrap();
        assert!(s.url.starts_with("https://rr1"));
        assert_eq!(s.size, Some(2999000));
        assert_eq!(s.duration_ms, Some(185200));
        assert_eq!(s.mime, "audio/mp4");
        assert_eq!(s.headers.len(), 2);
        assert_eq!(s.via, Via::YtDlp);
        assert!(parse_ytdlp_json(b"{}").is_err());
    }

    #[test]
    fn loudness_gain() {
        assert_eq!(gain_for(Some(6.0)), -6.0);
        assert_eq!(gain_for(Some(-10.0)), 4.0, "quiet songs come up at most 4 dB");
        assert_eq!(gain_for(Some(20.0)), -12.0);
        assert_eq!(gain_for(None), 0.0);
    }

    /// Live: needs internet and a network YouTube doesn't block. `cargo test -- --ignored`.
    #[test]
    #[ignore]
    fn live_resolve() {
        let y = crate::ytm::Ytm::new().unwrap();
        let r = Resolver::new(y.rustypipe().clone());
        match r.via_rustypipe("jOLT6ukrQSg") {
            Ok(s) => eprintln!("rustypipe OK: {} bytes, {}", s.size.unwrap_or(0), &s.url[..60.min(s.url.len())]),
            Err(e) => eprintln!("rustypipe failed: {e:#}"),
        }
        let s = r.resolve("jOLT6ukrQSg").expect("no stream from rustypipe or yt-dlp");
        assert!(s.url.starts_with("https://"));
    }
}
