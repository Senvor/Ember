//! The desktop app's state and behaviour: what's playing, the queue, Home's
//! shelves, covers, window state, and the services (Discord, media keys).
//! Drawing lives in `view.rs`.

use std::cell::Cell;
use std::collections::HashMap;
use std::rc::Rc;
use std::sync::Arc;
use std::time::{Duration, Instant};

use ember_core::home::{Shelf, ShelfKey};
use ember_core::lyrics::Lyrics;
use ember_core::queue::{Queue, Repeat};
use ember_core::storage::{Settings, WindowState};
use ember_core::{Core, Track};
use gpui::{
    App, Bounds, Context, FocusHandle, Image, Pixels, Rgba, ScrollHandle, Window, WindowBounds, actions,
};

use crate::audio::{Engine, Input};
use crate::covers::{self, Cover, Covers};
use crate::discord::{Presence, Rpc};
use crate::mediakeys::{Key, Media};
use crate::pool;
use crate::theme::{Palette, ThemeKind};

actions!(
    ember,
    [
        ToggleFullscreen,
        Escape,
        PlayPause,
        NextTrack,
        PrevTrack,
        ToggleNowPlaying,
        SeekForward,
        SeekBack,
        VolumeUp,
        VolumeDown,
        ToggleTheme,
        RefreshHome,
        Quit
    ]
);

#[derive(Default)]
pub struct ShelfState {
    pub loading: bool,
    pub shelf: Option<Shelf>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum NpTab {
    UpNext,
    Lyrics,
}

/// The full-window Now Playing layer.
pub struct NowPlaying {
    /// Drawn at all (also while sliding away).
    pub visible: bool,
    pub open: bool,
    /// Bumped on every open/close so the slide animation restarts.
    pub anim: u64,
    pub tab: NpTab,
}

/// Something dragging a slider.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Drag {
    Seek { np: bool, frac: f32 },
    Volume,
}

pub struct Playing {
    pub track: Track,
    pub liked: bool,
    /// Stream lookup or download in progress.
    pub resolving: bool,
    pub error: Option<String>,
    pub counted: bool,
    pub started_unix: i64,
    pub scrobbled: bool,
}

pub struct EmberApp {
    pub core: Arc<Core>,
    pub engine: Arc<Engine>,
    pub queue: Queue,
    pub settings: Settings,
    pub pal: Palette,
    pub focus: FocusHandle,
    pub shelves: HashMap<ShelfKey, ShelfState>,
    pub home_loaded: Option<Instant>,
    pub covers: Covers,
    /// Blurred backdrop and accent colour of the playing song's cover.
    pub backdrop: Option<(String, Arc<Image>, Rgba)>,
    pub now: Option<Playing>,
    pub np: NowPlaying,
    pub drag: Option<Drag>,
    pub seek_bounds: Rc<Cell<Bounds<Pixels>>>,
    pub np_seek_bounds: Rc<Cell<Bounds<Pixels>>>,
    pub vol_bounds: Rc<Cell<Bounds<Pixels>>>,
    pub lyrics: Option<(String, Option<Lyrics>)>,
    pub lyrics_scroll: ScrollHandle,
    pub lyrics_line: Option<usize>,
    pub home_scroll: ScrollHandle,
    pub queue_scroll: ScrollHandle,
    pub rpc: Option<Rpc>,
    pub media: Option<Media>,
    pub toast: Option<(String, Instant)>,
    pub update: Option<(String, String)>,
    pub window_state: Option<WindowState>,
    pub window_saved: Instant,
    pub fullscreen: bool,
    pub muted_volume: Option<f32>,
    play_seq: u64,
    last_tick_pos: Duration,
}

pub fn now_unix() -> i64 {
    std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs() as i64).unwrap_or(0)
}

pub fn greeting() -> &'static str {
    use chrono::Timelike;
    match chrono::Local::now().hour() {
        5..=11 => "Good morning",
        12..=16 => "Good afternoon",
        _ => "Good evening",
    }
}

