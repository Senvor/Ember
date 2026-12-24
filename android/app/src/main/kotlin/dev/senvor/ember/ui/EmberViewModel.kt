package dev.senvor.ember.ui

import android.app.Application
import android.content.ComponentName
import android.net.Uri
import android.os.Bundle
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.session.MediaController
import androidx.media3.session.SessionCommand
import androidx.media3.session.SessionToken
import dev.senvor.ember.data.Connectivity
import dev.senvor.ember.data.Downloads
import dev.senvor.ember.data.LastFmStatus
import dev.senvor.ember.data.Likes
import dev.senvor.ember.data.Lyrics
import dev.senvor.ember.data.OfflineWorker
import dev.senvor.ember.data.OnlinePlaylist
import dev.senvor.ember.data.PlaylistFile
import dev.senvor.ember.data.Py
import dev.senvor.ember.data.Store
import dev.senvor.ember.data.TopArtist
import dev.senvor.ember.data.Track
import dev.senvor.ember.data.Updater
import dev.senvor.ember.playback.PlaybackService
import dev.senvor.ember.playback.toMediaItem
import dev.senvor.ember.playback.track
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.guava.await
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

data class PlayerState(
    val queue: List<Track> = emptyList(),
    val index: Int = -1,
    val isPlaying: Boolean = false,
    val buffering: Boolean = false,
    val positionMs: Long = 0,
    val durationMs: Long = 0,
    val bufferedMs: Long = 0,
    val shuffle: Boolean = false,
    val repeat: Int = Player.REPEAT_MODE_OFF,
    val error: String? = null,
) {
    val current: Track? get() = queue.getOrNull(index)
}

data class Shelf(
    val tracks: List<Track> = emptyList(),
    val loading: Boolean = false,
    val failed: Boolean = false,
)

/** Your top artists on Home: same loading/failed flags as a Shelf. */
data class ArtistShelf(
    val artists: List<TopArtist> = emptyList(),
    val loading: Boolean = false,
    val failed: Boolean = false,
)

/** An artist opened from Home: their top songs in a bottom sheet. */
data class OpenArtist(
    val artist: TopArtist,
    val tracks: List<Track> = emptyList(),
    val loading: Boolean = true,
    val error: String? = null,
)

data class HomeState(
    val daily: Shelf = Shelf(),
    val finds: Shelf = Shelf(),
    val picks: Shelf = Shelf(),
    val picksTitle: String = "Senvor's Picks",
    val picksSub: String = "",
    val repeat: Shelf = Shelf(),
    /** The mood chip whose playlist is being looked up, if any. */
    val moodLoading: String? = null,
    val because: Shelf = Shelf(),
    val becauseTitle: String = "",
    val artists: ArtistShelf = ArtistShelf(),
    val recent: Shelf = Shelf(),
    val trending: Shelf = Shelf(),
    val artist: OpenArtist? = null,
) {
    val busy: Boolean get() = daily.loading || finds.loading || picks.loading || repeat.loading ||
        because.loading || artists.loading || recent.loading || trending.loading
}

enum class SearchMode { Songs, Playlists }

/** Lyrics for the song on screen. */
data class LyricsState(
    val id: String? = null,
    val loading: Boolean = false,
    val lyrics: Lyrics = Lyrics(),
    val failed: Boolean = false,
)

/** A Spotify playlist being matched on YouTube Music. */
data class ImportState(
    val running: Boolean = false,
    val name: String = "",
    val done: Int = 0,
    val total: Int = 0,
    val found: Int = 0,
    val missed: List<String> = emptyList(),
    val savedAs: String? = null,
    val error: String? = null,
)

/** A YouTube Music playlist opened from search. */
data class OpenPlaylist(
    val info: OnlinePlaylist,
    val title: String = info.title,
    val author: String = info.author,
    val tracks: List<Track> = emptyList(),
    val loading: Boolean = true,
    val error: String? = null,
)

data class SearchState(
    val query: String = "",
    val mode: SearchMode = SearchMode.Songs,
    val results: List<Track> = emptyList(),
    val playlists: List<OnlinePlaylist> = emptyList(),
    val open: OpenPlaylist? = null,
    val loading: Boolean = false,
    val error: String? = null,
    val searched: Boolean = false,
    val suggestions: List<String> = emptyList(),
)

@UnstableApi
class EmberViewModel(app: Application) : AndroidViewModel(app) {
    companion object { const val OFFLINE_DEBOUNCE_MS = 1_500L }

    private var controller: MediaController? = null
    private val pending = mutableListOf<(MediaController) -> Unit>()

