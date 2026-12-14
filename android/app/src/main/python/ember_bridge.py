"""Bridge between the Android app and Ember's desktop Python code.

The Kotlin side calls these functions through Chaquopy. Each returns JSON text,
so nothing Python-specific crosses over. ytm.py, taste.py and storage.py are
copied in unchanged from the repo root at build time.
"""
import json
import os
import sys
import types

_ytm = None
_taste = None


def init(data_dir):
    """Point storage at the app's private folder, then load the desktop code."""
    global _ytm, _taste
    if _ytm is not None:
        return
    os.environ["EMBER_DATA"] = data_dir
    if not sys.argv or not sys.argv[0]:
        sys.argv = [os.path.join(data_dir, "ember")]
    # Android resolves audio with NewPipeExtractor, so yt-dlp isn't bundled.
    # ytm.py imports it at the top, so give it a stand-in.
    if "yt_dlp" not in sys.modules:
        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            stub = types.ModuleType("yt_dlp")

            class YoutubeDL:
                def __init__(self, *a, **k):
                    pass

                def extract_info(self, *a, **k):
                    raise RuntimeError("yt-dlp is not used on Android")
            stub.YoutubeDL = YoutubeDL
            sys.modules["yt_dlp"] = stub
    from ytm import YTM
    from taste import Taste
    _ytm = YTM()
    _taste = Taste(_ytm)


def _out(v):
    return json.dumps(v, ensure_ascii=False)


def search(query, limit=25):
    return _out(_ytm.search(query, limit=int(limit)))


def search_playlists(query, limit=20):
    return _out(_ytm.search_playlists(query, limit=int(limit)))


def playlist(playlist_id):
    return _out(_ytm.playlist(playlist_id))


def suggest(query):
    return _out(_ytm.suggest(query))


def related(video_id, limit=15):
    return _out(_ytm.related(video_id, limit=int(limit)))


def radio(video_id, limit=25):
    return _out(_ytm.radio(video_id, limit=int(limit)))


def artist(artist_id):
    songs, rel = _ytm.artist(artist_id)
    return _out({"songs": songs, "related": [{"id": i, "name": n} for i, n in rel]})


def picks():
    """The creator's hand-picked shelf, shared by every Ember user."""
    title, sub, tracks = _ytm.creator_picks()
    return _out({"title": title, "subtitle": sub, "tracks": tracks})


def daily_mix(size=30):
    return _out(_taste.daily_mix(int(size)))


def new_finds(size=25):
    return _out(_taste.new_finds(int(size)))


def has_history():
    return _taste.has_history()


def played(track_json):
    _taste.played(json.loads(track_json))


def skipped(track_json):
    _taste.skipped(json.loads(track_json))


def top_songs(n=20):
    """Your most played songs right now, for the Home screen."""
    return _out([v["track"] for _, v in _taste._top(_taste.h["songs"], int(n))])


def last_played():
    """The song played most recently, for "Because you played"."""
    return _out(_taste.last_played())


def top_artists(n=8):
    """Your top artists: [{id, name, thumb}]."""
    return _out(_taste.top_artists(int(n)))


def recent(n=10):
    """The last songs played, newest first, each once."""
    return _out(_taste.recent(int(n)))


def trending_india():
    """Songs from the artists trending in India today, cached for the day."""
    return _out(_taste.trending_india())


def song(video_id):
    """Title, artist and cover for one song, for links shared into the app.

    Uses the "up next" list, whose first entry is the song itself.
    """
    with _ytm._lock:
        wp = _ytm.api.get_watch_playlist(videoId=video_id, limit=1)
    tracks = [t for t in wp.get("tracks", []) if t.get("videoId")]
    hit = next((t for t in tracks if t["videoId"] == video_id), None)
    return _out(_ytm._track(hit) if hit else None)
