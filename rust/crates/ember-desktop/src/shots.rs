//! Scripted runs for screenshots and CI smoke tests.
//!
//! `EMBER_SCRIPT="wait 4000; play; wait 6000; np; wait 1500; lyrics; theme; quit"`
//! drives the app with no mouse or keyboard. Steps: `wait <ms>`, `play`
//! (play/pause, starts Home's first shelf when nothing is loaded), `next`, `np`
//! (open/close Now Playing), `lyrics`, `upnext`, `theme`, `fullscreen`,
//! `scroll <px>` (Home), `seek <0..1>`, `status` (prints playback state),
//! `quit`. Unset: nothing happens.

use std::time::Duration;

use gpui::{App, Entity, Window, point, px};

use crate::app::{EmberApp, NpTab};

pub fn maybe_start(view: Entity<EmberApp>, window: &mut Window, cx: &mut App) {
    let Ok(script) = std::env::var("EMBER_SCRIPT") else { return };
    let steps: Vec<String> = script.split(';').map(|s| s.trim().to_string()).filter(|s| !s.is_empty()).collect();
    let handle = window.window_handle();
    cx.spawn(async move |cx| {
        for step in steps {
            let (cmd, arg) = step.split_once(' ').map(|(a, b)| (a.to_string(), b.trim().to_string())).unwrap_or((step.clone(), String::new()));
            if cmd == "wait" {
                let ms = arg.parse().unwrap_or(1000);
                cx.background_executor().timer(Duration::from_millis(ms)).await;
                continue;
            }
            eprintln!("[script] {step}");
            let v = view.clone();
            let _ = handle.update(cx, move |_, window, cx| {
                v.update(cx, |app, cx| match cmd.as_str() {
                    "play" => app.toggle_play(cx),
                    "next" => app.next(cx),
                    "np" => {
                        let o = !app.np.open;
                        app.set_np(o, cx)
                    }
                    "lyrics" => app.set_tab(NpTab::Lyrics, cx),
                    "upnext" => app.set_tab(NpTab::UpNext, cx),
                    "theme" => app.toggle_theme(cx),
                    "fullscreen" => app.toggle_fullscreen(window, cx),
                    "scroll" => {
                        let y: f32 = arg.parse().unwrap_or(0.);
                        app.home_scroll.set_offset(point(px(0.), px(-y)));
                        cx.notify();
                    }
                    "seek" => app.seek_frac(arg.parse().unwrap_or(0.)),
                    "status" => {
                        let st = app.engine.status.lock();
                        eprintln!(
                            "[status] track={:?} playing={} pos={:.1}s dur={:?} loading={} error={:?} device={} downloaded={:?}",
                            app.now.as_ref().map(|n| format!("{} - {}", n.track.artist, n.track.title)),
                            app.is_playing(),
                            app.engine.position().as_secs_f32(),
                            st.duration,
                            st.loading,
                            app.now.as_ref().and_then(|n| n.error.clone()),
                            st.device,
                            st.download.as_ref().map(|d| d.progress()),
                        );
                    }
                    "quit" => {
                        app.save_queue();
                        cx.quit()
                    }
                    other => eprintln!("[script] unknown step {other}"),
                });
            });
        }
    })
    .detach();
}
