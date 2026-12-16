//! A seekable reader over an HTTP audio URL, for the decoder.
//!
//! A background thread downloads the whole file in 1 MiB range requests
//! (googlevideo throttles one long request, ranges come in fast) into memory;
//! reads block until the bytes they need have arrived. A song is 3-8 MB, so
//! keeping it in memory is cheap and makes seeking instant once loaded.

use std::io::{Read, Seek, SeekFrom};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use parking_lot::{Condvar, Mutex};

const CHUNK: u64 = 1 << 20;

#[derive(Default)]
struct State {
    data: Vec<u8>,
    total: Option<u64>,
    done: bool,
    error: Option<String>,
}

#[derive(Clone)]
pub struct Shared {
    state: Arc<(Mutex<State>, Condvar)>,
    cancel: Arc<AtomicBool>,
}

impl Shared {
    /// (downloaded bytes, total bytes)
    pub fn progress(&self) -> (u64, Option<u64>) {
        let s = self.state.0.lock();
        (s.data.len() as u64, s.total)
    }
    pub fn error(&self) -> Option<String> {
        self.state.0.lock().error.clone()
    }
    pub fn cancel(&self) {
        self.cancel.store(true, Ordering::SeqCst);
        self.state.1.notify_all();
    }
}

pub struct HttpSource {
    shared: Shared,
    pos: u64,
}

fn client() -> reqwest::blocking::Client {
    reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(30))
        .connect_timeout(Duration::from_secs(10))
        .build()
        .expect("http client")
}

impl HttpSource {
    /// Start downloading `url`. `size` is the length when the resolver knew it.
    pub fn open(url: String, headers: Vec<(String, String)>, size: Option<u64>) -> anyhow::Result<Self> {
        let shared = Shared { state: Arc::new((Mutex::new(State { total: size, ..Default::default() }), Condvar::new())), cancel: Arc::new(AtomicBool::new(false)) };
        let sh = shared.clone();
        std::thread::Builder::new().name("ember-download".into()).spawn(move || {
            let http = client();
            let mut start = 0u64;
            let mut failures = 0;
            loop {
                if sh.cancel.load(Ordering::SeqCst) {
                    return;
                }
                let total = sh.state.0.lock().total;
                if let Some(t) = total {
                    if start >= t {
                        break;
                    }
                }
                let end = match total {
                    Some(t) => (start + CHUNK).min(t) - 1,
                    None => start + CHUNK - 1,
                };
                let mut req = http.get(&url).header("Range", format!("bytes={start}-{end}"));
                for (k, v) in &headers {
                    if !k.eq_ignore_ascii_case("range") {
                        req = req.header(k.as_str(), v.as_str());
                    }
                }
                let res = req.send().and_then(|r| r.error_for_status());
                let res = match res {
                    Ok(r) => r,
                    Err(e) => {
                        failures += 1;
                        if failures >= 4 {
                            let (m, c) = &*sh.state;
                            m.lock().error = Some(format!("download failed: {e}"));
                            m.lock().done = true;
                            c.notify_all();
                            return;
                        }
                        std::thread::sleep(Duration::from_millis(400 * failures));
                        continue;
                    }
                };
                // "Content-Range: bytes 0-1048575/3456789" tells the full size.
                let full = res
                    .headers()
                    .get("content-range")
                    .and_then(|v| v.to_str().ok())
                    .and_then(|v| v.rsplit('/').next())
                    .and_then(|v| v.parse::<u64>().ok());
                let ranged = res.status() == reqwest::StatusCode::PARTIAL_CONTENT;
                match res.bytes() {
                    Ok(b) => {
                        failures = 0;
                        let n = b.len() as u64;
                        let (m, c) = &*sh.state;
                        let mut s = m.lock();
                        if s.total.is_none() {
                            s.total = full.or(if ranged { None } else { Some(n) });
                        }
                        if !ranged && start > 0 {
                            // Server ignored the range and sent everything again.
                            s.data.clear();
                        }
                        s.data.extend_from_slice(&b);
                        start = s.data.len() as u64;
                        let finished = n == 0 || !ranged || s.total.is_some_and(|t| start >= t);
                        if finished {
                            s.total = Some(start);
                        }
                        c.notify_all();
                        if finished {
                            break;
                        }
                    }
                    Err(e) => {
                        failures += 1;
                        if failures >= 4 {
                            let (m, c) = &*sh.state;
                            let mut s = m.lock();
                            s.error = Some(format!("download failed: {e}"));
                            s.done = true;
                            c.notify_all();
                            return;
                        }
                    }
                }
            }
            let (m, c) = &*sh.state;
            m.lock().done = true;
            c.notify_all();
        })?;
        Ok(Self { shared, pos: 0 })
    }

    pub fn shared(&self) -> Shared {
        self.shared.clone()
    }

    /// Wait until the size is known (the decoder needs it to seek). None on failure.
    pub fn wait_len(&self, timeout: Duration) -> Option<u64> {
        let (m, c) = &*self.shared.state;
        let mut s = m.lock();
        let deadline = std::time::Instant::now() + timeout;
        while s.total.is_none() && !s.done {
            if c.wait_until(&mut s, deadline).timed_out() {
                break;
            }
        }
        s.total
    }

    /// Wait until the first bytes are in (or it failed).
    pub fn wait_start(&self, timeout: Duration) -> Result<(), String> {
        let (m, c) = &*self.shared.state;
        let mut s = m.lock();
        let deadline = std::time::Instant::now() + timeout;
        while s.data.is_empty() && !s.done {
            if c.wait_until(&mut s, deadline).timed_out() {
                return Err("timed out waiting for audio".into());
            }
        }
        match (&s.error, s.data.is_empty()) {
            (Some(e), _) => Err(e.clone()),
            (None, true) => Err("empty response".into()),
            _ => Ok(()),
        }
    }
}

impl Read for HttpSource {
    fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
        let (m, c) = &*self.shared.state;
        let mut s = m.lock();
        loop {
            if self.shared.cancel.load(Ordering::SeqCst) {
                return Err(std::io::Error::other("cancelled"));
            }
            let have = s.data.len() as u64;
            if self.pos < have {
                let n = ((have - self.pos) as usize).min(buf.len());
                buf[..n].copy_from_slice(&s.data[self.pos as usize..self.pos as usize + n]);
                self.pos += n as u64;
                return Ok(n);
            }
            if s.done {
                if let Some(e) = &s.error {
                    return Err(std::io::Error::other(e.clone()));
                }
                return Ok(0);
            }
            c.wait_for(&mut s, Duration::from_millis(250));
        }
    }
}

impl Seek for HttpSource {
    fn seek(&mut self, to: SeekFrom) -> std::io::Result<u64> {
        let new = match to {
            SeekFrom::Start(p) => p as i64,
            SeekFrom::Current(d) => self.pos as i64 + d,
            SeekFrom::End(d) => {
                let total = self.wait_len(Duration::from_secs(20)).ok_or_else(|| std::io::Error::other("unknown length"))?;
                total as i64 + d
            }
        };
        if new < 0 {
            return Err(std::io::Error::new(std::io::ErrorKind::InvalidInput, "seek before start"));
        }
        self.pos = new as u64;
        Ok(self.pos)
    }
}

impl Drop for HttpSource {
    fn drop(&mut self) {
        self.shared.cancel();
    }
}