    private val _player = MutableStateFlow(PlayerState())
    val player = _player.asStateFlow()

    private val _home = MutableStateFlow(HomeState())
    val home = _home.asStateFlow()

    private val _search = MutableStateFlow(SearchState())
    val search = _search.asStateFlow()

    private val _update = MutableStateFlow<Updater.Update?>(null)
    val update = _update.asStateFlow()

    /** Where the in-app update is: idle, checking, up to date, downloading (0..1), failed. */
    sealed interface UpdateStep {
        data object Idle : UpdateStep
        data object Checking : UpdateStep
        data object UpToDate : UpdateStep
        data class Downloading(val progress: Float) : UpdateStep
        data class Failed(val why: String) : UpdateStep
    }
    private val _updateStep = MutableStateFlow<UpdateStep>(UpdateStep.Idle)
    val updateStep = _updateStep.asStateFlow()

    fun checkForUpdates() {
        if (_updateStep.value is UpdateStep.Checking || _updateStep.value is UpdateStep.Downloading) return
        viewModelScope.launch {
            _updateStep.value = UpdateStep.Checking
            val r = runCatching { Updater.checkOrThrow() }
            r.onSuccess { u ->
                _update.value = u
                _updateStep.value = if (u == null) UpdateStep.UpToDate else UpdateStep.Idle
            }.onFailure {
                // Offline used to say "You're on the latest version".
                _updateStep.value = UpdateStep.Failed("Couldn't check for updates. Check your connection.")
            }
        }
    }

    /** Downloads the new APK and hands it to Android's installer. */
    fun installUpdate() {
        val u = _update.value ?: return
        val ctx = getApplication<Application>()
        if (_updateStep.value is UpdateStep.Downloading) return
        if (!Updater.canInstall(ctx)) {
            _toasts.tryEmit("Allow Ember to install updates, then tap Update again.")
            Updater.openInstallPermission(ctx)
            return
        }
        viewModelScope.launch {
            _updateStep.value = UpdateStep.Downloading(0f)
            runCatching { Updater.download(ctx, u) { p -> _updateStep.value = UpdateStep.Downloading(p) } }
                .onSuccess { apk -> _updateStep.value = UpdateStep.Idle; Updater.install(ctx, apk) }
                .onFailure { e ->
                    _updateStep.value = UpdateStep.Failed(
                        if (e is Updater.IncompleteDownload) "The update didn't download completely. Try again."
                        else "Couldn't download the update. Try again.")
                }
        }
    }

    /** Sleep timer: wall-clock end time, -1 for end of song, 0 for off. */
    private val _sleep = MutableStateFlow(0L)
    val sleep = _sleep.asStateFlow()

    private val _toasts = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val toasts = _toasts.asSharedFlow()

    val liked = Likes.songs

    private val _lyrics = MutableStateFlow(LyricsState())
    val lyrics = _lyrics.asStateFlow()

    private val _import = MutableStateFlow(ImportState())
    val spotifyImport = _import.asStateFlow()

    private val _lastfm = MutableStateFlow(LastFmStatus())
    val lastfm = _lastfm.asStateFlow()

    /** Lyrics on screen: poll the position more often so the line changes on time. */
    @Volatile var fastPoll = false

    val saved = Downloads.saved
    val downloading = Downloads.active
    val playlists = Store.playlists
    val settings = Store.settings

    private var searchJob: Job? = null

    /** Online, as the app acts on it: a drop must last ~1.5 s before it counts (a Wi-Fi to
     *  mobile hand-over shouldn't bounce you to Library), coming back counts at once. */
    private val _online = MutableStateFlow(true)  // starting offline counts as a drop
    val online = _online.asStateFlow()

    /** The strip at the top: offline (stays while offline) or "Back online" (a few seconds). */
    enum class NetBanner { None, Offline, BackOnline }
    private val _netBanner = MutableStateFlow(NetBanner.None)
    val netBanner = _netBanner.asStateFlow()

    private fun watchNetwork() = viewModelScope.launch {
        var bannerJob: Job? = null
        Connectivity.online.collectLatest { up ->
            if (!up) {
                delay(OFFLINE_DEBOUNCE_MS)   // cancelled by collectLatest if it comes back first
                if (_online.value) {
                    _online.value = false
                    bannerJob?.cancel()
                    _netBanner.value = NetBanner.Offline
                }
            } else if (!_online.value) {
                _online.value = true
                _netBanner.value = NetBanner.BackOnline
                // Quietly refresh Home so it's ready; the user stays where they are.
                loadHome(force = true)
                resumePlaylistDownloads()
                bannerJob?.cancel()
                bannerJob = viewModelScope.launch {
                    delay(2_500)
                    if (_netBanner.value == NetBanner.BackOnline) _netBanner.value = NetBanner.None
                }
            }
        }
    }

