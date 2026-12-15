package dev.senvor.ember.data

import android.content.Context
import dev.senvor.ember.EmberApp
import dev.senvor.ember.net.YtFetch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File

/**
 * Saved songs for offline play. The audio is kept exactly as YouTube sends it
 * (like the desktop app), in the app's own storage so no permission is needed.
 */
object Downloads {
    /** [auto]: fetched by Smart offline, so it may be cleaned up again. */
    data class Saved(val track: Track, val file: File, val auto: Boolean = false, val added: Long = 0)

    private lateinit var dir: File
    private lateinit var index: File

    private val _saved = MutableStateFlow<Map<String, Saved>>(emptyMap())
    val saved: StateFlow<Map<String, Saved>> = _saved.asStateFlow()

    /** Songs downloading right now: id -> progress 0..1 */
    private val _active = MutableStateFlow<Map<String, Float>>(emptyMap())
    val active: StateFlow<Map<String, Float>> = _active.asStateFlow()

    private val _errors = MutableStateFlow<String?>(null)
    val errors: StateFlow<String?> = _errors.asStateFlow()

    fun init(context: Context) {
        dir = context.filesDir.resolve("Songs").apply { mkdirs() }
        index = context.filesDir.resolve("ember/saved.json")
        _saved.value = load()
    }

    fun fileFor(id: String): File? = _saved.value[id]?.file?.takeIf { it.isFile }

    fun clearError() { _errors.value = null }

    /** Smart offline got it already: now it's yours, never cleaned up. */
    private fun keep(id: String) {
        val have = _saved.value[id] ?: return
        if (have.auto) { _saved.value = _saved.value + (id to have.copy(auto = false)); persist() }
    }

    /** Playlists whose songs are downloading right now (by name). */
    private val _playlistJobs = MutableStateFlow<Set<String>>(emptySet())
    val playlistJobs: StateFlow<Set<String>> = _playlistJobs.asStateFlow()

    /**
     * Download every song of a playlist, one after another, skipping the ones
     * already saved. Runs in the app's scope so it carries on when the screen closes.
     */
    fun downloadAll(name: String, tracks: List<Track>) {
        synchronized(this) {
            if (name in _playlistJobs.value) return
            _playlistJobs.value = _playlistJobs.value + name
        }
        EmberApp.instance.scope.launch(Dispatchers.IO) {
            var failed = 0
            try {
                for (t in tracks.distinctBy { it.id }) {
                    if (t.id in _saved.value) { keep(t.id); continue }
                    if (t.id in _active.value) continue      // a single download of it is already running
                    if (!fetch(t, auto = false)) failed++
                }
            } finally {
                _playlistJobs.value = _playlistJobs.value - name
            }
            if (failed > 0) _errors.value = "Couldn't download $failed song${if (failed == 1) "" else "s"} from \"$name\""
        }
    }

    fun download(track: Track) {
        if (track.id in _saved.value) { keep(track.id); return }
        if (track.id in _active.value) return
        EmberApp.instance.scope.launch(Dispatchers.IO) {
            if (!fetch(track, auto = false)) _errors.value = "Couldn't download ${track.title}"
        }
    }

    /** Blocking download for background work. True when the song is saved. */
    fun downloadNow(track: Track, auto: Boolean): Boolean {
        if (track.id in _saved.value) return true
        if (track.id in _active.value) return false
        return fetch(track, auto)
    }

    private fun fetch(track: Track, auto: Boolean): Boolean {
        _active.value = _active.value + (track.id to 0f)
        val part = File(dir, "${track.id}.part")
        return try {
            val audio = Streams.resolve(track.id)
            val ext = if (audio.mime.contains("webm")) "webm" else "m4a"
            YtFetch.download(audio.url, audio.size, part) { p ->
                _active.value = _active.value + (track.id to p)
            }
            val dest = File(dir, "${track.id}.$ext")
            if (!part.renameTo(dest)) error("Couldn't save the file")
            _saved.value = _saved.value + (track.id to Saved(track, dest, auto, System.currentTimeMillis()))
            persist()
            true
        } catch (e: Exception) {
            part.delete()
            Streams.forget(track.id)
            false
        } finally {
            _active.value = _active.value - track.id
        }
    }

    /** Bytes used by Smart offline's own downloads. */
    fun autoBytes(): Long = _saved.value.values.filter { it.auto }.sumOf { it.file.length() }

    /**
     * Smart offline clean-up: auto-downloads that left today's mixes go first,
     * then the oldest, until everything fits in [capBytes]. Songs you
     * downloaded yourself are never touched, nor the one playing ([skip]).
     */
    fun cleanupAuto(keep: Set<String>, capBytes: Long, skip: String? = null) {
        val auto = _saved.value.values.filter { it.auto }
            .sortedWith(compareBy<Saved>({ it.track.id in keep }, { it.added }))
        var total = auto.sumOf { it.file.length() }
        var map = _saved.value
        for (s in auto) {
            if (s.track.id in keep && total <= capBytes) continue
            if (s.track.id == skip) continue
            total -= s.file.length()
            s.file.delete()
            map = map - s.track.id
        }
        if (map.size != _saved.value.size) { _saved.value = map; persist() }
    }

    fun delete(id: String) {
        _saved.value[id]?.file?.delete()
        _saved.value = _saved.value - id
        persist()
    }

    private fun load(): Map<String, Saved> = runCatching {
        val o = JSONObject(index.readText())
        o.keys().asSequence().mapNotNull { id ->
            val e = o.getJSONObject(id)
            val f = File(e.optString("file"))
            if (f.isFile) id to Saved(Track.fromJson(e.getJSONObject("track")), f,
                e.optBoolean("auto"), e.optLong("added")) else null
        }.toMap()
    }.getOrDefault(emptyMap())

    @Synchronized
    private fun persist() {
        val o = JSONObject()
        _saved.value.forEach { (id, s) ->
            o.put(id, JSONObject().put("track", s.track.toJson()).put("file", s.file.absolutePath)
                .put("auto", s.auto).put("added", s.added))
        }
        index.parentFile?.mkdirs()
        index.writeText(o.toString())
    }
}
