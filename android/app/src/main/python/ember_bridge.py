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
    # The real yt-dlp is bundled (see build.gradle.kts) so ytm.py can search
    # YouTube for popular playlists. Audio never goes through it on Android:
    # streams and downloads are resolved by NewPipeExtractor on the Kotlin side,
    # and this bridge exposes no stream_url/download. If the import ever fails,
    # fall back to a stand-in so the rest of ytm.py still works.
    if "yt_dlp" not in sys.modules:
        try:
            import yt_dlp  # noqa: F401
        except Exception:
            sys.modules["yt_dlp"] = _yt_dlp_stub()
    import ytm
    from taste import Taste
    try:
        _ytm = ytm.YTM()
    except Exception:
        # Never let yt-dlp take the whole app down: search, Home and
        # playlists only need ytmusicapi. Retry with the stand-in.
        if getattr(ytm.yt_dlp, "EMBER_STUB", False):
            raise
        ytm.yt_dlp = sys.modules["yt_dlp"] = _yt_dlp_stub()
        _ytm = ytm.YTM()
    _taste = Taste(_ytm)


def _yt_dlp_stub():
    """Stand-in for yt_dlp when the real one can't load. Playlist search then
    falls back to YouTube Music's own playlists."""
    stub = types.ModuleType("yt_dlp")
    stub.EMBER_STUB = True

    class YoutubeDL:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, *a, **k):
            raise RuntimeError("yt-dlp is not available on this build")
    stub.YoutubeDL = YoutubeDL
    return stub


def _out(v):
    return json.dumps(v, ensure_ascii=False)


def search(query, limit=25):
    return _out(_ytm.search(query, limit=int(limit)))


def search_playlists(query, limit=20):
    return _out(_ytm.search_playlists(query, limit=int(limit)))


def yt_dlp_status(query="arijit singh"):
    """Which yt-dlp is loaded, and the first raw popular playlists it finds.
    Used by the emulator test so CI shows whether popular playlist search works."""
    mod = sys.modules.get("yt_dlp")
    stub = bool(getattr(mod, "EMBER_STUB", False))
    version = ""
    if not stub:
        try:
            from yt_dlp.version import __version__ as version
        except Exception:
            version = "unknown"
    try:
        popular = _ytm._yt_playlists(query, 5)[:3]
        err = ""
    except Exception as e:  # _yt_playlists swallows errors, but just in case
        popular, err = [], repr(e)
    return _out({"real": not stub, "version": version,
                 "popular": popular, "error": err})


def playlist(playlist_id):
    return _out(_ytm.playlist(playlist_id))


def suggest(query):
    return _out(_ytm.suggest(query))


def related(video_id, limit=15):
    """Auto play's next songs: YouTube's, filtered by your taste (skips, other
    uploads of the same song, non-music, at most 2 per artist), like the desktop."""
    got = _ytm.related(video_id, limit=int(limit) + 10)
    try:
        return _out(_taste.fill(video_id, got, limit=int(limit)))
    except Exception:
        return _out(got[:int(limit)])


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


def completed(track_json):
    _taste.completed(json.loads(track_json))


def added(track_json):
    _taste.added(json.loads(track_json))


def top_songs(n=20):
    """Your most played songs right now, for the Home screen."""
    return _out([v["track"] for _, v in _taste._top(_taste.h["songs"], int(n))])


def last_played():
    """The song played most recently, for "Because you played"."""
    return _out(_taste.last_played())


def top_artists(n=8):
    """Your top artists: [{id, name, thumb}]."""
    return _out(_taste.top_artists(int(n)))


def artists_songs(ids_json, per=5):
    """Your top songs by each of these artists, artist by artist (Play all on Home)."""
    ids = json.loads(ids_json) if isinstance(ids_json, str) else list(ids_json)
    return _out(_taste.artists_songs(ids, int(per)))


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


# ---------- lyrics, likes, loudness, Spotify import, Last.fm (v1.3.8) ----------
def lyrics(track_json):
    """Synced or plain lyrics for a song, cached on disk (see lyrics.py)."""
    import lyrics as _lyrics
    return _out(_lyrics.get(json.loads(track_json), _ytm))


def loudness(video_id):
    """{"db": YouTube's loudness or None, "gain": dB to apply}."""
    db = _ytm.loudness(video_id)
    return _out({"db": db, "gain": _ytm.gain_for(db)})


def liked():
    return _out(_taste.liked())


def like(track_json):
    _taste.like(json.loads(track_json))
    return True


def unlike(video_id):
    _taste.unlike(video_id)
    return True


def spotify_fetch(link):
    """{"name", "tracks": [{"title", "artist", "duration_ms"}]} from a public Spotify link."""
    import spotify as _spotify
    return _out(_spotify.fetch(link))


def spotify_match(song_json):
    """The YouTube Music song for one Spotify track, or null."""
    import spotify as _spotify
    return _out(_spotify.match(_ytm, json.loads(song_json)))


def lastfm_status():
    import lastfm as _lastfm
    return _out(_lastfm.status())


def lastfm_login(key, secret, user, password):
    import lastfm as _lastfm
    return _lastfm.login(key, secret, user, password)


def lastfm_logout():
    import lastfm as _lastfm
    _lastfm.logout()


def lastfm_set_on(on):
    import lastfm as _lastfm
    _lastfm.set_on(bool(on))


def lastfm_now_playing(track_json, duration):
    import lastfm as _lastfm
    return _lastfm.now_playing(json.loads(track_json), int(duration))


def lastfm_scrobble(track_json, started_at, duration):
    import lastfm as _lastfm
    return _lastfm.scrobble(json.loads(track_json), int(started_at), int(duration))


def lastfm_flush():
    import lastfm as _lastfm
    return _lastfm.flush()
