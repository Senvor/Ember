//! Playback: symphonia decodes (through rodio's decoder), rodio mixes and
//! sends to the sound card (cpal). Songs stream from memory as they download
//! (see http_source). Without a sound card (CI, headless) a silent clock sink
//! plays at real speed, so position and "song ended" still work.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::time::Duration;

use parking_lot::Mutex;
use rodio::{Decoder, Player, Source};

use crate::http_source::{HttpSource, Shared};

/// Where a song's audio comes from.
pub enum Input {
    Url { url: String, headers: Vec<(String, String)>, size: Option<u64>, mime: String, duration: Option<Duration> },
    File(std::path::PathBuf),
}

#[derive(Default)]
pub struct Status {
    pub loading: bool,
    pub error: Option<String>,
    pub duration: Option<Duration>,
    pub download: Option<Shared>,
    pub device: String,
}

pub struct Engine {
    player: Arc<Player>,
    pub status: Arc<Mutex<Status>>,
    generation: Arc<AtomicU64>,
    ended: Arc<AtomicBool>,
    volume: Mutex<f32>,
}

impl Engine {
    pub fn new() -> Arc<Self> {
        let (tx, rx) = std::sync::mpsc::channel::<(Arc<Player>, String)>();
        // The output device must live on one thread for the whole run.
        std::thread::Builder::new()
            .name("ember-audio".into())
            .spawn(move || match rodio::DeviceSinkBuilder::open_default_sink() {
                Ok(mut sink) => {
                    sink.log_on_drop(false);
                    let player = Arc::new(Player::connect_new(sink.mixer()));
                    let _ = tx.send((player, "sound card".into()));
                    loop {
                        std::thread::park(); // keep `sink` alive
                    }
                }
                Err(e) => {
                    log::warn!("no audio device ({e}), using the silent clock sink");
                    let (player, mut out) = Player::new();
                    let _ = tx.send((Arc::new(player), format!("no audio device: {e}")));
                    // Pull samples at real speed so the song advances like it would on speakers.
                    loop {
                        let rate = out.sample_rate().get() as u64 * out.channels().get() as u64;
                        let per_tick = rate / 100; // 10 ms
                        for _ in 0..per_tick {
                            let _ = out.next();
                        }
                        std::thread::sleep(Duration::from_millis(10));
                    }
                }
            })
            .expect("audio thread");
        let (player, device) = rx.recv().expect("audio thread started");
        let status = Arc::new(Mutex::new(Status { device, ..Default::default() }));
        Arc::new(Self {
            player,
            status,
            generation: Arc::new(AtomicU64::new(0)),
            ended: Arc::new(AtomicBool::new(false)),
            volume: Mutex::new(0.7),
        })
    }

    /// Start a song. Returns at once; loading happens on a worker thread.
    /// `gain_db` evens out loudness; `start_at` resumes mid-song.
    pub fn load(self: &Arc<Self>, input: Input, gain_db: f32, start_at: Option<Duration>, autoplay: bool) {
        let my_gen = self.generation.fetch_add(1, Ordering::SeqCst) + 1;
        self.ended.store(false, Ordering::SeqCst);
        self.player.clear();
        {
            let mut s = self.status.lock();
            if let Some(d) = s.download.take() {
                d.cancel();
            }
            s.loading = true;
            s.error = None;
            s.duration = None;
        }
        let hint = match &input {
            Input::Url { duration, .. } => *duration,
            Input::File(_) => None,
        };
        let me = self.clone();
        std::thread::Builder::new()
            .name("ember-load".into())
            .spawn(move || {
                let res = me.open(input, my_gen);
                if me.generation.load(Ordering::SeqCst) != my_gen {
                    return; // a newer song was picked meanwhile
                }
                match res {
                    Ok(src) => {
                        // YouTube's DASH audio has no duration in its header: use what the resolver said.
                        let dur = src.total_duration().or(hint);
                        let ended = me.ended.clone();
                        let gen_now = me.generation.clone();
                        me.player.append(src.amplify_decibel(gain_db as _));
                        me.player.append(rodio::source::EmptyCallback::new(Box::new(move || {
                            if gen_now.load(Ordering::SeqCst) == my_gen {
                                ended.store(true, Ordering::SeqCst);
                            }
                        })));
                        if let Some(at) = start_at {
                            let _ = me.player.try_seek(at);
                        }
                        if autoplay {
                            me.player.play();
                        }
                        let mut s = me.status.lock();
                        s.loading = false;
                        s.duration = dur;
                    }
                    Err(e) => {
                        log::error!("couldn't play: {e:#}");
                        let mut s = me.status.lock();
                        s.loading = false;
                        s.error = Some(format!("{e:#}"));
                    }
                }
            })
            .expect("loader thread");
    }

    fn open(&self, input: Input, my_gen: u64) -> anyhow::Result<Box<dyn Source<Item = rodio::Sample> + Send>> {
        match input {
            Input::File(p) => {
                let len = std::fs::metadata(&p)?.len();
                let f = std::io::BufReader::new(std::fs::File::open(&p)?);
                let hint = p.extension().and_then(|e| e.to_str()).unwrap_or("m4a").to_string();
                let d = Decoder::builder().with_data(f).with_byte_len(len).with_seekable(true).with_hint(&hint).build()?;
                Ok(Box::new(d))
            }
            Input::Url { url, headers, size, mime, .. } => {
                let src = HttpSource::open(url, headers, size)?;
                self.status.lock().download = Some(src.shared());
                src.wait_start(Duration::from_secs(25)).map_err(anyhow::Error::msg)?;
                if self.generation.load(Ordering::SeqCst) != my_gen {
                    anyhow::bail!("superseded");
                }
                let len = src.wait_len(Duration::from_secs(10));
                let mut b = Decoder::builder().with_data(src).with_seekable(true).with_mime_type(&mime).with_hint(if mime.contains("webm") { "webm" } else { "m4a" });
                if let Some(l) = len {
                    b = b.with_byte_len(l);
                }
                Ok(Box::new(b.build()?))
            }
        }
    }

    pub fn play(&self) {
        self.player.play();
    }
    pub fn pause(&self) {
        self.player.pause();
    }
    pub fn is_paused(&self) -> bool {
        self.player.is_paused()
    }
    pub fn has_song(&self) -> bool {
        !self.player.empty()
    }
    /// Song position.
    pub fn position(&self) -> Duration {
        self.player.get_pos()
    }
    pub fn seek(&self, to: Duration) {
        if let Err(e) = self.player.try_seek(to) {
            log::warn!("seek failed: {e}");
        }
    }
    /// 0.0 to 1.0, on a curve that sounds even.
    pub fn set_volume(&self, v: f32) {
        let v = v.clamp(0.0, 1.0);
        *self.volume.lock() = v;
        self.player.set_volume((v * v) as _);
    }
    pub fn volume(&self) -> f32 {
        *self.volume.lock()
    }
    /// True once, when the current song finished by itself.
    pub fn take_ended(&self) -> bool {
        self.ended.swap(false, Ordering::SeqCst)
    }
    pub fn stop(&self) {
        self.generation.fetch_add(1, Ordering::SeqCst);
        self.player.clear();
    }
}
