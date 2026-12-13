package dev.senvor.ember.net

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.schabi.newpipe.extractor.services.youtube.YoutubeParsingHelper
import java.io.File
import java.io.IOException

/**
 * Reads YouTube audio the way YouTube's own apps do: in small numbered pieces
 * rather than one long request, which YouTube slows to a crawl. Each piece is
 * its own request, so a stalled connection only costs one piece.
 */
object YtFetch {
    const val CHUNK = 1L shl 20 // 1 MiB per request, about 30 s of audio
    private val BODY = byteArrayOf(0x78, 0).toRequestBody("application/octet-stream".toMediaType())

    private val counter = java.util.concurrent.atomic.AtomicInteger(0)

    /** Opens bytes [start, end] (inclusive). end < 0 means to the end of the file. */
    fun open(url: String, start: Long, end: Long): Response {
        val isPlayback = url.contains("/videoplayback")
        val full = if (isPlayback) "$url&rn=${counter.incrementAndGet()}" else url
        val b = Request.Builder().url(full)
            .header("Range", if (end >= 0) "bytes=$start-$end" else "bytes=$start-")
            .header("Accept-Encoding", "identity")
        if (YoutubeParsingHelper.isVisionOsStreamingUrl(url)) {
            b.header("User-Agent", YoutubeParsingHelper.getVisionOsUserAgent(null))
        } else {
            b.header("User-Agent", Http.DESKTOP_UA)
        }
        if (YoutubeParsingHelper.isWebStreamingUrl(url)) {
            b.header("Origin", "https://www.youtube.com").header("Referer", "https://www.youtube.com/")
        }
        if (isPlayback) b.post(BODY) else b.get()
        val res = Http.client.newCall(b.build()).execute()
        if (!res.isSuccessful) {
            val code = res.code
            res.close()
            throw HttpStatus(code)
        }
        return res
    }

    class HttpStatus(val code: Int) : IOException("HTTP $code")

    /** Saves the whole stream to [dest], reporting progress 0..1. */
    fun download(url: String, size: Long, dest: File, progress: (Float) -> Unit) {
        dest.outputStream().buffered().use { out ->
            if (size <= 0) {
                open(url, 0, -1).use { r -> r.body!!.byteStream().copyTo(out) }
                progress(1f)
                return
            }
            var pos = 0L
            val buf = ByteArray(64 * 1024)
            while (pos < size) {
                val end = minOf(pos + CHUNK * 2 - 1, size - 1)
                open(url, pos, end).use { r ->
                    val input = r.body!!.byteStream()
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        pos += n
                    }
                }
                progress(pos.toFloat() / size)
            }
        }
    }
}