    init {
        watchNetwork()
        connect()
        loadHome()
        viewModelScope.launch { Likes.load() }
        viewModelScope.launch { _update.value = Updater.check() }
        viewModelScope.launch { delay(4_000); resumePlaylistDownloads() }
        viewModelScope.launch {
            Downloads.errors.collect { it?.let { msg -> _toasts.tryEmit(msg); Downloads.clearError() } }
        }
        viewModelScope.launch {
            while (true) {
                controller?.let { c ->
                    _player.update {
                        it.copy(
                            positionMs = c.currentPosition.coerceAtLeast(0),
                            durationMs = c.duration.takeIf { d -> d > 0 } ?: it.durationMs,
                            bufferedMs = c.bufferedPosition,
                        )
                    }
                }
                val s = _sleep.value
                if (s > 0 && System.currentTimeMillis() >= s) _sleep.value = 0
                delay(if (fastPoll) 200 else 500)
            }
        }
    }

    private fun connect() {
        val ctx = getApplication<Application>()
        val token = SessionToken(ctx, ComponentName(ctx, PlaybackService::class.java))
        viewModelScope.launch {
            val c = runCatching { MediaController.Builder(ctx, token).buildAsync().await() }
                .getOrNull() ?: return@launch
            controller = c
            c.addListener(object : Player.Listener {
                override fun onEvents(player: Player, events: Player.Events) = sync()
                override fun onPlayerError(error: PlaybackException) {
                    _player.update { it.copy(error = friendly(error)) }
                }
            })
            sync()
            pending.forEach { it(c) }
            pending.clear()
        }
    }

    private fun friendly(e: PlaybackException): String {
        val msg = (e.cause?.message ?: e.message ?: "").lowercase()
        return when {
            "bot" in msg || "sign in" in msg -> "YouTube wants a sign-in for this song. Try another."
            "unavailable" in msg || "private" in msg -> "This song isn't available."
            e.errorCode == PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_FAILED ->
                "Couldn't reach YouTube. Check your connection."
            else -> "Couldn't play this song."
        }
    }

    private fun withPlayer(block: (MediaController) -> Unit) {
        controller?.let(block) ?: pending.add(block)
    }

    private fun sync() {
        val c = controller ?: return
        val items = (0 until c.mediaItemCount).mapNotNull { c.getMediaItemAt(it).track() }
        _player.update {
            it.copy(
                queue = items,
                index = if (items.isEmpty()) -1 else c.currentMediaItemIndex,
                isPlaying = c.isPlaying,
                buffering = c.playbackState == Player.STATE_BUFFERING,
                positionMs = c.currentPosition.coerceAtLeast(0),
                durationMs = c.duration.takeIf { d -> d > 0 } ?: 0,
                shuffle = c.shuffleModeEnabled,
                repeat = c.repeatMode,
                error = if (c.playerError == null) null else it.error,
            )
        }
    }

    // ---------- home ----------
    fun loadHome(force: Boolean = false) {
        fun shelf(get: () -> Shelf, set: (Shelf) -> Unit, fetch: suspend () -> List<Track>) {
            val cur = get()
            if (cur.loading || (!force && cur.tracks.isNotEmpty())) return
            set(cur.copy(loading = true, failed = false))
            viewModelScope.launch {
                // One entry per song: YouTube Music sometimes repeats one, and a repeated
                // key crashes a LazyRow/LazyColumn.
                val r = runCatching { fetch().distinctBy { it.id } }
                set(Shelf(tracks = r.getOrDefault(cur.tracks), loading = false,
                    failed = r.isFailure || r.getOrNull().isNullOrEmpty()))
            }
        }
        shelf({ _home.value.daily }, { s -> _home.update { it.copy(daily = s) } }) { Py.dailyMix() }
        shelf({ _home.value.picks }, { s -> _home.update { it.copy(picks = s) } }) {
            val (t, sub, tracks) = Py.picks()
            _home.update { it.copy(picksTitle = t, picksSub = sub) }
            tracks
        }
        shelf({ _home.value.finds }, { s -> _home.update { it.copy(finds = s) } }) { Py.newFinds() }
        shelf({ _home.value.repeat }, { s -> _home.update { it.copy(repeat = s) } }) { Py.topSongs() }

        // New sections: each loads on its own and hides itself if it fails or comes back empty.
        shelf({ _home.value.because }, { s -> _home.update { it.copy(because = s) } }) {
            val seed = Py.lastPlayed() ?: return@shelf emptyList()
            _home.update { it.copy(becauseTitle = seed.title) }
            Py.radio(seed.id).filter { it.id != seed.id }
        }
        shelf({ _home.value.recent }, { s -> _home.update { it.copy(recent = s) } }) { Py.recent(10) }
        shelf({ _home.value.trending }, { s -> _home.update { it.copy(trending = s) } }) { Py.trendingIndia() }
        val a = _home.value.artists
        if (!a.loading && (force || a.artists.isEmpty())) {
            _home.update { it.copy(artists = a.copy(loading = true, failed = false)) }
            viewModelScope.launch {
                val r = runCatching { Py.topArtists(8) }
                _home.update {
                    it.copy(artists = ArtistShelf(artists = r.getOrDefault(a.artists), loading = false,
                        failed = r.isFailure || r.getOrNull().isNullOrEmpty()))
                }
            }
        }
    }

