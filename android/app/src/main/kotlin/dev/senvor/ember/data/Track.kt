package dev.senvor.ember.data

import org.json.JSONArray
import org.json.JSONObject

/** A song, shaped like the dicts ytm.py returns. */
data class Track(
    val id: String,
    val title: String,
    val artist: String,
    val duration: String = "",
    val thumb: String = "",
    val artistId: String = "",
) {
    /** A small cover for lists. */
    val smallArt: String get() = art(226)

    /** A big cover for Now Playing and the lock screen. */
    val bigArt: String get() = art(720)

    private fun art(size: Int): String {
        val t = thumb
        return when {
            t.contains("googleusercontent.com") || t.contains("ggpht.com") ->
                t.replace(Regex("=w\\d+-h\\d+.*$"), "=w$size-h$size-l90-rj")
                    .let { if (it.contains("=w$size")) it else "$t=w$size-h$size" }
            t.contains("ytimg.com") -> "https://i.ytimg.com/vi/$id/hqdefault.jpg"
            t.isNotBlank() -> t
            else -> "https://i.ytimg.com/vi/$id/hqdefault.jpg"
        }
    }

    val shareUrl: String get() = "https://music.youtube.com/watch?v=$id"

    fun toJson(): JSONObject = JSONObject()
        .put("id", id).put("title", title).put("artist", artist)
        .put("duration", duration).put("thumb", thumb).put("artist_id", artistId)

    companion object {
        fun fromJson(o: JSONObject) = Track(
            id = o.optString("id"),
            title = o.optString("title").ifBlank { "Unknown" },
            artist = o.optString("artist").ifBlank { "Unknown" },
            duration = o.optString("duration"),
            thumb = o.optString("thumb"),
            artistId = o.optString("artist_id"),
        )

        fun listFrom(json: String?): List<Track> {
            if (json.isNullOrBlank()) return emptyList()
            val arr = JSONArray(json)
            return (0 until arr.length()).mapNotNull { i ->
                arr.optJSONObject(i)?.let(::fromJson)?.takeIf { it.id.isNotBlank() }
            }
        }

        fun listTo(tracks: List<Track>): String =
            JSONArray().apply { tracks.forEach { put(it.toJson()) } }.toString()
    }
}

/** A playlist on YouTube Music, as a search result. */
data class OnlinePlaylist(
    val id: String,
    val title: String,
    val author: String,
    val count: String = "",
    val thumb: String = "",
) {
    val subtitle: String get() = if (count.isNotBlank()) "$author · $count songs" else author

    companion object {
        fun listFrom(json: String?): List<OnlinePlaylist> {
            if (json.isNullOrBlank()) return emptyList()
            val arr = JSONArray(json)
            return (0 until arr.length()).mapNotNull { i ->
                arr.optJSONObject(i)?.let {
                    OnlinePlaylist(it.optString("id"), it.optString("title").ifBlank { "Playlist" },
                        it.optString("author"), it.optString("count"), it.optString("thumb"))
                }?.takeIf { it.id.isNotBlank() }
            }
        }
    }
}

/** One of your most played artists, with the cover of their most played song. */
data class TopArtist(
    val id: String,
    val name: String,
    val thumb: String = "",
) {
    /** A square cover big enough for a round avatar. */
    val art: String get() = when {
        thumb.contains("googleusercontent.com") || thumb.contains("ggpht.com") ->
            thumb.replace(Regex("=w\\d+-h\\d+.*$"), "=w226-h226-l90-rj")
                .let { if (it.contains("=w226")) it else "$thumb=w226-h226" }
        else -> thumb
    }

    companion object {
        fun listFrom(json: String?): List<TopArtist> {
            if (json.isNullOrBlank()) return emptyList()
            val arr = JSONArray(json)
            return (0 until arr.length()).mapNotNull { i ->
                arr.optJSONObject(i)?.let {
                    TopArtist(it.optString("id"), it.optString("name").ifBlank { "Unknown" },
                        it.optString("thumb"))
                }?.takeIf { it.id.isNotBlank() }
            }
        }
    }
}

/** "3:45" -> 225 seconds. */
fun parseDuration(s: String): Long =
    s.split(":").mapNotNull { it.trim().toLongOrNull() }.fold(0L) { acc, v -> acc * 60 + v }

fun formatTime(ms: Long): String {
    val sec = (ms.coerceAtLeast(0) / 1000)
    val h = sec / 3600
    val m = (sec % 3600) / 60
    val s = sec % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%d:%02d".format(m, s)
}
