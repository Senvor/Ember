package dev.senvor.ember.playback

import android.net.Uri
import android.os.Bundle
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.data.Downloads
import dev.senvor.ember.data.Track
import org.json.JSONObject

private const val KEY_TRACK = "ember.track"
private const val KEY_PARENT = "ember.parent"

/** A queue entry. Saved songs play from disk, the rest stream.
 *  [parent]: the Android Auto section it was browsed from, if any. */
@UnstableApi
fun Track.toMediaItem(parent: String? = null): MediaItem {
    val file = Downloads.fileFor(id)
    val extras = Bundle().apply {
        putString(KEY_TRACK, toJson().toString())
        if (parent != null) putString(KEY_PARENT, parent)
    }
    return MediaItem.Builder()
        .setMediaId(id)
        .setUri(if (file != null) Uri.fromFile(file) else YtDataSource.uriFor(id))
        .setMimeType(if (file != null && file.extension == "webm") "audio/webm" else null)
        .setMediaMetadata(
            MediaMetadata.Builder()
                .setTitle(title)
                .setArtist(artist)
                .setArtworkUri(Uri.parse(bigArt))
                .setIsPlayable(true)
                .setIsBrowsable(false)
                .setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
                .setExtras(extras)
                .build()
        )
        .build()
}

fun MediaItem.track(): Track? {
    val json = mediaMetadata.extras?.getString(KEY_TRACK)
    if (json != null) return runCatching { Track.fromJson(JSONObject(json)) }.getOrNull()
    if (mediaId.isBlank()) return null
    return Track(
        id = mediaId,
        title = mediaMetadata.title?.toString() ?: "Unknown",
        artist = mediaMetadata.artist?.toString() ?: "Unknown",
        thumb = mediaMetadata.artworkUri?.toString() ?: "",
    )
}

/** The Android Auto section a browsed song came from. */
fun MediaItem.parentId(): String? = mediaMetadata.extras?.getString(KEY_PARENT)
