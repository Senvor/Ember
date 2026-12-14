package dev.senvor.ember.playback

import android.app.PendingIntent
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.DefaultMediaNotificationProvider
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService
import androidx.media3.session.SessionCommand
import androidx.media3.session.SessionResult
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import dev.senvor.ember.R
import dev.senvor.ember.data.Py
import dev.senvor.ember.data.Store
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Plays music in the background, with the notification, lock screen controls,
 * headphone buttons and Bluetooth. It also does what the desktop app's player
 * loop does: learns your taste, fills the queue when it runs out, and remembers
 * the queue between launches.
 */
@UnstableApi
class PlaybackService : MediaSessionService() {

    private lateinit var player: ExoPlayer
    private var session: MediaSession? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val handler = Handler(Looper.getMainLooper())

    // taste learning, same rules as the desktop app
    private var playedMs = 0L
    private var lastTick = 0L
    private var reported = false
    private var current: Track? = null
    private var autoplayJob: Job? = null
    private var sleepAt = 0L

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
        session = MediaSession.Builder(this, player)
            .setSessionActivity(open)
            .setCallback(callback)
            .build()

        setMediaNotificationProvider(
            DefaultMediaNotificationProvider.Builder(this).build().apply {
                setSmallIcon(R.drawable.ic_notification)
            }
        )

        Store.loadQueue()?.let { q ->
            player.setMediaItems(q.tracks.map { it.toMediaItem() }, q.index, q.positionMs)
        }
        handler.post(ticker)
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo) = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        // Swiped away from recents: stop the music and close for real, even
        // mid-song. The queue is saved, so the next launch picks up here.
        saveQueue()
        player.pause()
        player.stop()
        pauseAllPlayersAndStopSelf()
    }

    override fun onDestroy() {
        saveQueue()
        handler.removeCallbacksAndMessages(null)
        scope.cancel()
        session?.run { release(); session = null }
        player.release()
        super.onDestroy()
    }

    // ---------- learning ----------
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
            }
            lastTick = now
            if (sleepAt > 0 && now >= sleepAt) {
                sleepAt = 0
                player.pause()
            }
            handler.postDelayed(this, 1000)
        }
    }

    private val listener = object : Player.Listener {
        override fun onMediaItemTransition(item: MediaItem?, reason: Int) {
            val prev = current
            if (prev != null && !reported && playedMs < 15_000 &&
                reason == Player.MEDIA_ITEM_TRANSITION_REASON_SEEK
            ) {
                scope.launch { Py.skipped(prev) }
            }
            current = item?.track()
            playedMs = 0; reported = false
            saveQueue()
            maybeAutoplay()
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
        }

        override fun onPlayerError(error: PlaybackException) {
            // Skip a song that won't load instead of stopping the music.
            if (player.hasNextMediaItem()) {
                player.seekToNextMediaItem()
                player.prepare()
                player.play()
            }
        }
    }

    /** When the queue is about to run out, add related songs (like desktop Auto play). */
    private fun maybeAutoplay() {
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

    // ---------- session ----------
    private val callback = object : MediaSession.Callback {
        override fun onConnect(
            session: MediaSession,
            controller: MediaSession.ControllerInfo
        ): MediaSession.ConnectionResult {
            val commands = MediaSession.ConnectionResult.DEFAULT_SESSION_COMMANDS.buildUpon()
                .add(SessionCommand(CMD_SLEEP, Bundle.EMPTY))
                .build()
            return MediaSession.ConnectionResult.AcceptedResultBuilder(session)
                .setAvailableSessionCommands(commands)
                .build()
        }

        // Items sent from the app (or Bluetooth/Assistant) arrive without their
        // play address; rebuild them from the song info they carry.
        override fun onAddMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>
        ): ListenableFuture<MutableList<MediaItem>> =
            Futures.immediateFuture(
                mediaItems.mapNotNull { it.track()?.toMediaItem() }.toMutableList()
            )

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
        const val ARG_MINUTES = "minutes"
    }
}