    /** A mood chip on Home: find "<mood> songs" playlists and open the first one,
     *  in the same playlist view search uses. [onOpened] switches to that view. */
    fun openMood(mood: String, onOpened: () -> Unit) {
        if (_home.value.moodLoading != null) return
        _home.update { it.copy(moodLoading = mood) }
        viewModelScope.launch {
            val q = "$mood songs"
            val list = runCatching { Py.searchPlaylists(q) }.getOrDefault(emptyList())
            _home.update { it.copy(moodLoading = null) }
            val first = list.firstOrNull()
            if (first == null) {
                _toasts.tryEmit("Couldn't find a $mood playlist. Check your connection.")
                return@launch
            }
            searchJob?.cancel()
            suggestJob?.cancel()
            _search.update {
                it.copy(query = q, mode = SearchMode.Playlists, playlists = list, searched = true,
                    loading = false, error = null, suggestions = emptyList())
            }
            openPlaylist(first)
            onOpened()
        }
    }

    private var artistJob: Job? = null

    /** Open one of your top artists in a sheet with their top songs. */
    fun openArtist(a: TopArtist) {
        artistJob?.cancel()
        _home.update { it.copy(artist = OpenArtist(a)) }
        artistJob = viewModelScope.launch {
            val r = runCatching { Py.artist(a.id).first }
            _home.update { h ->
                val o = h.artist ?: return@update h
                if (o.artist.id != a.id) return@update h
                val tracks = r.getOrDefault(emptyList())
                h.copy(artist = o.copy(tracks = tracks, loading = false,
                    error = when {
                        r.isFailure -> "Couldn't load this artist. Check your connection."
                        tracks.isEmpty() -> "No songs Ember can play for this artist."
                        else -> null
                    }))
            }
        }
    }

    fun closeArtist() { artistJob?.cancel(); _home.update { it.copy(artist = null) } }

    // ---------- search ----------
    private var suggestJob: Job? = null

    fun setQuery(q: String) {
        _search.update { it.copy(query = q, suggestions = if (q.isBlank()) emptyList() else it.suggestions) }
        suggestJob?.cancel()
        if (q.isBlank()) return
        suggestJob = viewModelScope.launch {
            kotlinx.coroutines.delay(220)  // wait for a pause in typing
            val list = runCatching { Py.suggest(q.trim()) }.getOrDefault(emptyList())
            _search.update { if (it.query == q && !it.loading) it.copy(suggestions = list) else it }
        }
    }

    fun runSearch(q: String = _search.value.query) {
        val query = q.trim()
        if (query.isEmpty()) return
        searchJob?.cancel()
        suggestJob?.cancel()
        _search.update { it.copy(query = q, loading = true, error = null, suggestions = emptyList(), open = null) }
        val mode = _search.value.mode
        searchJob = viewModelScope.launch {
            if (mode == SearchMode.Playlists) {
                val r = runCatching { Py.searchPlaylists(query) }
                _search.update {
                    it.copy(playlists = r.getOrDefault(emptyList()), loading = false, searched = true,
                        error = if (r.isFailure) "Search didn't go through. Check your connection." else null)
                }
                return@launch
            }
            val r = runCatching { Py.search(query).distinctBy { it.id } }
            _search.update {
                it.copy(
                    results = r.getOrDefault(emptyList()),
                    loading = false,
                    searched = true,
                    error = if (r.isFailure) "Search didn't go through. Check your connection." else null,
                )
            }
        }
    }

    /** Switch between finding songs and finding playlists, re-running the last search. */
    fun setSearchMode(mode: SearchMode) {
        if (_search.value.mode == mode) return
        _search.update { it.copy(mode = mode, open = null, searched = false, error = null) }
        if (_search.value.query.isNotBlank()) runSearch()
    }

