package dev.senvor.ember.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Liked Songs. The list itself lives in taste.py (history.json), where a heart
 * also boosts the song and its artist in your mixes; this mirrors it for the UI.
 */
object Likes {
    private val _songs = MutableStateFlow<List<Track>>(emptyList())
    val songs: StateFlow<List<Track>> = _songs.asStateFlow()

    @Volatile private var loaded = false

    fun isLiked(id: String) = _songs.value.any { it.id == id }

    suspend fun load(force: Boolean = false) {
        if (loaded && !force) return
        runCatching { Py.liked() }.onSuccess { _songs.value = it; loaded = true }
    }

    /** Returns true if the song is liked afterwards. */
    suspend fun toggle(t: Track): Boolean {
        val on = !isLiked(t.id)
        _songs.value = if (on) listOf(t) + _songs.value.filter { it.id != t.id }
        else _songs.value.filter { it.id != t.id }
        if (on) Py.like(t) else Py.unlike(t.id)
        return on
    }
}
