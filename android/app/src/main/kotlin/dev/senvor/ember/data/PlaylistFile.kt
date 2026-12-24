package dev.senvor.ember.data

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * Playlists in a file, to back them up or move them between a phone and a PC.
 * The desktop app reads and writes the same format (playlistfile.py).
 */
object PlaylistFile {
    const val VERSION = 1
    const val MAX_BYTES = 30 * 1024 * 1024
    private val ID = Regex("[A-Za-z0-9_-]{6,20}")

    /** Why a file can't be used, in words for the user. */
    class BadFile(message: String) : Exception(message)

    fun write(playlists: Map<String, List<Track>>): String {
        val lists = JSONArray()
        playlists.forEach { (name, tracks) ->
            lists.put(JSONObject().put("name", name).put("tracks", JSONArray(Track.listTo(tracks))))
        }
        return JSONObject().put("app", "Ember").put("kind", "playlists").put("version", VERSION)
            .put("playlists", lists).toString(1)
    }

    fun read(text: String): List<Pair<String, List<Track>>> {
        val o = try {
            JSONObject(text.removePrefix("\uFEFF"))
        } catch (e: JSONException) {
            throw BadFile("That isn't an Ember playlists file")
        }
        val lists = o.optJSONArray("playlists")
        if (o.optString("app") != "Ember" || o.optString("kind") != "playlists" || lists == null)
            throw BadFile("That isn't an Ember playlists file")
        if (o.optInt("version") > VERSION) throw BadFile("This file is from a newer Ember. Update Ember first")
        val out = (0 until lists.length()).mapNotNull { i ->
            val p = lists.optJSONObject(i) ?: return@mapNotNull null
            val tracks = Track.listFrom(p.optJSONArray("tracks")?.toString())
                .filter { ID.matches(it.id) }
                // The file may come from anyone: a cover is only ever a web link.
                .map { if (it.thumb.startsWith("https://")) it else it.copy(thumb = "") }
            if (tracks.isEmpty()) null
            else p.optString("name").trim().take(200).ifBlank { "Playlist" } to tracks
        }
        if (out.isEmpty()) throw BadFile("There are no playlists in that file")
        return out
    }

    /** [have] plus the new playlists, and how many were added. Nothing you have is changed:
     *  one you already have is skipped, a different one with the same name becomes "Name (2)". */
    fun merge(
        have: Map<String, List<Track>>, new: List<Pair<String, List<Track>>>,
    ): Pair<Map<String, List<Track>>, Int> {
        val out = LinkedHashMap(have)
        var added = 0
        for ((name, tracks) in new) {
            val ids = tracks.map { it.id }
            var n = name
            var k = 2
            while (out[n]?.let { l -> l.map { it.id } != ids } == true) n = "$name (${k++})"
            if (n !in out) { out[n] = tracks; added++ }
        }
        return out to added
    }
}