    private var playlistJob: Job? = null

    fun openPlaylist(p: OnlinePlaylist) {
        playlistJob?.cancel()
        _search.update { it.copy(open = OpenPlaylist(p)) }
        playlistJob = viewModelScope.launch {
            val r = runCatching { Py.playlist(p.id) }
            _search.update { s ->
                val o = s.open ?: return@update s
                if (o.info.id != p.id) return@update s
                val (title, author, tracks) = r.getOrDefault(Triple(p.title, p.author, emptyList<Track>()))
                s.copy(open = o.copy(title = title, author = author.ifBlank { p.author }, tracks = tracks,
                    loading = false,
                    error = when {
                        r.isFailure -> "Couldn't open this playlist. Check your connection."
                        tracks.isEmpty() -> "This playlist has no songs Ember can play."
                        else -> null
                    }))
            }
        }
    }

    fun closePlaylist() { playlistJob?.cancel(); _search.update { it.copy(open = null) } }

    /** Keep an online playlist in Library, under its own name. Returns the name used. */
    fun keepPlaylist(name: String, tracks: List<Track>, quiet: Boolean = false): String? {
        if (tracks.isEmpty()) return null
        var n = name.trim().ifBlank { "Playlist" }
        val existing = Store.playlists.value
        if (n in existing && existing[n] != tracks) {
            var i = 2
            while ("$n ($i)" in existing) i++
            n = "$n ($i)"
        }
        Store.savePlaylist(n, tracks)
        if (!quiet) _toasts.tryEmit("Saved \"$n\" to your playlists")
        return n
    }

    /** An online playlist from Search: keep it in Library and download it. */
    fun keepAndDownload(name: String, tracks: List<Track>) {
        val n = keepPlaylist(name, tracks, quiet = true) ?: return
        downloadPlaylist(n)
    }

    // ---------- playback ----------
    fun playAll(tracks: List<Track>, start: Int = 0, shuffle: Boolean = false) {
        if (tracks.isEmpty()) return
        withPlayer { c ->
            c.shuffleModeEnabled = shuffle
            c.setMediaItems(tracks.map { it.toMediaItem() }, if (shuffle) start else start, 0)
            c.prepare()
            c.play()
        }
    }

    /** Play all on the top artists shelf: your top songs by each artist, in shelf order. */
    fun playTopArtists() {
        val ids = _home.value.artists.artists.map { it.id }
        if (ids.isEmpty()) return
        viewModelScope.launch {
            val songs = runCatching { Py.artistsSongs(ids) }.getOrDefault(emptyList())
            playAll(songs)
        }
    }

    /** Play now, keeping the rest of the queue. */
    fun play(track: Track) = withPlayer { c ->
        val existing = (0 until c.mediaItemCount).firstOrNull { c.getMediaItemAt(it).mediaId == track.id }
        if (existing != null) {
            c.seekTo(existing, 0)
        } else {
            val at = if (c.mediaItemCount == 0) 0 else c.currentMediaItemIndex + 1
            c.addMediaItem(at, track.toMediaItem())
            c.seekTo(at, 0)
        }
        c.prepare()
        c.play()
    }

    fun playNext(track: Track) = withPlayer { c ->
        val at = if (c.mediaItemCount == 0) 0 else c.currentMediaItemIndex + 1
        c.addMediaItem(at, track.toMediaItem())
        if (c.mediaItemCount == 1) c.prepare()
        _toasts.tryEmit("Playing next: ${track.title}")
    }

    fun enqueue(track: Track) = withPlayer { c ->
        c.addMediaItem(track.toMediaItem())
        if (c.mediaItemCount == 1) c.prepare()
        _toasts.tryEmit("Added to queue")
    }

    /**
     * A radio from [track]. When it's the song already playing, it keeps playing from
     * where it is and only Up next is replaced with the radio. A radio from any other
     * song plays that song first. If the radio can't be fetched, nothing changes.
     */
    fun startRadio(track: Track) {
        val p = _player.value
        val fromCurrent = p.queue.getOrNull(p.index)?.id == track.id
        _toasts.tryEmit("Starting a radio from ${track.title}")
        viewModelScope.launch {
            val more = runCatching { Py.radio(track.id) }.getOrDefault(emptyList())
                .filter { it.id != track.id }.distinctBy { it.id }
            if (more.isEmpty()) {
                _toasts.tryEmit("Couldn't start a radio. Check your connection.")
                return@launch
            }
            withPlayer { c ->
                val playingIt = c.mediaItemCount > 0 && c.currentMediaItem?.mediaId == track.id
                // fromCurrent: the song may have moved on while the radio loaded; never jump back.
                if (playingIt || (fromCurrent && c.mediaItemCount > 0)) replaceUpNext(c, more)
                else playAll(listOf(track) + more)
            }
        }
    }

