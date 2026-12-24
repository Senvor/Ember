package dev.senvor.ember.data

import android.content.Context
import android.content.SharedPreferences
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** Settings, the saved queue and playlists, kept in the app's private storage. */
object Store {
    private lateinit var prefs: SharedPreferences
    private lateinit var dir: File

    private val _playlists = MutableStateFlow<Map<String, List<Track>>>(emptyMap())
    val playlists: StateFlow<Map<String, List<Track>>> = _playlists.asStateFlow()

    /** Playlists the user chose to keep downloaded (by name). Their songs live in [Downloads]. */
    private val _offlinePlaylists = MutableStateFlow<Set<String>>(emptySet())
    val offlinePlaylists: StateFlow<Set<String>> = _offlinePlaylists.asStateFlow()

    private val _settings = MutableStateFlow(Settings())
    val settings: StateFlow<Settings> = _settings.asStateFlow()

    data class Settings(
        val dataSaver: Boolean = true,
        val autoplay: Boolean = true,
        val glass: Boolean = true,
        /** Even out loud and quiet songs with YouTube's loudness numbers. */
        val normalize: Boolean = true,
        /** Seconds the end of one song fades into the next. 0 = off. */
        val crossfadeSec: Int = 0,
        /** Keep today's Daily Mix and On repeat downloaded in the background. */
        val autoOffline: Boolean = true,
        val offlineWifiOnly: Boolean = true,
        val offlineCapMb: Int = 500,
        /** Library: sort playlists, artists and downloads A-Z instead of most recent first. */
        val libSortAz: Boolean = false,
        /** Library: covers in a grid instead of a list. */
        val libGrid: Boolean = false,
    )

    fun init(context: Context) {
        prefs = context.getSharedPreferences("ember", Context.MODE_PRIVATE)
        dir = context.filesDir.resolve("ember").apply { mkdirs() }
        _settings.value = Settings(
            dataSaver = prefs.getBoolean("data_saver", true),
            autoplay = prefs.getBoolean("autoplay", true),
            glass = prefs.getBoolean("glass", true),
            normalize = prefs.getBoolean("normalize", true),
            crossfadeSec = prefs.getInt("crossfade", 0).coerceIn(0, 8),
            autoOffline = prefs.getBoolean("auto_offline", true),
            offlineWifiOnly = prefs.getBoolean("offline_wifi_only", true),
            offlineCapMb = prefs.getInt("offline_cap_mb", 500).coerceIn(100, 10_000),
            libSortAz = prefs.getBoolean("lib_sort_az", false),
            libGrid = prefs.getBoolean("lib_grid", false),
        )
        _playlists.value = loadPlaylists()
        _offlinePlaylists.value = prefs.getStringSet("offline_playlists", emptySet())!!
            .filter { it in _playlists.value }.toSet()
    }

    fun markOffline(name: String, on: Boolean) {
        val s = if (on) _offlinePlaylists.value + name else _offlinePlaylists.value - name
        _offlinePlaylists.value = s
        // A copy: SharedPreferences must not be handed a set it already holds.
        prefs.edit().putStringSet("offline_playlists", HashSet(s)).apply()
    }

    val dataSaver get() = _settings.value.dataSaver
    val autoplay get() = _settings.value.autoplay
    val current: Settings get() = _settings.value

    fun update(block: (Settings) -> Settings) {
        val s = block(_settings.value)
        _settings.value = s
        prefs.edit()
            .putBoolean("data_saver", s.dataSaver)
            .putBoolean("autoplay", s.autoplay)
            .putBoolean("glass", s.glass)
            .putBoolean("normalize", s.normalize)
            .putInt("crossfade", s.crossfadeSec)
            .putBoolean("auto_offline", s.autoOffline)
            .putBoolean("offline_wifi_only", s.offlineWifiOnly)
            .putInt("offline_cap_mb", s.offlineCapMb)
            .putBoolean("lib_sort_az", s.libSortAz)
            .putBoolean("lib_grid", s.libGrid)
            .apply()
    }

    // ---------- queue (restored when the app starts again) ----------
    data class SavedQueue(val tracks: List<Track>, val index: Int, val positionMs: Long)

    fun saveQueue(tracks: List<Track>, index: Int, positionMs: Long) {
        val o = JSONObject()
            .put("tracks", JSONArray(Track.listTo(tracks)))
            .put("index", index)
            .put("position", positionMs)
        write("queue.json", o.toString())
    }

    fun loadQueue(): SavedQueue? = runCatching {
        val o = JSONObject(read("queue.json") ?: return null)
        val tracks = Track.listFrom(o.optJSONArray("tracks")?.toString())
        if (tracks.isEmpty()) null
        else SavedQueue(tracks, o.optInt("index").coerceIn(0, tracks.lastIndex), o.optLong("position"))
    }.getOrNull()

    // ---------- playlists ----------
    private fun loadPlaylists(): Map<String, List<Track>> = runCatching {
        val o = JSONObject(read("playlists.json") ?: return emptyMap())
        o.keys().asSequence().associateWith { Track.listFrom(o.getJSONArray(it).toString()) }
    }.getOrDefault(emptyMap())

    private fun persistPlaylists(p: Map<String, List<Track>>) {
        _playlists.value = p
        val o = JSONObject()
        p.forEach { (name, tracks) -> o.put(name, JSONArray(Track.listTo(tracks))) }
        write("playlists.json", o.toString())
    }

    /** Saving (or changing) a playlist moves it to the end, so "Recent" in Library
     *  (newest last in the file, shown first) puts it at the top. */
    fun savePlaylist(name: String, tracks: List<Track>) {
        val n = name.trim()
        persistPlaylists(LinkedHashMap(_playlists.value - n).apply { put(n, tracks) })
    }

    /** Adds playlists from a file. Returns how many were new. */
    fun importPlaylists(new: List<Pair<String, List<Track>>>): Int {
        val (all, added) = PlaylistFile.merge(_playlists.value, new)
        if (added > 0) persistPlaylists(all)
        return added
    }

    fun removeFromPlaylist(name: String, id: String) {
        if (name !in _playlists.value) return
        // Keep its place in the order: removing a song isn't "recent" activity.
        persistPlaylists(_playlists.value.mapValues { (k, v) -> if (k == name) v.filter { it.id != id } else v })
    }

    fun deletePlaylist(name: String) {
        persistPlaylists(_playlists.value - name)
        if (name in _offlinePlaylists.value) markOffline(name, false)
    }

    // ---------- files ----------
    @Synchronized
    private fun write(name: String, text: String) {
        val f = File(dir, name)
        val tmp = File(dir, "$name.tmp")
        tmp.writeText(text)
        if (!tmp.renameTo(f)) { f.delete(); tmp.renameTo(f) }
    }

    private fun read(name: String): String? = File(dir, name).takeIf { it.exists() }?.readText()
}
