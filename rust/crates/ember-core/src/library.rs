//! How the Library is arranged: pure data in, rows out (port of v1 library.py).
//!
//! Like Spotify / YouTube Music: pinned collections first (Liked Songs,
//! Downloaded, Up next), then playlists; filter chips for Playlists, Artists and
//! Downloaded; one sort control (Recent or A-Z).

use std::collections::{HashMap, HashSet};

use crate::model::{Track, primary_artist, songs};
use crate::storage::SavedSong;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Filter {
    All,
    Playlists,
    Artists,
    Downloaded,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RowKind {
    Liked,
    Saved,
    Queue,
    Playlist,
    Artist,
    Head,
    Song,
}

#[derive(Debug, Clone)]
pub struct Row {
    pub kind: RowKind,
    pub key: String,
    pub title: String,
    pub sub: String,
    /// Whether a playlist is fully downloaded (shows a check instead of the note icon).
    pub done: bool,
    pub tracks: Vec<Track>,
}

/// Everything the Library is built from.
pub struct LibraryData<'a> {
    pub playlists: &'a [(String, Vec<Track>)],
    pub liked: &'a [Track],
    pub saved: &'a [(String, SavedSong)],
    /// Playlists marked for offline.
    pub offline: &'a [String],
    /// Playlists downloading right now.
    pub running: &'a [String],
    pub queue: Option<&'a [Track]>,
}

fn unique(tracks: &[Track]) -> Vec<Track> {
    crate::model::dedupe(tracks.iter().cloned(), &[])
}

/// Saved songs, newest first (insertion order breaks ties) or A-Z.
pub fn saved_sorted(saved: &[(String, SavedSong)], az: bool) -> Vec<Track> {
    if az {
        let mut v: Vec<Track> = saved.iter().map(|(_, s)| s.track.clone()).collect();
        v.sort_by_key(|t| t.title.to_lowercase());
        return v;
    }
    let mut items: Vec<(usize, &SavedSong)> = saved.iter().map(|(_, s)| s).enumerate().collect();
    items.sort_by(|a, b| {
        (b.1.added, b.0).partial_cmp(&(a.1.added, a.0)).unwrap_or(std::cmp::Ordering::Equal)
    });
    items.into_iter().map(|(_, s)| s.track.clone()).collect()
}

/// Recent = last saved first; A-Z by name.
pub fn sorted_playlists(pl: &[(String, Vec<Track>)], az: bool) -> Vec<(String, Vec<Track>)> {
    let mut v: Vec<_> = pl.to_vec();
    if az {
        v.sort_by_key(|p| p.0.to_lowercase());
    } else {
        v.reverse();
    }
    v
}

/// [(name, tracks)] across liked, downloaded and playlist songs.
pub fn artists(d: &LibraryData, az: bool) -> Vec<(String, Vec<Track>)> {
    let mut pool: Vec<Track> = d.liked.to_vec();
    pool.extend(saved_sorted(d.saved, false));
    for (_, t) in sorted_playlists(d.playlists, false) {
        pool.extend(t);
    }
    let mut order: Vec<String> = Vec::new();
    let mut groups: HashMap<String, (String, Vec<Track>, HashSet<String>)> = HashMap::new();
    for t in pool {
        let a = primary_artist(&t.artist);
        if a.is_empty() {
            continue;
        }
        let key = a.to_lowercase();
        let g = groups.entry(key.clone()).or_insert_with(|| {
            order.push(key.clone());
            (a.clone(), Vec::new(), HashSet::new())
        });
        if g.2.insert(t.id.clone()) {
            g.1.push(t);
        }
    }
    let mut out: Vec<(String, Vec<Track>)> = order.into_iter().map(|k| {
        let g = groups.remove(&k).expect("group");
        (g.0, g.1)
    }).collect();
    if az {
        out.sort_by_key(|p| p.0.to_lowercase());
    }
    out
}

