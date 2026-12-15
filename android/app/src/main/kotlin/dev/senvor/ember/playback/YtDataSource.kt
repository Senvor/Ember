package dev.senvor.ember.playback

import android.net.Uri
import androidx.media3.common.C
import androidx.media3.common.PlaybackException
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.BaseDataSource
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.FileDataSource
import dev.senvor.ember.data.Downloads
import androidx.media3.datasource.HttpDataSource
import dev.senvor.ember.data.Streams
import dev.senvor.ember.net.YtFetch
import okhttp3.Response
import java.io.IOException
import java.io.InputStream

/**
 * Plays `ember://yt/<videoId>` items. The real audio URL is looked up only when
 * the player actually needs the song (so a long queue costs nothing), then read
 * piece by piece with [YtFetch]. Expired links are refreshed once automatically.
 */
@UnstableApi
class YtDataSource : BaseDataSource(true) {

    class Factory : DataSource.Factory {
        override fun createDataSource(): DataSource = YtDataSource()
    }

    private var spec: DataSpec? = null
    private var url: String = ""
    private var total: Long = C.LENGTH_UNSET.toLong()
    private var position = 0L
    private var remaining = C.LENGTH_UNSET.toLong()
    private var response: Response? = null
    private var stream: InputStream? = null
    private var chunkLeft = 0L
    private var opened = false
    /** A saved song is read from disk instead, even if it was queued before it was saved. */
    private var local: FileDataSource? = null

    override fun open(dataSpec: DataSpec): Long {
        spec = dataSpec
        val id = idOf(dataSpec.uri)
        val file = id?.let { Downloads.fileFor(it) }
        if (file != null) {
            val f = FileDataSource()
            val len = f.open(dataSpec.buildUpon().setUri(Uri.fromFile(file)).build())
            local = f
            return len
        }
        transferInitializing(dataSpec)
        var refreshed = false
        while (true) {
            try {
                if (id != null) {
                    val audio = Streams.resolve(id, lowData = Streams.lowDataNow(), force = refreshed)
                    url = audio.url
                    total = audio.size
                } else {
                    url = dataSpec.uri.toString()
                    total = Regex("[?&]clen=(\\d+)").find(url)?.groupValues?.get(1)?.toLongOrNull() ?: -1
                }
                position = dataSpec.position
                remaining = when {
                    dataSpec.length != C.LENGTH_UNSET.toLong() -> dataSpec.length
                    total > 0 -> total - position
                    else -> C.LENGTH_UNSET.toLong()
                }
                openChunk()
                break
            } catch (e: YtFetch.HttpStatus) {
                // 403 usually means the link expired: look it up again, once.
                if (id != null && !refreshed && (e.code == 403 || e.code == 410)) {
                    Streams.forget(id); refreshed = true; continue
                }
                throw HttpDataSource.InvalidResponseCodeException(
                    e.code, null, e, emptyMap(), dataSpec, ByteArray(0))
            } catch (e: IOException) {
                throw HttpDataSource.HttpDataSourceException(
                    e, dataSpec, PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_FAILED,
                    HttpDataSource.HttpDataSourceException.TYPE_OPEN)
            } catch (e: Exception) {
                // Extraction failed (no network, video unavailable, blocked)
                throw HttpDataSource.HttpDataSourceException(
                    IOException(e.message ?: "Couldn't load this song", e), dataSpec,
                    PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_FAILED,
                    HttpDataSource.HttpDataSourceException.TYPE_OPEN)
            }
        }
        opened = true
        transferStarted(dataSpec)
        return remaining
    }

    private fun openChunk() {
        closeChunk()
        val end = if (total > 0) {
            var e = minOf(position + YtFetch.CHUNK - 1, total - 1)
            if (remaining != C.LENGTH_UNSET.toLong()) e = minOf(e, position + remaining - 1)
            e
        } else -1L
        val r = YtFetch.open(url, position, end)
        response = r
        stream = r.body!!.byteStream()
        chunkLeft = if (end >= 0) end - position + 1 else Long.MAX_VALUE
    }

    override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
        local?.let { return it.read(buffer, offset, length) }
        if (length == 0) return 0
        if (remaining == 0L) return C.RESULT_END_OF_INPUT
        try {
            if (chunkLeft <= 0L) {
                if (total > 0 && position >= total) return C.RESULT_END_OF_INPUT
                openChunk()
            }
            var want = minOf(length.toLong(), chunkLeft)
            if (remaining != C.LENGTH_UNSET.toLong()) want = minOf(want, remaining)
            val n = stream!!.read(buffer, offset, want.toInt())
            if (n < 0) {
                if (total > 0 && position < total) {
                    chunkLeft = 0 // server ended the piece early; ask for the rest
                    return read(buffer, offset, length)
                }
                return C.RESULT_END_OF_INPUT
            }
            position += n
            chunkLeft -= n
            if (remaining != C.LENGTH_UNSET.toLong()) remaining -= n
            bytesTransferred(n)
            return n
        } catch (e: IOException) {
            throw HttpDataSource.HttpDataSourceException(
                e, spec!!, PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_FAILED,
                HttpDataSource.HttpDataSourceException.TYPE_READ)
        }
    }

    override fun getUri(): Uri? = spec?.uri

    private fun closeChunk() {
        runCatching { stream?.close() }
        runCatching { response?.close() }
        stream = null; response = null
    }

    override fun close() {
        local?.let { runCatching { it.close() }; local = null }
        closeChunk()
        if (opened) {
            opened = false
            transferEnded()
        }
        spec = null
    }

    companion object {
        const val SCHEME = "ember"
        fun uriFor(id: String): Uri = Uri.parse("$SCHEME://yt/$id")
        fun idOf(uri: Uri): String? =
            if (uri.scheme == SCHEME) uri.lastPathSegment?.takeIf { it.isNotBlank() } else null
    }
}
