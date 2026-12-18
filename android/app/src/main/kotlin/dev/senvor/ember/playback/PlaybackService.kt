package dev.senvor.ember.playback

import android.app.PendingIntent
import android.content.Intent
import android.media.audiofx.LoudnessEnhancer
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.DefaultMediaNotificationProvider
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaSession
import androidx.media3.session.SessionCommand
import androidx.media3.session.SessionResult
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import dev.senvor.ember.R
import dev.senvor.ember.data.Likes
import dev.senvor.ember.data.Py
import dev.senvor.ember.data.Store
import dev.senvor.ember.data.Streams
import dev.senvor.ember.data.Track
import dev.senvor.ember.data.parseDuration
import dev.senvor.ember.ui.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.guava.future
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.pow

/**
 * Plays music in the background, with the notification, lock screen controls,
 * headphone buttons, Bluetooth, the home-screen widget and Android Auto. It
 * also does what the desktop app's player loop does: learns your taste, fills
 * the queue when it runs out, evens out loudness, fades between songs,
 * scrobbles to Last.fm, and remembers the queue between launches.
 */
@UnstableApi
class PlaybackService : MediaLibraryService() {

    private lateinit var player: ExoPlayer
    private var session: MediaLibrarySession? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val handler = Handler(Looper.getMainLooper())

    // taste learning, same rules as the desktop app
    private var playedMs = 0L
    private var lastTick = 0L
    private var reported = false
    private var current: Track? = null
    private var autoplayJob: Job? = null
    private var sleepAt = 0L

    // loudness normalisation: a volume cut, or a LoudnessEnhancer boost
    private var normVolume = 1f
    private var enhancer: LoudnessEnhancer? = null
    private var gainJob: Job? = null

    // crossfade: fade in after an automatic song change, fade out before the next
    private var fadeIn = false
    private var prefetched: String? = null

    // Android Auto: songs shown while browsing, so a pick (which arrives as a bare id) plays right
    private val browsed = java.util.concurrent.ConcurrentHashMap<String, Pair<String, Track>>()

    // Last.fm
    private var startedAtSec = 0L
    private var scrobbled = false

