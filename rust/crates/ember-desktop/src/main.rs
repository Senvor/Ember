//! Ember 2 desktop: a GPUI app (Zed's GPU UI framework) on top of ember-core.

mod app;
mod assets;
mod audio;
mod covers;
mod discord;
mod http_source;
mod mediakeys;
mod pool;
mod shots;
mod theme;
mod updater;
mod view;

use std::borrow::Cow;
use std::sync::Arc;

use gpui::prelude::*;
use gpui::{App, KeyBinding, TitlebarOptions, WindowOptions};

use app::*;

/// Ctrl on Windows and Linux, Cmd on macOS.
macro_rules! m {
    ($k:literal) => {
        if cfg!(target_os = "macos") { concat!("cmd-", $k) } else { concat!("ctrl-", $k) }
    };
}

fn main() {
    env_logger::Builder::from_env(env_logger::Env::default().default_filter_or("warn,rustypipe=off,ember_desktop=info,ember_core=info")).init();
    let core = match ember_core::Core::new() {
        Ok(c) => Arc::new(c),
        Err(e) => {
            eprintln!("Ember couldn't start: {e:#}");
            std::process::exit(1);
        }
    };
    gpui_platform::application().with_assets(assets::Assets).run(move |cx: &mut App| {
        let fonts: Vec<Cow<'static, [u8]>> = assets::FONTS.iter().map(|f| Cow::Borrowed(*f)).collect();
        if let Err(e) = cx.text_system().add_fonts(fonts) {
            log::warn!("couldn't load fonts: {e:#}");
        }
        let mac = cfg!(target_os = "macos");
        cx.bind_keys([
            KeyBinding::new("f11", ToggleFullscreen, None),
            KeyBinding::new("escape", Escape, None),
            KeyBinding::new("space", PlayPause, None),
            KeyBinding::new(m!("right"), NextTrack, None),
            KeyBinding::new(m!("left"), PrevTrack, None),
            KeyBinding::new("right", SeekForward, None),
            KeyBinding::new("left", SeekBack, None),
            KeyBinding::new(m!("up"), VolumeUp, None),
            KeyBinding::new(m!("down"), VolumeDown, None),
            KeyBinding::new(m!("n"), ToggleNowPlaying, None),
            KeyBinding::new(m!("r"), RefreshHome, None),
            KeyBinding::new("f5", RefreshHome, None),
            KeyBinding::new(m!("q"), Quit, None),
        ]);
        if mac {
            cx.bind_keys([KeyBinding::new("ctrl-cmd-f", ToggleFullscreen, None)]);
        }
        let opts = WindowOptions {
            window_bounds: Some(initial_bounds(cx)),
            titlebar: Some(TitlebarOptions { title: Some("Ember".into()), ..Default::default() }),
            app_id: Some("ember".into()),
            window_min_size: Some(gpui::size(gpui::px(720.), gpui::px(520.))),
            ..Default::default()
        };
        let core = core.clone();
        cx.open_window(opts, move |window, cx| {
            let view = cx.new(|cx| EmberApp::new(core, window, cx));
            shots::maybe_start(view.clone(), window, cx);
            view
        })
        .detach_and_log_err(cx);
        cx.on_window_closed(|cx, _| {
            if cx.windows().is_empty() {
                cx.quit();
            }
        })
        .detach();
        cx.activate(true);
    });
}
