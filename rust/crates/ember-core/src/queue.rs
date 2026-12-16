//! The play queue: what's playing, what's next, shuffle and repeat.
//!
//! Shuffle mixes up only what's next (the song playing stays put) and turning it
//! off puts the rest back in the order you added it. Repeat goes through the
//! queue again, or loops one song.

use rand::seq::SliceRandom;
use serde::{Deserialize, Serialize};

use crate::model::Track;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum Repeat {
    #[default]
    Off,
    All,
    One,
}

impl Repeat {
    pub fn cycle(self) -> Self {
        match self {
            Repeat::Off => Repeat::All,
            Repeat::All => Repeat::One,
            Repeat::One => Repeat::Off,
        }
    }
}

#[derive(Debug, Clone, Default)]
pub struct Queue {
    items: Vec<Track>,
    pos: Option<usize>,
    pub shuffle: bool,
    pub repeat: Repeat,
    /// Order of the songs before shuffle, to restore it.
    unshuffled: Vec<Track>,
}

impl Queue {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn items(&self) -> &[Track] {
        &self.items
    }
    pub fn len(&self) -> usize {
        self.items.len()
    }
    pub fn is_empty(&self) -> bool {
        self.items.is_empty()
    }
    pub fn position(&self) -> Option<usize> {
        self.pos
    }
    pub fn current(&self) -> Option<&Track> {
        self.pos.and_then(|p| self.items.get(p))
    }
    /// What plays after the current song.
    pub fn upcoming(&self) -> &[Track] {
        match self.pos {
            Some(p) if p + 1 <= self.items.len() => &self.items[p + 1..],
            None => &self.items,
            _ => &[],
        }
    }

    /// Replace the queue with `tracks` and start at `start`.
    pub fn play_list(&mut self, tracks: Vec<Track>, start: usize) -> Option<&Track> {
        self.items = tracks;
        self.unshuffled = self.items.clone();
        if self.items.is_empty() {
            self.pos = None;
            return None;
        }
        self.pos = Some(start.min(self.items.len() - 1));
        if self.shuffle {
            self.shuffle_rest();
        }
        self.current()
    }

    /// Start one song now, keeping the rest of the queue after it.
    pub fn play_now(&mut self, t: Track) -> Option<&Track> {
        let at = self.pos.map(|p| p + 1).unwrap_or(0).min(self.items.len());
        self.items.insert(at, t.clone());
        self.unshuffled.push(t);
        self.pos = Some(at);
        self.current()
    }

    /// Add to the end.
    pub fn add(&mut self, t: Track) {
        self.unshuffled.push(t.clone());
        self.items.push(t);
        if self.pos.is_none() && self.items.len() == 1 {
            // nothing was playing: the queue is ready, but nothing starts by itself
        }
    }

    /// Add right after the current song.
    pub fn play_next(&mut self, t: Track) {
        let at = self.pos.map(|p| p + 1).unwrap_or(0).min(self.items.len());
        self.unshuffled.push(t.clone());
        self.items.insert(at, t);
    }

    /// Append autoplay songs, skipping ones already queued.
    pub fn extend_autoplay(&mut self, tracks: Vec<Track>) -> usize {
        let mut n = 0;
        for t in tracks {
            if !t.id.is_empty() && !self.items.iter().any(|x| x.id == t.id) {
                self.add(t);
                n += 1;
            }
        }
        n
    }

    pub fn remove(&mut self, i: usize) -> Option<Track> {
        if i >= self.items.len() {
            return None;
        }
        let t = self.items.remove(i);
        if let Some(j) = self.unshuffled.iter().position(|x| x.id == t.id) {
            self.unshuffled.remove(j);
        }
        self.pos = match self.pos {
            Some(p) if i < p => Some(p - 1),
            Some(p) if i == p => {
                if self.items.is_empty() { None } else { Some(p.min(self.items.len() - 1)) }
            }
            other => other,
        };
        Some(t)
    }

    pub fn move_item(&mut self, from: usize, to: usize) {
        if from >= self.items.len() || to >= self.items.len() || from == to {
            return;
        }
        let t = self.items.remove(from);
        self.items.insert(to, t);
        if let Some(p) = self.pos {
            self.pos = Some(if p == from {
                to
            } else if from < p && to >= p {
                p - 1
            } else if from > p && to <= p {
                p + 1
            } else {
                p
            });
        }
    }

    /// Clear what's next, keeping the song playing.
    pub fn clear_upcoming(&mut self) {
        match self.pos {
            Some(p) => {
                let cur = self.items[p].clone();
                self.items = vec![cur.clone()];
                self.unshuffled = vec![cur];
                self.pos = Some(0);
            }
            None => {
                self.items.clear();
                self.unshuffled.clear();
            }
        }
    }

    pub fn jump(&mut self, i: usize) -> Option<&Track> {
        if i < self.items.len() {
            self.pos = Some(i);
        }
        self.current()
    }

    /// The next song. `auto` is true when the current one finished by itself
    /// (repeat-one loops it); a press on Next always moves on.
    /// Returns None at the end of the queue with repeat off: time for autoplay.
    pub fn next(&mut self, auto: bool) -> Option<&Track> {
        if self.items.is_empty() {
            return None;
        }
        if auto && self.repeat == Repeat::One && self.pos.is_some() {
            return self.current();
        }
        let p = self.pos.map(|p| p + 1).unwrap_or(0);
        if p < self.items.len() {
            self.pos = Some(p);
            return self.current();
        }
        if self.repeat != Repeat::Off {
            self.pos = Some(0);
            return self.current();
        }
        None
    }

