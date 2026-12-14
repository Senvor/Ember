package dev.senvor.ember.data

import org.json.JSONObject

/** Lyrics for one song. Synced lines carry the time they start, in ms. */
data class Lyrics(
    val synced: Boolean = false,
    val lines: List<Line> = emptyList(),
    val source: String = "",
) {
    data class Line(val ms: Long, val text: String)

    val isEmpty: Boolean get() = lines.isEmpty()

    /** The line being sung at [positionMs], or -1 before the first one. */
    fun lineAt(positionMs: Long): Int {
        if (!synced) return -1
        var lo = 0
        var hi = lines.lastIndex
        var ans = -1
        while (lo <= hi) {
            val mid = (lo + hi) / 2
            if (lines[mid].ms <= positionMs) { ans = mid; lo = mid + 1 } else hi = mid - 1
        }
        return ans
    }

    companion object {
        fun from(json: String?): Lyrics {
            if (json.isNullOrBlank() || json == "null") return Lyrics()
            val o = JSONObject(json)
            val arr = o.optJSONArray("lines") ?: return Lyrics()
            val lines = (0 until arr.length()).mapNotNull { i ->
                val l = arr.optJSONArray(i) ?: return@mapNotNull null
                Line((l.optDouble(0, 0.0) * 1000).toLong(), l.optString(1, ""))
            }
            return Lyrics(o.optBoolean("synced"), lines, o.optString("source"))
        }
    }
}

/** One song from a Spotify playlist, before it's matched on YouTube Music. */
data class SpotifySong(val title: String, val artist: String, val durationMs: Long)

/** What Settings shows about Last.fm. */
data class LastFmStatus(
    val on: Boolean = false,
    val user: String = "",
    val linked: Boolean = false,
    val pending: Int = 0,
)