    /** Swap everything after the current song for [tracks] without touching the current song. */
    private fun replaceUpNext(c: MediaController, tracks: List<Track>) {
        val cur = c.currentMediaItem?.mediaId
        c.shuffleModeEnabled = false // a radio plays in its own order
        val i = c.currentMediaItemIndex
        if (i + 1 < c.mediaItemCount) c.removeMediaItems(i + 1, c.mediaItemCount)
        c.addMediaItems(tracks.filter { it.id != cur }.map { it.toMediaItem() })
    }

    fun toggle() = withPlayer { c ->
        if (c.isPlaying) c.pause() else {
            if (c.playbackState == Player.STATE_IDLE) c.prepare()
            if (c.playbackState == Player.STATE_ENDED) c.seekTo(c.currentMediaItemIndex, 0)
            c.play()
        }
    }

    fun next() = withPlayer { c -> if (c.hasNextMediaItem()) { c.seekToNextMediaItem(); c.prepare(); c.play() } }
    fun previous() = withPlayer { c -> c.seekToPrevious(); c.prepare() }
    fun seekTo(ms: Long) = withPlayer { it.seekTo(ms) }
    // Indices come from the UI and can be a frame behind the player, so check them.
    fun jumpTo(index: Int) = withPlayer { c ->
        if (index !in 0 until c.mediaItemCount) return@withPlayer
        c.seekTo(index, 0); c.prepare(); c.play()
    }
    fun removeAt(index: Int) = withPlayer { c ->
        if (index in 0 until c.mediaItemCount && index != c.currentMediaItemIndex) c.removeMediaItem(index)
    }
    fun move(from: Int, to: Int) = withPlayer { c ->
        if (from in 0 until c.mediaItemCount && to in 0 until c.mediaItemCount && from != to) c.moveMediaItem(from, to)
    }

    fun clearUpcoming() = withPlayer { c ->
        val i = c.currentMediaItemIndex
        if (i + 1 < c.mediaItemCount) c.removeMediaItems(i + 1, c.mediaItemCount)
    }

    fun toggleShuffle() = withPlayer { it.shuffleModeEnabled = !it.shuffleModeEnabled }
    fun cycleRepeat() = withPlayer { c ->
        c.repeatMode = when (c.repeatMode) {
            Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL
            Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE
            else -> Player.REPEAT_MODE_OFF
        }
    }

    fun dismissError() = _player.update { it.copy(error = null) }

    /** minutes > 0, -1 for end of song, 0 to turn off. */
    fun setSleep(minutes: Int) = withPlayer { c ->
        c.sendCustomCommand(
            SessionCommand(PlaybackService.CMD_SLEEP, Bundle.EMPTY),
            Bundle().apply { putInt(PlaybackService.ARG_MINUTES, minutes) }
        )
        _sleep.value = when {
            minutes > 0 -> System.currentTimeMillis() + minutes * 60_000L
            minutes == -1 -> -1
            else -> 0
        }
        _toasts.tryEmit(
            when {
                minutes > 0 -> "Music stops in $minutes min"
                minutes == -1 -> "Music stops after this song"
                else -> "Sleep timer off"
            }
        )
    }

    // ---------- library ----------
    fun download(track: Track) {
        Downloads.download(track)
        _toasts.tryEmit("Downloading ${track.title}")
    }

    fun deleteDownload(id: String) = Downloads.delete(id)

    fun saveQueueAs(name: String) {
        val q = _player.value.queue
        if (name.isBlank() || q.isEmpty()) return
        Store.savePlaylist(name, q)
        _toasts.tryEmit("Saved playlist \"${name.trim()}\"")
    }

    fun deletePlaylist(name: String) = Store.deletePlaylist(name)

    // ---------- playlists in a file ----------
    private fun count(n: Int) = if (n == 1) "1 playlist" else "$n playlists"

    /** Save every playlist to the file the user picked. */
    fun exportPlaylists(to: Uri) = viewModelScope.launch {
        val lists = Store.playlists.value
        val ok = withContext(Dispatchers.IO) {
            runCatching {
                // "wt": replace an older file completely, also when it was longer.
                getApplication<Application>().contentResolver.openOutputStream(to, "wt")!!
                    .use { it.write(PlaylistFile.write(lists).toByteArray()) }
            }.isSuccess
        }
        _toasts.tryEmit(if (ok) "Exported ${count(lists.size)}" else "Couldn't save the file there. Try another folder")
    }