    /// The previous song (the caller restarts the current one instead when it
    /// has played for more than a few seconds).
    pub fn prev(&mut self) -> Option<&Track> {
        match self.pos {
            Some(0) if self.repeat == Repeat::All && !self.items.is_empty() => {
                self.pos = Some(self.items.len() - 1);
            }
            Some(p) if p > 0 => self.pos = Some(p - 1),
            _ => {}
        }
        self.current()
    }

    pub fn set_shuffle(&mut self, on: bool) {
        if on == self.shuffle {
            return;
        }
        self.shuffle = on;
        if on {
            self.unshuffled = self.items.clone();
            self.shuffle_rest();
        } else {
            // Put what's next back in the order it was added, after the current song.
            let cur = self.current().cloned();
            let played: Vec<Track> = match self.pos {
                Some(p) => self.items[..=p].to_vec(),
                None => vec![],
            };
            let played_ids: std::collections::HashSet<String> = played.iter().map(|t| t.id.clone()).collect();
            let rest: Vec<Track> = self.unshuffled.iter().filter(|t| !played_ids.contains(&t.id)).cloned().collect();
            let mut items = played;
            items.extend(rest);
            self.items = items;
            self.pos = cur.and_then(|c| self.items.iter().position(|t| t.id == c.id));
        }
    }

    fn shuffle_rest(&mut self) {
        let from = self.pos.map(|p| p + 1).unwrap_or(0);
        if from < self.items.len() {
            self.items[from..].shuffle(&mut rand::rng());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::taste::tests::tr;

    fn q(n: usize) -> Queue {
        let mut q = Queue::new();
        q.play_list((0..n).map(|i| tr(&format!("t{i}"), "A", "")).collect(), 0);
        q
    }
    fn id(t: Option<&Track>) -> String {
        t.map(|t| t.id.clone()).unwrap_or_default()
    }

    #[test]
    fn next_prev_and_end() {
        let mut q = q(3);
        assert_eq!(id(q.current()), "t0");
        assert_eq!(id(q.next(false)), "t1");
        assert_eq!(id(q.next(true)), "t2");
        assert!(q.next(true).is_none(), "end of queue with repeat off");
        assert_eq!(id(q.prev()), "t1");
        assert_eq!(q.upcoming().len(), 1);
    }

    #[test]
    fn repeat_modes() {
        let mut q = q(2);
        q.repeat = Repeat::One;
        assert_eq!(id(q.next(true)), "t0", "repeat one loops when the song ends");
        assert_eq!(id(q.next(false)), "t1", "but Next moves on");
        q.repeat = Repeat::All;
        assert_eq!(id(q.next(true)), "t0", "repeat all wraps");
        assert_eq!(id(q.prev()), "t1", "and wraps backwards");
        assert_eq!(Repeat::Off.cycle().cycle().cycle(), Repeat::Off);
    }

    #[test]
    fn add_play_next_remove_move() {
        let mut q = q(3);
        q.play_next(tr("n", "A", ""));
        assert_eq!(q.items()[1].id, "n");
        q.add(tr("e", "A", ""));
        assert_eq!(q.items().last().unwrap().id, "e");
        q.next(false); // now on n (index 1)
        q.remove(0);
        assert_eq!(id(q.current()), "n");
        assert_eq!(q.position(), Some(0));
        q.move_item(0, 2);
        assert_eq!(id(q.current()), "n");
        assert_eq!(q.position(), Some(2));
        q.clear_upcoming();
        assert_eq!(q.len(), 1);
        assert_eq!(id(q.current()), "n");
    }

    #[test]
    fn shuffle_keeps_current_and_restores_order() {
        let mut q = q(30);
        q.next(false);
        q.set_shuffle(true);
        assert_eq!(id(q.current()), "t1");
        assert_eq!(q.len(), 30);
        let order: Vec<_> = q.upcoming().iter().map(|t| t.id.clone()).collect();
        let sorted: Vec<_> = (2..30).map(|i| format!("t{i}")).collect();
        assert_ne!(order, sorted, "upcoming got shuffled (1 in 28! chance of a false fail)");
        q.set_shuffle(false);
        let restored: Vec<_> = q.upcoming().iter().map(|t| t.id.clone()).collect();
        assert_eq!(restored, sorted);
        assert_eq!(id(q.current()), "t1");
    }

    #[test]
    fn autoplay_skips_duplicates() {
        let mut q = q(2);
        let n = q.extend_autoplay(vec![tr("t1", "A", ""), tr("x", "A", ""), tr("x", "A", "")]);
        assert_eq!(n, 1);
        assert_eq!(q.len(), 3);
    }

    #[test]
    fn empty_queue() {
        let mut q = Queue::new();
        assert!(q.next(false).is_none());
        assert!(q.prev().is_none());
        assert!(q.play_list(vec![], 0).is_none());
        q.play_now(tr("a", "A", ""));
        assert_eq!(id(q.current()), "a");
    }
}