    override fun onCreate() {
        super.onCreate()
        val dataSource = DefaultDataSource.Factory(this, YtDataSource.Factory())
        player = ExoPlayer.Builder(this)
            .setMediaSourceFactory(DefaultMediaSourceFactory(dataSource))
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC)
                    .build(),
                /* handleAudioFocus = */ true
            )
            .setHandleAudioBecomingNoisy(true) // pause when headphones come out
            .setWakeMode(C.WAKE_MODE_NETWORK)
            .setLoadControl(
                // a modest buffer, kind to RAM and data, like the desktop app
                DefaultLoadControl.Builder()
                    .setBufferDurationsMs(15_000, 60_000, 1_500, 3_000)
                    .build()
            )
            .build()
        player.addListener(listener)

        val open = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        session = MediaLibrarySession.Builder(this, player, callback)
            .setSessionActivity(open)
            .build()

        setMediaNotificationProvider(
            DefaultMediaNotificationProvider.Builder(this).build().apply {
                setSmallIcon(R.drawable.ic_notification)
            }
        )

        Store.loadQueue()?.let { q ->
            player.setMediaItems(q.tracks.map { it.toMediaItem() }, q.index, q.positionMs)
        }
        current = player.currentMediaItem?.track()
        handler.post(ticker)
        updateWidget()
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaLibrarySession? = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        // Swiped away from recents: stop the music and close for real, even
        // mid-song. The queue is saved, so the next launch picks up here.
        saveQueue()
        player.pause()
        player.stop()
        EmberWidget.update(this, current, false)
        pauseAllPlayersAndStopSelf()
    }

    override fun onDestroy() {
        saveQueue()
        handler.removeCallbacksAndMessages(null)
        scope.cancel()
        runCatching { enhancer?.release() }
        enhancer = null
        session?.run { release(); session = null }
        player.release()
        super.onDestroy()
    }

    // ---------- learning, crossfade, scrobbling ----------
    private val ticker = object : Runnable {
        override fun run() {
            val now = System.currentTimeMillis()
            if (player.isPlaying) {
                playedMs += now - lastTick
                val t = current
                if (!reported && t != null && playedMs >= 30_000) {
                    reported = true
                    scope.launch { Py.played(t) }
                }
                if (!scrobbled && t != null) {
                    val dur = player.duration.takeIf { it > 0 } ?: (parseDuration(t.duration) * 1000)
                    // Last.fm's rule: songs over 30 s, after half of it or 4 minutes
                    if (dur >= 30_000 && playedMs >= minOf(dur / 2, 240_000L)) {
                        scrobbled = true
                        val started = startedAtSec
                        scope.launch { Py.lastfmScrobble(t, started, dur / 1000) }
                    }
                }
                prefetchNext()
            }
            lastTick = now
            if (sleepAt > 0 && now >= sleepAt) {
                sleepAt = 0
                player.pause()
            }
            val fading = applyVolume()
            handler.postDelayed(this, if (fading) 100 else 500)
        }
    }

    /** Volume = loudness normalisation x crossfade ramp. True while a fade is running. */
    private fun applyVolume(): Boolean {
        val xf = Store.current.crossfadeSec * 1000L
        var fade = 1f
        var fading = false
        if (xf > 0 && player.mediaItemCount > 0) {
            val pos = player.currentPosition
            val dur = player.duration
            if (fadeIn && pos < xf) { fade = (pos.toFloat() / xf).coerceIn(0f, 1f); fading = true }
            val goesOn = player.hasNextMediaItem() && player.repeatMode != Player.REPEAT_MODE_ONE
            if (dur > xf * 2 && goesOn && dur - pos < xf) {
                fade = minOf(fade, ((dur - pos).toFloat() / xf).coerceIn(0f, 1f)); fading = true
            }
        }
        val v = (normVolume * fade).coerceIn(0f, 1f)
        if (kotlin.math.abs(player.volume - v) > 0.005f) player.volume = v
        return fading
    }

    /** Gapless: ExoPlayer already plays one song straight into the next; we just
     *  look the next song's audio address up early so there's nothing to wait for. */
    private fun prefetchNext() {
        val dur = player.duration
        if (dur <= 0 || dur - player.currentPosition > 30_000 || !player.hasNextMediaItem()) return
        val next = player.getMediaItemAt(player.nextMediaItemIndex)
        val id = next.mediaId
        if (id == prefetched || dev.senvor.ember.data.Downloads.fileFor(id) != null) return
        prefetched = id
        scope.launch(Dispatchers.IO) {
            runCatching { Streams.resolve(id, lowData = Streams.lowDataNow()) }
            if (Store.current.normalize) runCatching { Py.loudnessGain(id) }
        }
    }

    // ---------- loudness ----------
    private fun applyGain(t: Track?) {
        gainJob?.cancel()
        if (t == null || !Store.current.normalize) { setGain(0f); return }
        gainJob = scope.launch {
            val db = runCatching { Py.loudnessGain(t.id) }.getOrDefault(0f)
            if (player.currentMediaItem?.mediaId == t.id) setGain(db)
        }
    }

    private fun setGain(db: Float) {
        normVolume = if (db < 0) 10f.pow(db / 20f) else 1f
        val mb = if (db > 0) (db * 100).toInt() else 0
        runCatching {
            if (mb > 0) {
                val e = enhancer ?: LoudnessEnhancer(player.audioSessionId).also { enhancer = it }
                e.setTargetGain(mb)
                e.enabled = true
            } else enhancer?.enabled = false
        }
        applyVolume()
    }

    private val listener = object : Player.Listener {
        override fun onMediaItemTransition(item: MediaItem?, reason: Int) {
            val prev = current
            // Left in the first 30 s: a skip (same rule as the desktop's taste.SKIP_SECONDS).
            if (prev != null && !reported && playedMs < 30_000 &&
                reason == Player.MEDIA_ITEM_TRANSITION_REASON_SEEK
            ) {
                scope.launch { Py.skipped(prev) }
            }
            // Played to the end: counts a little more than a play.
            if (prev != null && reason == Player.MEDIA_ITEM_TRANSITION_REASON_AUTO) {
                scope.launch { Py.completed(prev) }
            }
            current = item?.track()
            playedMs = 0; reported = false; scrobbled = false
            startedAtSec = System.currentTimeMillis() / 1000
            fadeIn = reason == Player.MEDIA_ITEM_TRANSITION_REASON_AUTO
            applyGain(current)
            current?.let { t ->
                val dur = parseDuration(t.duration)
                scope.launch { Py.lastfmNowPlaying(t, dur) }
            }
            saveQueue()
            maybeAutoplay()
            updateWidget()
            // Offline and this song isn't saved: it can't stream, so move on to a saved one.
            handler.post { skipToSavedIfOffline() }
        }

        override fun onTimelineChanged(timeline: androidx.media3.common.Timeline, reason: Int) {
            if (reason == Player.TIMELINE_CHANGE_REASON_PLAYLIST_CHANGED) {
                saveQueue(); maybeAutoplay()
            }
        }

        override fun onPlayWhenReadyChanged(playWhenReady: Boolean, reason: Int) {
            // "End of song" sleep timer did its job: back to normal.
            if (reason == Player.PLAY_WHEN_READY_CHANGE_REASON_END_OF_MEDIA_ITEM) {
                player.pauseAtEndOfMediaItems = false
            }
        }

        override fun onIsPlayingChanged(isPlaying: Boolean) {
            if (!isPlaying) saveQueue()
            updateWidget()
        }

        override fun onAudioSessionIdChanged(audioSessionId: Int) {
            runCatching { enhancer?.release() }
            enhancer = null
            applyGain(current)
        }

        override fun onPositionDiscontinuity(
            oldPosition: Player.PositionInfo, newPosition: Player.PositionInfo, reason: Int
        ) {
            if (reason == Player.DISCONTINUITY_REASON_SEEK) fadeIn = false
        }

        override fun onPlayerError(error: PlaybackException) {
            // Skip a song that won't load instead of stopping the music. Not when the
            // internet is down, though: every song would fail and the whole queue would
            // be skipped through in seconds. Then it waits for the user to press play.
            val offline = error.errorCode == PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_FAILED ||
                error.errorCode == PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_TIMEOUT
            if (offline && !dev.senvor.ember.data.Connectivity.isOnline) {
                // Really offline: jump to the next saved song (or pause and say so).
                if (skipToSavedIfOffline()) { player.prepare(); player.play() }
                return
            }
            if (!offline && player.hasNextMediaItem()) {
                player.seekToNextMediaItem()
                player.prepare()
                player.play()
            }
        }
    }

    private fun updateWidget() {
        EmberWidget.update(this, player.currentMediaItem?.track(), player.isPlaying || player.playWhenReady && player.playbackState == Player.STATE_BUFFERING)
    }

    /** When the queue is about to run out, add related songs (like desktop Auto play). */
    private fun isSaved(i: Int): Boolean =
        dev.senvor.ember.data.Downloads.fileFor(player.getMediaItemAt(i).mediaId) != null

    /**
     * While offline only saved songs can play. If the current song isn't saved, seek to the
     * next saved one in play order (shuffle respected); if none is left, pause and say so.
     * A saved song that is playing is never touched. True when it moved to a saved song.
     */
    private fun skipToSavedIfOffline(): Boolean {
        if (dev.senvor.ember.data.Connectivity.isOnline) return false
        val n = player.mediaItemCount
        val cur = player.currentMediaItemIndex
        if (n == 0 || cur !in 0 until n || isSaved(cur)) return false
        val tl = player.currentTimeline
        var i = cur
        for (step in 0 until n) {
            i = tl.getNextWindowIndex(i, Player.REPEAT_MODE_OFF, player.shuffleModeEnabled)
            if (i == C.INDEX_UNSET) break
            if (isSaved(i)) {
                player.seekToDefaultPosition(i)
                return true
            }
        }
        if (player.playWhenReady || player.isPlaying) {
            player.pause()
            android.widget.Toast.makeText(this, "You're offline and no saved songs are left in the queue",
                android.widget.Toast.LENGTH_LONG).show()
        }
        return false
    }

    private fun maybeAutoplay() {
        // Related songs need the internet; offline, the queue just ends.
        if (!dev.senvor.ember.data.Connectivity.isOnline) return
        if (!Store.autoplay || player.repeatMode != Player.REPEAT_MODE_OFF) return
        val count = player.mediaItemCount
        if (count == 0 || player.currentMediaItemIndex < count - 1) return
        val seed = player.currentMediaItem?.track() ?: return
        if (autoplayJob?.isActive == true) return
        autoplayJob = scope.launch {
            val more = runCatching { withContext(Dispatchers.IO) { Py.related(seed.id) } }
                .getOrDefault(emptyList())
            val have = (0 until player.mediaItemCount).map { player.getMediaItemAt(it).mediaId }.toSet()
            val fresh = more.filter { it.id !in have }.take(10)
            if (fresh.isNotEmpty() && player.currentMediaItem?.mediaId == seed.id) {
                player.addMediaItems(fresh.map { it.toMediaItem() })
            }
        }
    }

    private fun saveQueue() {
        val n = player.mediaItemCount
        if (n == 0) { Store.saveQueue(emptyList(), 0, 0); return }
        val tracks = (0 until n).mapNotNull { player.getMediaItemAt(it).track() }
        val index = player.currentMediaItemIndex
        val pos = player.currentPosition
        scope.launch(Dispatchers.IO) { Store.saveQueue(tracks, index, pos) }
    }

    // ---------- Android Auto: what you can browse in the car ----------
    private fun folder(id: String, title: String, sub: String = ""): MediaItem =
        MediaItem.Builder()
            .setMediaId(id)
            .setMediaMetadata(
                MediaMetadata.Builder()
                    .setTitle(title)
                    .setSubtitle(sub)
                    .setIsBrowsable(true)
                    .setIsPlayable(false)
                    .setMediaType(MediaMetadata.MEDIA_TYPE_FOLDER_PLAYLISTS)
                    .build()
            )
            .build()

    private suspend fun section(id: String): List<Track> = withContext(Dispatchers.IO) {
        runCatching {
            when {
                id == ROOT_DAILY -> Py.dailyMix()
                id == ROOT_REPEAT -> Py.topSongs()
                id == ROOT_RECENT -> Py.recent(25)
                id == ROOT_LIKED -> { Likes.load(force = true); Likes.songs.value }
                id.startsWith(PL_PREFIX) -> Store.playlists.value[id.removePrefix(PL_PREFIX)].orEmpty()
                else -> emptyList()
            }
        }.getOrDefault(emptyList())
    }

    private fun children(parentId: String): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> =
        scope.future {
            val items: List<MediaItem> = when (parentId) {
                ROOT -> listOf(
                    folder(ROOT_DAILY, "Daily Mix", "Made from your plays"),
                    folder(ROOT_REPEAT, "On repeat", "Your most played"),
                    folder(ROOT_RECENT, "Recently played"),
                    folder(ROOT_LIKED, "Liked Songs"),
                    folder(ROOT_PLAYLISTS, "Playlists"),
                )
                ROOT_PLAYLISTS -> Store.playlists.value.map { (name, tracks) ->
                    folder(PL_PREFIX + name, name, "${tracks.size} songs")
                }
                else -> section(parentId).map { t ->
                    browsed[t.id] = parentId to t
                    t.toMediaItem(parentId)
                }
            }
            LibraryResult.ofItemList(ImmutableList.copyOf(items), null)
        }

    /** The song an incoming item stands for: its own info, or what we showed in Android Auto. */
    private fun resolve(item: MediaItem): Track? {
        if (item.mediaMetadata.extras?.containsKey("ember.track") != true) {
            browsed[item.mediaId]?.let { return it.second }
        }
        return item.track()
    }

    // ---------- session ----------
    private val callback = object : MediaLibrarySession.Callback {
        override fun onConnect(
            session: MediaSession,
            controller: MediaSession.ControllerInfo
        ): MediaSession.ConnectionResult {
            val commands = MediaSession.ConnectionResult.DEFAULT_SESSION_AND_LIBRARY_COMMANDS.buildUpon()
                .add(SessionCommand(CMD_SLEEP, Bundle.EMPTY))
                .build()
            return MediaSession.ConnectionResult.AcceptedResultBuilder(session)
                .setAvailableSessionCommands(commands)
                .build()
        }

        override fun onGetLibraryRoot(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            params: LibraryParams?
        ): ListenableFuture<LibraryResult<MediaItem>> =
            Futures.immediateFuture(LibraryResult.ofItem(folder(ROOT, "Ember"), params))

        override fun onGetChildren(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            parentId: String,
            page: Int,
            pageSize: Int,
            params: LibraryParams?
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> = children(parentId)

        override fun onGetItem(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            mediaId: String
        ): ListenableFuture<LibraryResult<MediaItem>> {
            val names = mapOf(ROOT to "Ember", ROOT_DAILY to "Daily Mix", ROOT_REPEAT to "On repeat",
                ROOT_RECENT to "Recently played", ROOT_LIKED to "Liked Songs", ROOT_PLAYLISTS to "Playlists")
            names[mediaId]?.let { return Futures.immediateFuture(LibraryResult.ofItem(folder(mediaId, it), null)) }
            if (mediaId.startsWith(PL_PREFIX)) {
                return Futures.immediateFuture(LibraryResult.ofItem(folder(mediaId, mediaId.removePrefix(PL_PREFIX)), null))
            }
            return Futures.immediateFuture(LibraryResult.ofError(LibraryResult.RESULT_ERROR_BAD_VALUE))
        }

        // Items sent from the app (or Bluetooth/Assistant) arrive without their
        // play address; rebuild them from the song info they carry.
        override fun onAddMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>
        ): ListenableFuture<MutableList<MediaItem>> =
            Futures.immediateFuture(
                mediaItems.mapNotNull { resolve(it)?.toMediaItem() }.toMutableList()
            )

        // A song picked in Android Auto plays with the rest of its section after it.
        override fun onSetMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>,
            startIndex: Int,
            startPositionMs: Long
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> {
            val one = mediaItems.singleOrNull()
            val parent = one?.parentId() ?: one?.let { browsed[it.mediaId]?.first }
            if (parent == null) {
                val items = mediaItems.mapNotNull { resolve(it)?.toMediaItem() }
                return Futures.immediateFuture(
                    MediaSession.MediaItemsWithStartPosition(items, startIndex.coerceAtLeast(0), startPositionMs))
            }
            val picked = mediaItems.single().mediaId
            return scope.future {
                val list = section(parent)
                val at = list.indexOfFirst { it.id == picked }
                if (at < 0) {
                    MediaSession.MediaItemsWithStartPosition(
                        mediaItems.mapNotNull { resolve(it)?.toMediaItem() }, 0, startPositionMs)
                } else {
                    MediaSession.MediaItemsWithStartPosition(list.map { it.toMediaItem() }, at, C.TIME_UNSET)
                }
            }
        }

        // Play pressed on the widget, headphones or the car while Ember was closed.
        override fun onPlaybackResumption(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> {
            val q = Store.loadQueue()
                ?: return Futures.immediateFailedFuture(UnsupportedOperationException("Nothing to resume"))
            return Futures.immediateFuture(
                MediaSession.MediaItemsWithStartPosition(q.tracks.map { it.toMediaItem() }, q.index, q.positionMs))
        }

        override fun onCustomCommand(
            session: MediaSession,
            controller: MediaSession.ControllerInfo,
            customCommand: SessionCommand,
            args: Bundle
        ): ListenableFuture<SessionResult> {
            if (customCommand.customAction == CMD_SLEEP) {
                val minutes = args.getInt(ARG_MINUTES, 0)
                setSleep(minutes)
                return Futures.immediateFuture(SessionResult(SessionResult.RESULT_SUCCESS))
            }
            if (customCommand.customAction == CMD_SETTINGS) {
                // Normalisation or crossfade changed in Settings: apply now.
                applyGain(current)
                return Futures.immediateFuture(SessionResult(SessionResult.RESULT_SUCCESS))
            }
            return super.onCustomCommand(session, controller, customCommand, args)
        }
    }

    /** minutes > 0: pause after that long. -1: at the end of this song. 0: off. */
    private fun setSleep(minutes: Int) {
        sleepAt = 0
        player.pauseAtEndOfMediaItems = false
        when {
            minutes > 0 -> sleepAt = System.currentTimeMillis() + minutes * 60_000L
            minutes == -1 -> player.pauseAtEndOfMediaItems = true
        }
    }

    companion object {
        const val CMD_SLEEP = "ember.sleep"
        const val CMD_SETTINGS = "ember.settings"
        const val ARG_MINUTES = "minutes"

        const val ROOT = "ember.root"
        const val ROOT_DAILY = "ember.daily"
        const val ROOT_REPEAT = "ember.repeat"
        const val ROOT_RECENT = "ember.recent"
        const val ROOT_LIKED = "ember.liked"
        const val ROOT_PLAYLISTS = "ember.playlists"
        const val PL_PREFIX = "ember.pl:"
    }
}
