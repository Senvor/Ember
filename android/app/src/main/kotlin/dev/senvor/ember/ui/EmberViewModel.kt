package dev.senvor.ember.ui

import android.app.Application
import android.content.ComponentName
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
import dev.senvor.ember.data.Downloads
import dev.senvor.ember.data.OnlinePlaylist
import dev.senvor.ember.data.Py
import dev.senvor.ember.data.Store
import dev.senvor.ember.data.TopArtist
import dev.senvor.ember.data.Track
import dev.senvor.ember.data.Updater
import dev.senvor.ember.playback.PlaybackService
import dev.senvor.ember.playback.toMediaItem
import dev.senvor.ember.playback.track
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.guava.await
import kotlinx.coroutines.launch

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
            val u = Updater.check()
            _update.value = u
            _updateStep.value = if (u == null) UpdateStep.UpToDate else UpdateStep.Idle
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
                .onFailure { _updateStep.value = UpdateStep.Failed("Couldn't download the update. Try again.") }
        }
    }

    /** Sleep timer: wall-clock end time, -1 for end of song, 0 for off. */
    private val _sleep = MutableStateFlow(0L)
    val sleep = _sleep.asStateFlow()

    private val _toasts = MutableSharedFlow<String>(extraBufferCapacity = 4)
    val toasts = _toasts.asSharedFlow()

    val saved = Downloads.saved
    val downloading = Downloads.active
    val playlists = Store.playlists
    val settings = Store.settings

    private var searchJob: Job? = null

    init {
        connect()
        loadHome()
        viewModelScope.launch { _update.value = Updater.check() }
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
                delay(500)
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
                val r = runCatching { fetch() }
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
            val r = runCatching { Py.search(query) }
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

    /** Keep an online playlist in Library, under its own name. */
    fun keepPlaylist(name: String, tracks: List<Track>) {
        if (tracks.isEmpty()) return
        var n = name.trim().ifBlank { "Playlist" }
        val existing = Store.playlists.value
        if (n in existing && existing[n] != tracks) {
            var i = 2
            while ("$n ($i)" in existing) i++
            n = "$n ($i)"
        }
        Store.savePlaylist(n, tracks)
        _toasts.tryEmit("Saved \"$n\" to your playlists")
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

    fun startRadio(track: Track) {
        _toasts.tryEmit("Starting a radio from ${track.title}")
        viewModelScope.launch {
            val more = runCatching { Py.radio(track.id) }.getOrDefault(emptyList())
            val list = listOf(track) + more.filter { it.id != track.id }
            playAll(list)
        }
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
    fun jumpTo(index: Int) = withPlayer { c -> c.seekTo(index, 0); c.prepare(); c.play() }
    fun removeAt(index: Int) = withPlayer { it.removeMediaItem(index) }
    fun move(from: Int, to: Int) = withPlayer { c ->
        if (to in 0 until c.mediaItemCount) c.moveMediaItem(from, to)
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