/// (label, have, total) for a playlist's download control.
pub fn download_state(tracks: &[Track], saved: &[(String, SavedSong)], marked: bool, running: bool) -> (String, usize, usize) {
    let have_ids: HashSet<&str> = saved.iter().map(|(k, _)| k.as_str()).collect();
    let ids = unique(tracks);
    let have = ids.iter().filter(|t| have_ids.contains(t.id.as_str())).count();
    let total = ids.len();
    let label = if running {
        format!("Downloading {have}/{total}")
    } else if marked && total > 0 && have >= total {
        "Downloaded".into()
    } else if marked {
        format!("Download {} more", total - have)
    } else {
        "Download".into()
    };
    (label, have, total)
}

/// The rows of the Library list for a filter.
pub fn rows(filter: Filter, d: &LibraryData, az: bool) -> Vec<Row> {
    let mut out = Vec::new();
    let marked: Vec<&String> = d.offline.iter().filter(|n| d.playlists.iter().any(|(p, _)| p == *n)).collect();
    let is_marked = |n: &str| marked.iter().any(|m| m.as_str() == n);
    let is_running = |n: &str| d.running.iter().any(|m| m == n);
    let pl_row = |name: &str, tracks: &[Track]| {
        let (_, have, total) = download_state(tracks, d.saved, is_marked(name), is_running(name));
        let mut sub = format!("Playlist \u{b7} {}", songs(tracks.len()));
        if is_running(name) {
            sub += &format!(" \u{b7} downloading {have}/{total}");
        } else if is_marked(name) && have < total {
            sub += &format!(" \u{b7} {have} of {total} downloaded");
        }
        Row { kind: RowKind::Playlist, key: format!("pl:{name}"), title: name.into(), sub,
              done: is_marked(name) && have >= total, tracks: tracks.to_vec() }
    };

    match filter {
        Filter::Artists => {
            for (name, tracks) in artists(d, az) {
                out.push(Row { kind: RowKind::Artist, key: format!("ar:{name}"), title: name,
                               sub: format!("Artist \u{b7} {}", songs(tracks.len())), done: false, tracks });
            }
        }
        Filter::Downloaded => {
            let lists: Vec<_> = sorted_playlists(d.playlists, az).into_iter().filter(|(n, _)| is_marked(n)).collect();
            let in_lists: HashSet<String> = lists.iter().flat_map(|(_, t)| t.iter().map(|x| x.id.clone())).collect();
            if !lists.is_empty() {
                out.push(Row { kind: RowKind::Head, key: "head:pl".into(), title: "Playlists".into(), sub: String::new(), done: false, tracks: vec![] });
                for (n, t) in &lists {
                    out.push(pl_row(n, t));
                }
            }
            let singles: Vec<Track> = saved_sorted(d.saved, az).into_iter().filter(|t| !in_lists.contains(&t.id)).collect();
            if !singles.is_empty() {
                out.push(Row { kind: RowKind::Head, key: "head:songs".into(),
                               title: if lists.is_empty() { "Songs".into() } else { "Other songs".into() },
                               sub: String::new(), done: false, tracks: vec![] });
                for t in &singles {
                    out.push(Row { kind: RowKind::Song, key: format!("song:{}", t.id), title: t.title.clone(),
                                   sub: t.artist.clone(), done: false, tracks: vec![t.clone()] });
                }
            }
        }
        Filter::All | Filter::Playlists => {
            let liked = unique(d.liked);
            out.push(Row { kind: RowKind::Liked, key: "liked".into(), title: "Liked Songs".into(),
                           sub: format!("Playlist \u{b7} {}", songs(liked.len())), done: false, tracks: liked });
            if filter == Filter::All {
                let extra = if marked.is_empty() { String::new() } else {
                    format!(" \u{b7} {} playlist{}", marked.len(), if marked.len() == 1 { "" } else { "s" })
                };
                out.push(Row { kind: RowKind::Saved, key: "saved".into(), title: "Downloaded".into(),
                               sub: format!("{}{extra}", songs(d.saved.len())), done: false, tracks: saved_sorted(d.saved, az) });
                if let Some(q) = d.queue.filter(|q| !q.is_empty()) {
                    out.push(Row { kind: RowKind::Queue, key: "queue".into(), title: "Up next".into(),
                                   sub: format!("Queue \u{b7} {}", songs(q.len())), done: false, tracks: q.to_vec() });
                }
            }
            for (n, t) in sorted_playlists(d.playlists, az) {
                out.push(pl_row(&n, &t));
            }
        }
    }
    out
}