impl EmberApp {
    pub fn new(core: Arc<Core>, window: &mut Window, cx: &mut Context<Self>) -> Self {
        let settings = Settings::load();
        let engine = Engine::new();
        engine.set_volume(settings.volume as f32 / 100.0);
        let focus = cx.focus_handle();
        window.focus(&focus, cx);
        let pal = Palette::get(ThemeKind::from_setting(&settings.theme));
        let rpc = settings.discord.then(Rpc::start);
        #[cfg(target_os = "windows")]
        let hwnd = {
            use raw_window_handle::{HasWindowHandle, RawWindowHandle};
            match window.window_handle().map(|h| h.as_raw()) {
                Ok(RawWindowHandle::Win32(h)) => Some(h.hwnd.get() as *mut std::ffi::c_void),
                _ => None,
            }
        };
        #[cfg(not(target_os = "windows"))]
        let hwnd = None;
        let media = Media::start(hwnd);
        let mut queue = Queue::new();
        // Pick up where you left off: last queue, paused.
        let saved_queue = settings.queue.clone();
        let window_state = settings.window;
        cx.observe_window_bounds(window, |this, window, cx| this.on_bounds(window, cx)).detach();
        let mut app = Self {
            core,
            engine,
            queue: Queue::new(),
            settings,
            pal,
            focus,
            shelves: HashMap::new(),
            home_loaded: None,
            covers: Covers::default(),
            backdrop: None,
            now: None,
            np: NowPlaying { visible: false, open: false, anim: 0, tab: NpTab::UpNext },
            drag: None,
            seek_bounds: Rc::new(Cell::new(Bounds::default())),
            np_seek_bounds: Rc::new(Cell::new(Bounds::default())),
            vol_bounds: Rc::new(Cell::new(Bounds::default())),
            lyrics: None,
            lyrics_scroll: ScrollHandle::new(),
            lyrics_line: None,
            home_scroll: ScrollHandle::new(),
            queue_scroll: ScrollHandle::new(),
            rpc,
            media,
            toast: None,
            update: None,
            window_state,
            window_saved: Instant::now(),
            fullscreen: window.is_fullscreen(),
            muted_volume: None,
            play_seq: 0,
            last_tick_pos: Duration::ZERO,
        };
        if !saved_queue.is_empty() {
            queue.play_list(saved_queue, 0);
            app.queue = queue;
            if let Some(t) = app.queue.current().cloned() {
                // Shown paused; the stream is looked up when you press Play.
                let liked = app.core.taste.is_liked(&t.id);
                app.now = Some(Playing { track: t.clone(), liked, resolving: false, error: None, counted: false, started_unix: now_unix(), scrobbled: false });
                app.load_backdrop(&t, cx);
            }
        }
        app.load_home(false, cx);
        app.start_ticker(cx);
        app.check_update(cx);
        app
    }

    // ---------- background helpers ----------

