package dev.senvor.ember.data

import android.content.Context
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * Calls into ember_bridge.py, which wraps the desktop app's ytm.py and taste.py.
 * Every call is blocking Python, so it always runs on the IO dispatcher.
 */
object Py {
    private val initLock = Mutex()
    @Volatile private var ready = false
    private lateinit var dataDir: String

    private val bridge: PyObject by lazy { Python.getInstance().getModule("ember_bridge") }

    /** Call once from Application.onCreate, before anything else uses Python. */
    fun setup(context: Context) {
        dataDir = context.filesDir.resolve("ember").apply { mkdirs() }.absolutePath
    }

    suspend fun warmUp() = withContext(Dispatchers.IO) { runCatching { ensure() } }

    private suspend fun ensure() {
        if (ready) return
        initLock.withLock {
            if (!ready) {
                bridge.callAttr("init", dataDir)
                ready = true
            }
        }
    }

    private suspend fun call(name: String, vararg args: Any?): PyObject? =
        withContext(Dispatchers.IO) {
            ensure()
            bridge.callAttr(name, *args)
        }

    private suspend fun tracks(name: String, vararg args: Any?): List<Track> =
        Track.listFrom(call(name, *args)?.toString())

    suspend fun search(query: String) = tracks("search", query, 30)
    suspend fun suggest(query: String): List<String> {
        val s = call("suggest", query)?.toString() ?: return emptyList()
        val a = org.json.JSONArray(s)
        return List(a.length()) { a.getString(it) }
    }
    suspend fun searchPlaylists(query: String): List<OnlinePlaylist> =
        OnlinePlaylist.listFrom(call("search_playlists", query, 20)?.toString())

    /** Diagnostics for the emulator test: which yt-dlp is loaded and what it finds. */
    suspend fun ytDlpStatus(query: String): String = call("yt_dlp_status", query)?.toString() ?: ""

    /** Every playable song in a YouTube Music playlist: (title, author, tracks). */
    suspend fun playlist(id: String): Triple<String, String, List<Track>> {
        val o = JSONObject(call("playlist", id).toString())
        return Triple(o.optString("title", "Playlist"), o.optString("author"),
            Track.listFrom(o.optJSONArray("tracks")?.toString()))
    }

    suspend fun related(id: String) = tracks("related", id, 15)
    suspend fun radio(id: String) = tracks("radio", id, 30)
    suspend fun dailyMix() = tracks("daily_mix", 30)
    suspend fun newFinds() = tracks("new_finds", 25)
    suspend fun topSongs() = tracks("top_songs", 20)
    suspend fun recent(n: Int = 10) = tracks("recent", n)
    suspend fun trendingIndia() = tracks("trending_india")

    /** The song played most recently, or null with no history yet. */
    suspend fun lastPlayed(): Track? {
        val s = call("last_played")?.toString()
        if (s.isNullOrBlank() || s == "null") return null
        return Track.fromJson(JSONObject(s)).takeIf { it.id.isNotBlank() }
    }

    /** Your most played artists right now. */
    suspend fun topArtists(n: Int = 8): List<TopArtist> =
        TopArtist.listFrom(call("top_artists", n)?.toString())

    /** Creator's Picks: (title, subtitle, tracks), read live from picks.json in the repo. */
    suspend fun picks(): Triple<String, String, List<Track>> {
        val o = JSONObject(call("picks").toString())
        return Triple(o.optString("title", "Creator's Picks"), o.optString("subtitle", ""),
            Track.listFrom(o.optJSONArray("tracks")?.toString()))
    }

    suspend fun song(id: String): Track? {
        val s = call("song", id)?.toString()
        if (s.isNullOrBlank() || s == "null") return null
        return Track.fromJson(JSONObject(s))
    }

    suspend fun artist(id: String): Pair<List<Track>, List<Pair<String, String>>> {
        val o = JSONObject(call("artist", id).toString())
        val songs = Track.listFrom(o.optJSONArray("songs")?.toString())
        val rel = o.optJSONArray("related")
        val related = (0 until (rel?.length() ?: 0)).map {
            val r = rel!!.getJSONObject(it)
            r.optString("id") to r.optString("name")
        }
        return songs to related
    }

    suspend fun played(t: Track) { runCatching { call("played", t.toJson().toString()) } }
    suspend fun skipped(t: Track) { runCatching { call("skipped", t.toJson().toString()) } }
}
