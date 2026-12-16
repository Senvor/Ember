//! A few worker threads for blocking work (network, decoding images), with
//! results handed back to the UI through a oneshot channel.

use std::sync::OnceLock;

use crossbeam_channel::{Sender, unbounded};

type Job = Box<dyn FnOnce() + Send + 'static>;

fn sender(lane: usize) -> &'static Sender<Job> {
    static NET: OnceLock<Sender<Job>> = OnceLock::new();
    static IMG: OnceLock<Sender<Job>> = OnceLock::new();
    let cell = if lane == 0 { &NET } else { &IMG };
    cell.get_or_init(|| {
        let (tx, rx) = unbounded::<Job>();
        let n = if lane == 0 { 8 } else { 4 };
        for i in 0..n {
            let rx = rx.clone();
            std::thread::Builder::new()
                .name(format!("ember-{}-{i}", if lane == 0 { "net" } else { "img" }))
                .spawn(move || {
                    while let Ok(job) = rx.recv() {
                        let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(job));
                    }
                })
                .expect("worker");
        }
        tx
    })
}

/// Run `f` on a network worker; await the result.
pub fn net<T: Send + 'static>(f: impl FnOnce() -> T + Send + 'static) -> futures::channel::oneshot::Receiver<T> {
    run(0, f)
}

/// Run `f` on an image worker (covers never wait behind a slow search).
pub fn img<T: Send + 'static>(f: impl FnOnce() -> T + Send + 'static) -> futures::channel::oneshot::Receiver<T> {
    run(1, f)
}

fn run<T: Send + 'static>(lane: usize, f: impl FnOnce() -> T + Send + 'static) -> futures::channel::oneshot::Receiver<T> {
    let (tx, rx) = futures::channel::oneshot::channel();
    let _ = sender(lane).send(Box::new(move || {
        let _ = tx.send(f());
    }));
    rx
}
