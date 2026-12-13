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
    data class Saved(val track: Track, val file: File)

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

    fun download(track: Track) {
        if (track.id in _saved.value || track.id in _active.value) return
        _active.value = _active.value + (track.id to 0f)
        EmberApp.instance.scope.launch(Dispatchers.IO) {
            val part = File(dir, "${track.id}.part")
            try {
                val audio = Streams.resolve(track.id)
                val ext = if (audio.mime.contains("webm")) "webm" else "m4a"
                YtFetch.download(audio.url, audio.size, part) { p ->
                    _active.value = _active.value + (track.id to p)
                }
                val dest = File(dir, "${track.id}.$ext")
                if (!part.renameTo(dest)) error("Couldn't save the file")
                _saved.value = _saved.value + (track.id to Saved(track, dest))
                persist()
            } catch (e: Exception) {
                part.delete()
                Streams.forget(track.id)
                _errors.value = "Couldn't download ${track.title}"
            } finally {
                _active.value = _active.value - track.id
            }
        }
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
            if (f.isFile) id to Saved(Track.fromJson(e.getJSONObject("track")), f) else null
        }.toMap()
    }.getOrDefault(emptyMap())

    @Synchronized
    private fun persist() {
        val o = JSONObject()
        _saved.value.forEach { (id, s) ->
            o.put(id, JSONObject().put("track", s.track.toJson()).put("file", s.file.absolutePath))
        }
        index.parentFile?.mkdirs()
        index.writeText(o.toString())
    }
}