/// Offline, only downloaded songs can play.
pub fn offline_playable(tracks: &[Track], saved: &[(String, SavedSong)], online: bool) -> Vec<Track> {
    if online {
        return tracks.to_vec();
    }
    let have: HashSet<&str> = saved.iter().map(|(k, _)| k.as_str()).collect();
    tracks.iter().filter(|t| have.contains(t.id.as_str())).cloned().collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::taste::tests::tr;

    fn saved(ids: &[&str]) -> Vec<(String, SavedSong)> {
        ids.iter().enumerate().map(|(i, id)| (id.to_string(), SavedSong { track: tr(id, "Saver", ""), file: format!("/x/{id}.m4a"), added: i as f64 })).collect()
    }

    #[test]
    fn everything_pins_then_playlists_recent_first() {
        let pl = vec![("Old".to_string(), vec![tr("a", "A", "")]), ("New".to_string(), vec![tr("b", "B, C", ""), tr("c", "C", "")])];
        let liked = vec![tr("a", "A", ""), tr("a", "A", "")];
        let sv = saved(&["b"]);
        let q = vec![tr("q", "Q", "")];
        let d = LibraryData { playlists: &pl, liked: &liked, saved: &sv, offline: &[], running: &[], queue: Some(&q) };
        let r = rows(Filter::All, &d, false);
        let kinds: Vec<_> = r.iter().map(|x| x.kind).collect();
        assert_eq!(kinds, vec![RowKind::Liked, RowKind::Saved, RowKind::Queue, RowKind::Playlist, RowKind::Playlist]);
        assert_eq!(r[0].sub, "Playlist \u{b7} 1 song", "liked is deduped");
        assert_eq!(r[3].title, "New");
        let az = rows(Filter::Playlists, &d, true);
        assert_eq!(az.iter().map(|x| x.title.as_str()).collect::<Vec<_>>(), vec!["Liked Songs", "New", "Old"]);
    }

    #[test]
    fn artists_group_by_primary_artist() {
        let pl = vec![("P".to_string(), vec![tr("b", "Bee, C", ""), tr("c", "bee", "")])];
        let d = LibraryData { playlists: &pl, liked: &[], saved: &[], offline: &[], running: &[], queue: None };
        let a = artists(&d, true);
        assert_eq!(a.len(), 1);
        assert_eq!(a[0].1.len(), 2);
    }

    #[test]
    fn downloaded_lists_marked_playlists_then_other_songs() {
        let pl = vec![("Mine".to_string(), vec![tr("a", "A", ""), tr("b", "B", "")])];
        let sv = saved(&["a", "z"]);
        let off = vec!["Mine".to_string()];
        let d = LibraryData { playlists: &pl, liked: &[], saved: &sv, offline: &off, running: &[], queue: None };
        let r = rows(Filter::Downloaded, &d, false);
        let titles: Vec<_> = r.iter().map(|x| x.title.as_str()).collect();
        assert_eq!(titles, vec!["Playlists", "Mine", "Other songs", "Song z"]);
        assert_eq!(r[1].sub, "Playlist \u{b7} 2 songs \u{b7} 1 of 2 downloaded");
        assert!(!r[1].done);
        assert_eq!(download_state(&pl[0].1, &sv, true, false).0, "Download 1 more");
        assert_eq!(download_state(&pl[0].1, &sv, false, true).0, "Downloading 1/2");
    }

    #[test]
    fn offline_only_downloaded() {
        let sv = saved(&["a"]);
        let t = vec![tr("a", "A", ""), tr("b", "B", "")];
        assert_eq!(offline_playable(&t, &sv, false).len(), 1);
        assert_eq!(offline_playable(&t, &sv, true).len(), 2);
    }
}
