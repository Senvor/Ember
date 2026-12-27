package dev.senvor.ember.data

import dev.senvor.ember.net.Http
import org.schabi.newpipe.extractor.ServiceList
import org.schabi.newpipe.extractor.stream.AudioStream
import org.schabi.newpipe.extractor.stream.DeliveryMethod
import java.util.concurrent.ConcurrentHashMap

/**
 * Finds the direct audio URL for a song with NewPipeExtractor, the Android
 * counterpart of what yt-dlp does on desktop. Results are cached for a few
 * hours, like ytm.stream_url.
 */
object Streams {
    data class Audio(val url: String, val mime: String, val bitrate: Int, val size: Long)

    private const val TTL_MS = 5L * 60 * 60 * 1000
    private val cache = ConcurrentHashMap<String, Pair<Audio, Long>>()
    private val locks = ConcurrentHashMap<String, Any>()

    fun cached(id: String): Boolean = cache[id]?.let { it.second > now() } == true

    /** Blocking. Call from a background thread. [lowData] picks the smallest stream. */
    fun resolve(id: String, lowData: Boolean = false, force: Boolean = false): Audio {
        val key = if (lowData) "$id#low" else id
        synchronized(locks.getOrPut(key) { Any() }) {
            val hit = cache[key]
            if (!force && hit != null && hit.second > now()) return hit.first
            val ex = ServiceList.YouTube.getStreamExtractor("https://www.youtube.com/watch?v=$id")
            ex.fetchPage()
            val streams = ex.audioStreams.filter {
                it.deliveryMethod == DeliveryMethod.PROGRESSIVE_HTTP && it.content.startsWith("http")
            }
            require(streams.isNotEmpty()) { "No audio stream for $id" }
            val pick = choose(streams, lowData)
            val audio = Audio(
                url = pick.content,
                mime = pick.format?.mimeType ?: "audio/mp4",
                bitrate = pick.averageBitrate,
                size = Regex("[?&]clen=(\\d+)").find(pick.content)?.groupValues?.get(1)?.toLongOrNull() ?: -1L,
            )
            cache[key] = audio to now() + TTL_MS
            return audio
        }
    }

    private fun choose(streams: List<AudioStream>, lowData: Boolean): AudioStream {
        // Opus (webm) is the best audio YouTube gives without Premium and sounds
        // better than its m4a at the same size. m4a is only the fallback.
        val opus = streams.filter { it.format?.suffix == "webm" }.ifEmpty { streams }
        val byRate = opus.sortedBy { it.averageBitrate }
        return if (lowData) byRate.first() else byRate.last()
    }

    fun forget(id: String) {
        cache.remove(id); cache.remove("$id#low")
    }

    /** Data saver on and we're on mobile data. */
    fun lowDataNow(): Boolean = Store.dataSaver && Http.isMetered()

    private fun now() = System.currentTimeMillis()
}