    /// Run blocking work on a network worker, then `done` on the UI thread.
    pub fn bg<T: Send + 'static>(
        &mut self,
        cx: &mut Context<Self>,
        work: impl FnOnce() -> T + Send + 'static,
        done: impl FnOnce(&mut Self, T, &mut Context<Self>) + 'static,
    ) {
        let rx = pool::net(work);
        cx.spawn(async move |this, cx| {
            if let Ok(v) = rx.await {
                let _ = this.update(cx, |app, cx| done(app, v, cx));
            }
        })
        .detach();
    }

    fn start_ticker(&mut self, cx: &mut Context<Self>) {
        cx.spawn(async move |this, cx| loop {
            cx.background_executor().timer(Duration::from_millis(100)).await;
            if this.update(cx, |app, cx| app.tick(cx)).is_err() {
                break;
            }
        })
        .detach();
    }

    fn check_update(&mut self, cx: &mut Context<Self>) {
        self.bg(cx, || crate::updater::check(ember_core::VERSION), |app, res, cx| {
            app.update = res;
            cx.notify();
        });
    }

    // ---------- Home ----------

    pub fn load_home(&mut self, force: bool, cx: &mut Context<Self>) {
        if !force && self.home_loaded.is_some_and(|t| t.elapsed() < Duration::from_secs(600)) {
            return;
        }
        self.home_loaded = Some(Instant::now());
        if force {
            self.core.taste.drop_mixes();
        }
        let mut keys = vec![ShelfKey::Daily];
        keys.extend(ShelfKey::SHELVES);
        for key in keys {
            let st = self.shelves.entry(key).or_default();
            st.loading = true;
            let home = self.core.home.clone();
            self.bg(cx, move || home.shelf(key), move |app, shelf, cx| {
                let st = app.shelves.entry(key).or_default();
                st.loading = false;
                st.shelf = Some(shelf);
                cx.notify();
            });
        }
        cx.notify();
    }

    pub fn home_busy(&self) -> bool {
        self.shelves.values().any(|s| s.loading)
    }

    pub fn shelf(&self, key: ShelfKey) -> Option<&Shelf> {
        self.shelves.get(&key).and_then(|s| s.shelf.as_ref())
    }

    pub fn play_shelf(&mut self, key: ShelfKey, start: usize, shuffle: bool, cx: &mut Context<Self>) {
        let Some(sh) = self.shelf(key) else { return };
        let tracks = sh.play_all.clone();
        if tracks.is_empty() {
            return;
        }
        self.queue.set_shuffle(false);
        self.queue.play_list(tracks, start);
        if shuffle {
            self.queue.set_shuffle(true);
        }
        if let Some(t) = self.queue.current().cloned() {
            self.prepare(t, true, cx);
        }
        self.save_queue();
    }

    /// Play all of one artist from the top artists shelf: their most played songs.
    pub fn play_artist(&mut self, ix: usize, cx: &mut Context<Self>) {
        let Some(sh) = self.shelf(ShelfKey::Artists) else { return };
        let Some(a) = sh.artists.get(ix).cloned() else { return };
        let mine = self.core.taste.artists_songs(std::slice::from_ref(&a), 20);
        if mine.is_empty() {
            return;
        }
        self.queue.play_list(mine, 0);
        if let Some(t) = self.queue.current().cloned() {
            self.prepare(t, true, cx);
        }
        self.save_queue();
    }

    // ---------- covers ----------

    /// The cover at `url`, starting its download the first time it's asked for.
    pub fn cover(&mut self, url: &str, px: u32, cx: &mut Context<Self>) -> Option<Arc<Image>> {
        if url.is_empty() {
            return None;
        }
        let key = format!("{px}|{url}");
        match self.covers.map.get(&key) {
            Some(Cover::Ready(i)) => return Some(i.clone()),
            Some(_) => return None,
            None => {}
        }
        self.covers.map.insert(key.clone(), Cover::Loading);
        let u = url.to_string();
        let rx = pool::img(move || covers::fetch(&u).and_then(|b| covers::square(&b, px)));
        cx.spawn(async move |this, cx| {
            let res = rx.await;
            let _ = this.update(cx, |app, cx| {
                let c = match res {
                    Ok(Ok(img)) => Cover::Ready(img),
                    _ => Cover::Failed,
                };
                app.covers.map.insert(key, c);
                cx.notify();
            });
        })
        .detach();
        None
    }

    fn load_backdrop(&mut self, t: &Track, cx: &mut Context<Self>) {
        if self.backdrop.as_ref().is_some_and(|b| b.0 == t.id) {
            return;
        }
        let url = t.art(544);
        let id = t.id.clone();
        let rx = pool::img(move || covers::fetch(&url).and_then(|b| covers::backdrop(&b)));
        cx.spawn(async move |this, cx| {
            if let Ok(Ok((img, accent))) = rx.await {
                let _ = this.update(cx, |app, cx| {
                    if app.now.as_ref().is_some_and(|n| n.track.id == id) {
                        app.backdrop = Some((id, img, accent));
                        cx.notify();
                    }
                });
            }
        })
        .detach();
    }

    // ---------- playback ----------

    /// Get a song ready: look up its stream and start it (or load it paused).
    pub fn prepare(&mut self, t: Track, autoplay: bool, cx: &mut Context<Self>) {
        // An early skip counts against the song you skipped.
        if let Some(prev) = &self.now {
            if autoplay && !prev.counted && prev.track.id != t.id && self.engine.position() < Duration::from_secs(15) && self.engine.position() > Duration::from_millis(500) {
                self.core.taste.skipped(&prev.track);
            }
        }
        self.play_seq += 1;
        let seq = self.play_seq;
        self.engine.stop();
        let liked = self.core.taste.is_liked(&t.id);
        self.now = Some(Playing { track: t.clone(), liked, resolving: true, error: None, counted: false, started_unix: now_unix(), scrobbled: false });
        self.lyrics = None;
        self.lyrics_line = None;
        self.load_backdrop(&t, cx);
        if self.np.open && self.np.tab == NpTab::Lyrics {
            self.load_lyrics(cx);
        }
        let saved = ember_core::storage::load_saved().into_iter().find(|(k, _)| *k == t.id).map(|(_, s)| s.file);
        let resolver = self.core.resolver.clone();
        let id = t.id.clone();
        let normalize = self.settings.normalize;
        self.bg(cx, move || {
            if let Some(f) = saved {
                return Ok((Input::File(f.into()), 0.0));
            }
            resolver.resolve(&id).map(|s| {
                let gain = if normalize { ember_core::stream::gain_for(s.loudness_db) } else { 0.0 };
                (Input::Url { url: s.url, headers: s.headers, size: s.size, mime: s.mime, duration: s.duration_ms.map(Duration::from_millis) }, gain)
            })
        }, move |app, res, cx| {
            if seq != app.play_seq {
                return; // another song was picked meanwhile
            }
            match res {
                Ok((input, gain)) => {
                    app.engine.load(input, gain, None, autoplay);
                    if let Some(n) = &mut app.now {
                        n.started_unix = now_unix();
                    }
                    app.prefetch_next(cx);
                }
                Err(e) => {
                    let msg = format!("{e:#}");
                    log::error!("{msg}");
                    if let Some(n) = &mut app.now {
                        n.resolving = false;
                        n.error = Some("Couldn't play this song".into());
                    }
                    app.show_toast("Couldn't play this song. Check your connection", cx);
                }
            }
            cx.notify();
        });
        cx.notify();
    }

    fn prefetch_next(&mut self, cx: &mut Context<Self>) {
        if let Some(next) = self.queue.upcoming().first().cloned() {
            let r = self.core.resolver.clone();
            self.bg(cx, move || { let _ = r.resolve(&next.id); }, |_, _, _| {});
        }
    }

    pub fn is_playing(&self) -> bool {
        self.now.is_some() && self.engine.has_song() && !self.engine.is_paused()
    }

    pub fn is_loading(&self) -> bool {
        self.now.as_ref().is_some_and(|n| n.resolving)
    }

    pub fn toggle_play(&mut self, cx: &mut Context<Self>) {
        let Some(n) = &self.now else {
            // Nothing loaded yet: start Home's first shelf.
            if let Some(k) = [ShelfKey::Daily, ShelfKey::Picks].into_iter().find(|k| self.shelf(*k).is_some_and(|s| !s.play_all.is_empty())) {
                self.play_shelf(k, 0, false, cx);
            }
            return;
        };
        if n.error.is_some() {
            let t = n.track.clone();
            self.core.resolver.invalidate(&t.id);
            self.prepare(t, true, cx);
            return;
        }
        if !self.engine.has_song() && !n.resolving {
            let t = n.track.clone();
            self.prepare(t, true, cx);
            return;
        }
        if self.engine.is_paused() {
            self.engine.play();
        } else {
            self.engine.pause();
        }
        cx.notify();
    }

    pub fn next(&mut self, cx: &mut Context<Self>) {
        match self.queue.next(false).cloned() {
            Some(t) => self.prepare(t, true, cx),
            None => self.autoplay(cx),
        }
        self.save_queue();
    }

    pub fn prev(&mut self, cx: &mut Context<Self>) {
        // Past a few seconds, Previous restarts the song (like every player).
        if self.engine.position() > Duration::from_secs(4) {
            self.engine.seek(Duration::ZERO);
            cx.notify();
            return;
        }
        if let Some(t) = self.queue.prev().cloned() {
            self.prepare(t, true, cx);
        }
    }

    pub fn jump(&mut self, ix: usize, cx: &mut Context<Self>) {
        if let Some(t) = self.queue.jump(ix).cloned() {
            self.prepare(t, true, cx);
            self.save_queue();
        }
    }

    /// The queue ran out: pull related songs (YouTube Music radio, or similar
    /// artists when YouTube refuses radio) and keep going.
    fn autoplay(&mut self, cx: &mut Context<Self>) {
        let Some(cur) = self.now.as_ref().map(|n| n.track.clone()) else { return };
        let ytm = self.core.ytm.clone();
        let home = self.core.home.clone();
        self.bg(cx, move || {
            let r = ytm.related(&cur.id, 15).unwrap_or_default();
            if r.len() >= 3 { r } else { home.similar_to(&cur) }
        }, |app, more, cx| {
            if app.queue.extend_autoplay(more) > 0 {
                if let Some(t) = app.queue.next(false).cloned() {
                    app.prepare(t, true, cx);
                }
            } else {
                app.show_toast("That's the end of the queue", cx);
            }
            app.save_queue();
        });
    }

    pub fn seek_frac(&mut self, frac: f32) {
        if let Some(d) = self.duration() {
            self.engine.seek(d.mul_f32(frac.clamp(0.0, 1.0)));
            if let Some(n) = &mut self.now {
                n.started_unix = now_unix() - (d.as_secs_f32() * frac) as i64;
            }
        }
    }

    pub fn seek_by(&mut self, secs: f32) {
        let p = self.engine.position().as_secs_f32() + secs;
        let d = self.duration().map(|d| d.as_secs_f32()).unwrap_or(f32::MAX);
        self.engine.seek(Duration::from_secs_f32(p.clamp(0.0, (d - 1.0).max(0.0))));
    }

    pub fn duration(&self) -> Option<Duration> {
        self.engine.status.lock().duration.or_else(|| {
            let s = self.now.as_ref()?.track.seconds();
            (s > 0).then(|| Duration::from_secs(s as u64))
        })
    }

    pub fn position(&self) -> Duration {
        if self.now.as_ref().is_some_and(|n| n.resolving) {
            return Duration::ZERO;
        }
        self.engine.position()
    }

    pub fn set_volume(&mut self, v: f32) {
        self.engine.set_volume(v);
        self.muted_volume = None;
        self.settings.volume = (v * 100.0).round() as i64;
    }

    pub fn toggle_mute(&mut self) {
        match self.muted_volume.take() {
            Some(v) => self.engine.set_volume(v),
            None => {
                self.muted_volume = Some(self.engine.volume().max(0.05));
                self.engine.set_volume(0.0);
            }
        }
        self.save_settings();
    }

    pub fn toggle_like(&mut self, cx: &mut Context<Self>) {
        if let Some(n) = &mut self.now {
            n.liked = self.core.taste.toggle_like(&n.track);
            cx.notify();
        }
    }

    pub fn toggle_shuffle(&mut self, cx: &mut Context<Self>) {
        let on = !self.queue.shuffle;
        self.queue.set_shuffle(on);
        self.save_queue();
        cx.notify();
    }

    pub fn cycle_repeat(&mut self, cx: &mut Context<Self>) {
        self.queue.repeat = self.queue.repeat.cycle();
        cx.notify();
    }

    pub fn repeat(&self) -> Repeat {
        self.queue.repeat
    }

    /// Runs ten times a second: song end, play counting, scrobbles, media keys, presence.
    fn tick(&mut self, cx: &mut Context<Self>) {
        if let Some(m) = &self.media {
            for k in m.poll() {
                match k {
                    Key::Play => self.engine.play(),
                    Key::Pause => self.engine.pause(),
                    Key::Toggle => self.toggle_play(cx),
                    Key::Next => self.next(cx),
                    Key::Previous => self.prev(cx),
                    Key::Seek(s) => self.engine.seek(Duration::from_secs_f64(s)),
                }
                cx.notify();
            }
        }
        if self.engine.take_ended() {
            match self.queue.next(true).cloned() {
                Some(t) => self.prepare(t, true, cx),
                None => self.autoplay(cx),
            }
        }
        let status_loading = self.engine.status.lock().loading;
        let err = self.engine.status.lock().error.take();
        let pos = self.engine.position();
        if let Some(n) = &mut self.now {
            if n.resolving && !status_loading && self.engine.has_song() {
                n.resolving = false;
            }
            if let Some(e) = err {
                n.resolving = false;
                n.error = Some("Couldn't play this song".into());
                self.core.resolver.invalidate(&n.track.id);
                log::error!("playback: {e}");
                self.toast = Some(("Couldn't play this song".into(), Instant::now()));
            }
            // Past 30 seconds a play counts toward your taste.
            if !n.counted && pos >= Duration::from_secs(30) {
                n.counted = true;
                self.core.taste.played(&n.track);
                let t = n.track.clone();
                std::thread::spawn(move || ember_core::lastfm::now_playing(&t));
            }
            let len = self.engine.status.lock().duration.map(|d| d.as_secs() as u32).unwrap_or(n.track.seconds());
            if !n.scrobbled && ember_core::lastfm::should_scrobble(pos.as_secs_f64(), len) {
                n.scrobbled = true;
                let (t, at) = (n.track.clone(), n.started_unix);
                std::thread::spawn(move || ember_core::lastfm::scrobble(&t, at));
            }
        }
        // Lyrics follow the song.
        if let (Some((_, Some(ly))), true) = (&self.lyrics, self.np.open) {
            let line = ly.line_at(pos.as_secs_f64());
            if line != self.lyrics_line {
                self.lyrics_line = line;
                if let Some(l) = line {
                    self.lyrics_scroll.scroll_to_item(l.saturating_sub(3));
                }
                cx.notify();
            }
        }
        let playing = self.is_playing();
        if let Some(n) = &self.now {
            let started = playing.then(|| now_unix() - pos.as_secs() as i64);
            let len = self.duration().map(|d| d.as_secs() as i64);
            if let Some(r) = &mut self.rpc {
                r.set(Some(Presence { title: n.track.title.clone(), artist: n.track.artist.clone(), cover: n.track.art(544), started, length: len }));
            }
            let dur = self.duration();
            if let Some(m) = &mut self.media {
                m.update(&n.track.title, &n.track.artist, &n.track.art(544), playing, pos, dur);
            }
        }
        if self.toast.as_ref().is_some_and(|t| t.1.elapsed() > Duration::from_secs(4)) {
            self.toast = None;
            cx.notify();
        }
        // Redraw while the clock moves (progress bar), or a song is loading (spinner).
        if (playing && pos.as_millis() / 250 != self.last_tick_pos.as_millis() / 250) || self.is_loading() || self.drag.is_some() {
            cx.notify();
        }
        self.last_tick_pos = pos;
    }

    pub fn show_toast(&mut self, msg: &str, cx: &mut Context<Self>) {
        self.toast = Some((msg.to_string(), Instant::now()));
        cx.notify();
    }

    // ---------- Now Playing ----------

    pub fn set_np(&mut self, open: bool, cx: &mut Context<Self>) {
        if open == self.np.open || (open && self.now.is_none()) {
            return;
        }
        self.np.open = open;
        self.np.anim += 1;
        if open {
            self.np.visible = true;
            if self.np.tab == NpTab::Lyrics {
                self.load_lyrics(cx);
            }
        } else {
            let anim = self.np.anim;
            cx.spawn(async move |this, cx| {
                cx.background_executor().timer(crate::view::NP_SLIDE).await;
                let _ = this.update(cx, |app, cx| {
                    if app.np.anim == anim {
                        app.np.visible = false;
                        cx.notify();
                    }
                });
            })
            .detach();
        }
        cx.notify();
    }

    pub fn set_tab(&mut self, tab: NpTab, cx: &mut Context<Self>) {
        self.np.tab = tab;
        if tab == NpTab::Lyrics {
            self.load_lyrics(cx);
        }
        cx.notify();
    }

    pub fn load_lyrics(&mut self, cx: &mut Context<Self>) {
        let Some(t) = self.now.as_ref().map(|n| n.track.clone()) else { return };
        if self.lyrics.as_ref().is_some_and(|l| l.0 == t.id) {
            return;
        }
        self.lyrics = Some((t.id.clone(), None));
        let id = t.id.clone();
        self.bg(cx, move || ember_core::lyrics::get(&t), move |app, res, cx| {
            if app.lyrics.as_ref().is_some_and(|l| l.0 == id) {
                app.lyrics = Some((id, Some(res.unwrap_or_default())));
                app.lyrics_line = None;
                cx.notify();
            }
        });
    }

    // ---------- theme, window, settings ----------

    pub fn toggle_theme(&mut self, cx: &mut Context<Self>) {
        let next = if self.pal.kind == ThemeKind::Dark { ThemeKind::Glass } else { ThemeKind::Dark };
        self.pal = Palette::get(next);
        self.settings.theme = next.setting().into();
        self.save_settings();
        cx.notify();
    }

    pub fn toggle_fullscreen(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        window.toggle_fullscreen();
        self.fullscreen = !self.fullscreen;
        cx.notify();
    }

    fn on_bounds(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let wb = window.window_bounds();
        let (b, maximized, fullscreen) = match wb {
            WindowBounds::Windowed(b) => (b, false, false),
            WindowBounds::Maximized(b) => (b, true, false),
            WindowBounds::Fullscreen(b) => (b, false, true),
        };
        self.fullscreen = fullscreen || window.is_fullscreen();
        let ws = WindowState {
            x: f32::from(b.origin.x),
            y: f32::from(b.origin.y),
            width: f32::from(b.size.width),
            height: f32::from(b.size.height),
            maximized,
            fullscreen: self.fullscreen,
        };
        if self.window_state != Some(ws) {
            self.window_state = Some(ws);
            // Save at most twice a second while the window is being dragged.
            if self.window_saved.elapsed() > Duration::from_millis(500) {
                self.save_settings();
            } else {
                cx.spawn(async move |this, cx| {
                    cx.background_executor().timer(Duration::from_millis(600)).await;
                    let _ = this.update(cx, |app, _| app.save_settings());
                })
                .detach();
            }
        }
        cx.notify();
    }

    pub fn save_settings(&mut self) {
        self.settings.window = self.window_state;
        self.settings.volume = (self.muted_volume.unwrap_or(self.engine.volume()) * 100.0).round() as i64;
        self.window_saved = Instant::now();
        if let Err(e) = self.settings.save() {
            log::warn!("couldn't save settings: {e}");
        }
    }

    pub fn save_queue(&mut self) {
        // Keep the queue from the current song on, so next launch starts there.
        let from = self.queue.position().unwrap_or(0);
        self.settings.queue = self.queue.items().iter().skip(from).take(200).cloned().collect();
        self.save_settings();
    }
}

/// Where to open the window: the saved place if it's still on a screen.
pub fn initial_bounds(cx: &App) -> WindowBounds {
    use gpui::{point, px, size};
    let s = Settings::load();
    let default = Bounds::centered(None, size(px(1280.), px(800.)), cx);
    let Some(w) = s.window else { return WindowBounds::Windowed(default) };
    let b = Bounds { origin: point(px(w.x), px(w.y)), size: size(px(w.width.max(720.)), px(w.height.max(520.))) };
    let on_screen = cx.displays().iter().any(|d| {
        let db = d.bounds();
        b.origin.x + px(80.) < db.origin.x + db.size.width && b.origin.x + b.size.width > db.origin.x + px(80.)
            && b.origin.y >= db.origin.y - px(10.) && b.origin.y < db.origin.y + db.size.height - px(80.)
    });
    let b = if on_screen { b } else { Bounds::centered(None, b.size, cx) };
    if w.fullscreen {
        WindowBounds::Fullscreen(b)
    } else if w.maximized {
        WindowBounds::Maximized(b)
    } else {
        WindowBounds::Windowed(b)
    }
}