    fun importPlaylists(from: Uri) = viewModelScope.launch {
        val r = withContext(Dispatchers.IO) {
            runCatching {
                val bytes = getApplication<Application>().contentResolver.openInputStream(from)!!.use { s ->
                    val out = java.io.ByteArrayOutputStream()
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val n = s.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        if (out.size() > PlaylistFile.MAX_BYTES)
                            throw PlaylistFile.BadFile("That file is too big to be an Ember playlists file")
                    }
                    out.toByteArray()
                }
                PlaylistFile.read(String(bytes))
            }
        }
        val added = r.getOrNull()?.let { Store.importPlaylists(it) }
        _toasts.tryEmit(when {
            added == null -> (r.exceptionOrNull() as? PlaylistFile.BadFile)?.message ?: "Couldn't open that file"
            added == 0 -> "You already have all of those playlists"
            else -> "Imported ${count(added)}"
        })
    }

    // ---------- downloaded playlists ----------
    val offlinePlaylists = Store.offlinePlaylists
    val playlistJobs = Downloads.playlistJobs

    /** Keep every song of a playlist on the phone, now and as songs are added. */
    fun downloadPlaylist(name: String) {
        val tracks = Store.playlists.value[name] ?: return
        Store.markOffline(name, true)
        val left = tracks.distinctBy { it.id }.count { it.id !in Downloads.saved.value }
        if (left == 0) { _toasts.tryEmit("\"$name\" is downloaded"); return }
        if (!_online.value) { _toasts.tryEmit("You're offline. \"$name\" downloads when you're back online"); return }
        Downloads.downloadAll(name, tracks)
        _toasts.tryEmit("Downloading $left song${if (left == 1) "" else "s"} from \"$name\"")
    }

    /** Stop keeping a playlist downloaded. Its songs are removed from the phone unless
     *  another downloaded playlist still has them. */
    fun removePlaylistDownload(name: String) {
        val tracks = Store.playlists.value[name].orEmpty()
        Store.markOffline(name, false)
        val keep = Store.offlinePlaylists.value.flatMap { Store.playlists.value[it].orEmpty() }.map { it.id }.toSet()
        val playing = _player.value.current?.id
        tracks.map { it.id }.distinct().filter { it !in keep && it != playing }.forEach { Downloads.delete(it) }
        _toasts.tryEmit("Removed the download of \"$name\"")
    }

    /** Finish downloads of playlists that gained songs or were cut off (app closed, offline). */
    private fun resumePlaylistDownloads() {
        if (!_online.value) return
        val lists = Store.playlists.value
        Store.offlinePlaylists.value.forEach { name ->
            val tracks = lists[name] ?: return@forEach
            if (tracks.any { it.id !in Downloads.saved.value }) Downloads.downloadAll(name, tracks)
        }
    }

    fun enqueueAll(tracks: List<Track>) {
        if (tracks.isEmpty()) return
        withPlayer { c ->
            val was = c.mediaItemCount
            c.addMediaItems(tracks.map { it.toMediaItem() })
            if (was == 0) c.prepare()
            _toasts.tryEmit("Added ${tracks.size} song${if (tracks.size == 1) "" else "s"} to the queue")
        }
    }

    fun removeFromPlaylist(name: String, t: Track) {
        Store.removeFromPlaylist(name, t.id)
        _toasts.tryEmit("Removed from \"$name\"")
    }

    // ---------- library arrangement (kept between launches) ----------
    fun setLibrarySortAz(on: Boolean) = Store.update { it.copy(libSortAz = on) }
    fun setLibraryGrid(on: Boolean) = Store.update { it.copy(libGrid = on) }

    // ---------- likes ----------
    fun isLiked(id: String) = Likes.isLiked(id)

    fun toggleLike(t: Track) {
        viewModelScope.launch {
            val on = Likes.toggle(t)
            _toasts.tryEmit(if (on) "Added to Liked Songs" else "Removed from Liked Songs")
        }
    }

    // ---------- lyrics ----------
    fun loadLyrics(t: Track, force: Boolean = false) {
        val cur = _lyrics.value
        if (!force && cur.id == t.id && (cur.loading || !cur.lyrics.isEmpty)) return
        _lyrics.value = LyricsState(id = t.id, loading = true)
        viewModelScope.launch {
            val r = runCatching { Py.lyrics(t) }
            _lyrics.update {
                if (it.id != t.id) it
                else LyricsState(id = t.id, loading = false, lyrics = r.getOrDefault(Lyrics()), failed = r.isFailure)
            }
        }
    }

    // ---------- Spotify import ----------
    private var importJob: Job? = null

    /** Paste a public Spotify playlist link: every song is looked up on YouTube Music
     *  and the ones found are saved as a playlist in Library. */
    fun importSpotify(link: String) {
        if (_import.value.running) return
        _import.value = ImportState(running = true)
        importJob = viewModelScope.launch {
            val head = runCatching { Py.spotifyFetch(link.trim()) }
            val (name, songs) = head.getOrElse {
                _import.value = ImportState(error = it.message?.substringAfterLast(": ")?.take(140)
                    ?: "Couldn't read that Spotify link")
                return@launch
            }
            _import.value = ImportState(running = true, name = name, total = songs.size)
            val found = mutableListOf<Track>()
            val missed = mutableListOf<String>()
            songs.forEachIndexed { i, song ->
                val hit = runCatching { Py.spotifyMatch(song) }.getOrNull()
                if (hit != null) { if (found.none { it.id == hit.id }) found += hit }
                else missed += "${song.title} · ${song.artist}"
                _import.update { it.copy(done = i + 1, found = found.size, missed = missed.toList()) }
            }
            var savedAs: String? = null
            if (found.isNotEmpty()) {
                var n = name.trim().ifBlank { "Spotify playlist" }
                val have = Store.playlists.value
                if (n in have) { var k = 2; while ("$n ($k)" in have) k++; n = "$n ($k)" }
                Store.savePlaylist(n, found)
                savedAs = n
            }
            _import.update {
                it.copy(running = false, savedAs = savedAs,
                    error = if (found.isEmpty()) "None of those songs were found on YouTube Music" else null)
            }
        }
    }

    fun clearImport() { if (!_import.value.running) _import.value = ImportState() }

    // ---------- Last.fm ----------
    fun refreshLastfm() { viewModelScope.launch { _lastfm.value = Py.lastfmStatus() } }

    fun lastfmLogin(key: String, secret: String, user: String, password: String, done: (String?) -> Unit) {
        viewModelScope.launch {
            val r = runCatching { Py.lastfmLogin(key.trim(), secret.trim(), user.trim(), password) }
            _lastfm.value = Py.lastfmStatus()
            done(r.exceptionOrNull()?.let { e ->
                (e.message ?: "Couldn't link Last.fm").lines().last().substringAfterLast("Error: ").take(140)
            })
        }
    }

    fun lastfmLogout() { viewModelScope.launch { Py.lastfmLogout(); _lastfm.value = Py.lastfmStatus() } }
    fun lastfmSetOn(on: Boolean) { viewModelScope.launch { Py.lastfmSetOn(on); _lastfm.value = Py.lastfmStatus() } }

    // ---------- playback settings ----------
    private fun tellService() = withPlayer { c ->
        c.sendCustomCommand(SessionCommand(PlaybackService.CMD_SETTINGS, Bundle.EMPTY), Bundle.EMPTY)
    }

    fun setNormalize(on: Boolean) { Store.update { it.copy(normalize = on) }; tellService() }
    fun setCrossfade(sec: Int) = Store.update { it.copy(crossfadeSec = sec.coerceIn(0, 8)) }

    fun setAutoOffline(on: Boolean) {
        Store.update { it.copy(autoOffline = on) }
        OfflineWorker.schedule(getApplication(), runNow = on)
    }

    fun setOfflineWifiOnly(on: Boolean) {
        Store.update { it.copy(offlineWifiOnly = on) }
        OfflineWorker.schedule(getApplication())
    }

    fun setOfflineCap(mb: Int) {
        Store.update { it.copy(offlineCapMb = mb.coerceIn(100, 10_000)) }
        OfflineWorker.schedule(getApplication())
    }

    fun setDataSaver(on: Boolean) = Store.update { it.copy(dataSaver = on) }
    fun setAutoplay(on: Boolean) = Store.update { it.copy(autoplay = on) }
    fun setGlass(on: Boolean) = Store.update { it.copy(glass = on) }

    /** A YouTube / YouTube Music link shared into the app. */
    fun openShared(videoId: String) {
        _toasts.tryEmit("Opening shared song")
        viewModelScope.launch {
            val t = runCatching { Py.song(videoId) }.getOrNull()
                ?: Track(id = videoId, title = "Shared song", artist = "YouTube")
            play(t)
        }
    }

    override fun onCleared() {
        controller?.release()
        controller = null
        super.onCleared()
    }
}
