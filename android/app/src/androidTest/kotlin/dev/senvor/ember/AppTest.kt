package dev.senvor.ember

import android.graphics.Bitmap
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performScrollToIndex
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performTextInput
import androidx.media3.common.util.UnstableApi
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.rule.GrantPermissionRule
import androidx.test.platform.app.InstrumentationRegistry
import dev.senvor.ember.data.Py
import dev.senvor.ember.data.Streams
import dev.senvor.ember.ui.MainActivity
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Drives the app like a person would and saves a screenshot of every screen,
 * so the CI run shows what the app looks like and whether each part works.
 */
@OptIn(ExperimentalTestApi::class)
@UnstableApi
@RunWith(AndroidJUnit4::class)
class AppTest {
    @get:Rule(order = 0)
    val notifications: GrantPermissionRule =
        if (android.os.Build.VERSION.SDK_INT >= 33)
            GrantPermissionRule.grant(android.Manifest.permission.POST_NOTIFICATIONS)
        else GrantPermissionRule.grant()

    @get:Rule(order = 1)
    val rule = createAndroidComposeRule<MainActivity>()

    private val inst = InstrumentationRegistry.getInstrumentation()
    private val out = File(inst.targetContext.getExternalFilesDir(null), "shots").apply { mkdirs() }
    private val report = File(out, "report.txt")

    private fun log(line: String) {
        report.appendText(line + "\n")
        println("EMBER-TEST: $line")
        android.util.Log.i("EMBER-TEST", line)
    }

    private fun shot(name: String) {
        rule.waitForIdle()
        Thread.sleep(1200)
        val bmp: Bitmap = inst.uiAutomation.takeScreenshot() ?: return
        File(out, "$name.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private fun waitFor(ms: Long, cond: () -> Boolean): Boolean = runCatching {
        rule.waitUntil(ms) { runCatching { cond() }.getOrDefault(false) }; true
    }.getOrDefault(false)

    @Test
    fun walkThrough() {
        report.writeText("")
        // 1. The desktop Python code runs on the phone
        val results = runBlocking { runCatching { Py.search("lil peep") } }
        log("python search: ${results.map { "${it.size} results, first=${it.firstOrNull()?.title}" }.getOrElse { "FAILED ${it}" }}")
        val first = results.getOrNull()?.firstOrNull()

        // 2. Audio link lookup (YouTube often blocks data-centre IPs, so this is informational)
        if (first != null) {
            val s = runCatching { Streams.resolve(first.id) }
            log("stream: ${s.map { "ok ${it.mime} ${it.bitrate}bps size=${it.size}" }.getOrElse { "FAILED ${it.javaClass.simpleName}: ${it.message?.take(160)}" }}")
        }

        // 3. Home
        val home = waitFor(45_000) {
            rule.onAllNodesWithTag("navHome").fetchSemanticsNodes().isNotEmpty()
        }
        log("app opened: $home")
        waitFor(40_000) {
            rule.onAllNodes(hasText("Mixing your songs…")).fetchSemanticsNodes().isEmpty()
        }
        Thread.sleep(4000) // let covers load
        shot("01-home")
        log("home: daily mix ${if (rule.onAllNodes(hasText("Try again")).fetchSemanticsNodes().isEmpty()) "loaded" else "failed"}")

        // 4. Search
        rule.onNodeWithTag("navSearch").performClick()
        shot("02-search-empty")
        rule.onNodeWithTag("search").performTextInput("lil peep")
        rule.onNodeWithTag("search").performImeAction()
        val found = waitFor(30_000) { rule.onAllNodesWithTag("result").fetchSemanticsNodes().isNotEmpty() }
        log("ui search: ${if (found) rule.onAllNodesWithTag("result").fetchSemanticsNodes().size else 0} rows")
        Thread.sleep(2500)
        shot("03-search-results")
        assertTrue("search shows results", found)

        // 5. Play
        rule.onAllNodesWithTag("result").onFirst().performClick()
        val mini = waitFor(20_000) { rule.onAllNodesWithTag("miniPlayer").fetchSemanticsNodes().isNotEmpty() }
        log("mini player shown: $mini")
        val playing = waitFor(30_000) {
            rule.onAllNodes(androidx.compose.ui.test.hasContentDescription("Pause")).fetchSemanticsNodes().isNotEmpty()
        }
        log("playback started: $playing")
        Thread.sleep(3000)
        shot("04-playing")

        // 6. Now Playing
        rule.onNodeWithTag("miniPlayer").performClick()
        Thread.sleep(2500)
        shot("05-now-playing")
        rule.onNodeWithContentDescriptionSafe("Close")

        // 7. Library
        rule.onNodeWithTag("navLibrary").performClick()
        shot("06-library-queue")
        runCatching { rule.onNodeWithText("Saved").performClick(); shot("07-library-saved") }

        // 8. Settings
        rule.onNodeWithTag("navHome").performClick()
        runCatching {
            rule.onNode(androidx.compose.ui.test.hasContentDescription("Settings")).performClick()
            shot("08-settings")
            rule.onNodeWithText("Check").performClick()
            waitFor(20_000) { rule.onAllNodes(hasText("Checking…")).fetchSemanticsNodes().isEmpty() }
            shot("09-update-check")
            log("update check: ${if (rule.onAllNodes(hasText("latest version", substring = true)).fetchSemanticsNodes().isNotEmpty()) "up to date" else "update offered or failed"}")
        }
        log("done")
    }

    private fun androidx.compose.ui.test.junit4.AndroidComposeTestRule<*, *>.onNodeWithContentDescriptionSafe(d: String) {
        runCatching { onNode(androidx.compose.ui.test.hasContentDescription(d)).performClick() }
        Thread.sleep(800)
    }

    /** Scrolls Home until a section titled [text] shows up, or gives up after [ms]. */
    private fun findOnHome(text: String, ms: Long): Boolean {
        val end = System.currentTimeMillis() + ms
        while (System.currentTimeMillis() < end) {
            val ok = runCatching {
                rule.onNodeWithTag("homeList").performScrollToNode(hasText(text, substring = true)); true
            }.getOrDefault(false)
            if (ok) return true
            Thread.sleep(1500)
        }
        return false
    }

    @Test
    fun homeSections() {
        // Give the app some history so the personal sections have something to show.
        val seed = runBlocking { runCatching { Py.search("arijit singh").take(3) } }.getOrDefault(emptyList())
        runBlocking { seed.reversed().forEach { Py.played(it) } }
        log("home: seeded history with ${seed.size} songs")
        runBlocking {
            val last = runCatching { Py.lastPlayed() }
            log("python last played: ${last.map { it?.title ?: "none" }.getOrElse { "FAILED $it" }}")
            last.getOrNull()?.let { t ->
                log("python because you played: ${runCatching { Py.radio(t.id).count { it.id != t.id } }.map { "$it songs" }.getOrElse { "FAILED $it" }}")
            }
            log("python top artists: ${runCatching { Py.topArtists(8) }.map { a -> "${a.size} " + a.joinToString { it.name } }.getOrElse { "FAILED $it" }}")
            log("python recently played: ${runCatching { Py.recent(10) }.map { "${it.size} songs" }.getOrElse { "FAILED $it" }}")
            log("python trending in india: ${runCatching { Py.trendingIndia() }.map { "${it.size} songs, first=${it.firstOrNull()?.title}" }.getOrElse { "FAILED $it" }}")
        }

        waitFor(45_000) { rule.onAllNodesWithTag("navHome").fetchSemanticsNodes().isNotEmpty() }
        waitFor(60_000) { rule.onAllNodes(hasText("Mixing your songs…")).fetchSemanticsNodes().isEmpty() }
        rule.onNode(androidx.compose.ui.test.hasContentDescription("Refresh")).performClick()
        Thread.sleep(1500)

        val moods = rule.onAllNodesWithTag("mood_Chill").fetchSemanticsNodes().isNotEmpty()
        log("home section 'Mood chips': ${if (moods) "loaded" else "missing"}")
        shot("12-home-moods")
        listOf(
            "Because you played" to 90_000L, "Your top artists" to 30_000L,
            "Recently played" to 30_000L, "Trending in India" to 60_000L,
        ).forEachIndexed { i, (title, ms) ->
            val ok = findOnHome(title, ms)
            log("home section '$title': ${if (ok) "loaded" else "hidden (not loaded)"}")
            if (ok) { Thread.sleep(2000); shot("13-home-${i + 1}-" + title.substringBefore(" ").lowercase()) }
        }

        // A mood chip opens a playlist in the playlist view
        runCatching {
            rule.onNodeWithTag("homeList").performScrollToIndex(0)
            rule.onNodeWithTag("mood_Chill").performClick()
            val opened = waitFor(45_000) { rule.onAllNodesWithTag("pl_track").fetchSemanticsNodes().isNotEmpty() }
            log("mood chip Chill opened a playlist: $opened" +
                if (opened) " (${rule.onAllNodesWithTag("pl_track").fetchSemanticsNodes().size} songs)" else "")
            shot("14-mood-playlist")
        }.onFailure { log("mood chip: FAILED $it") }

        // A top artist opens the artist sheet
        runCatching {
            rule.onNodeWithTag("navHome").performClick()
            Thread.sleep(1000)
            rule.onNodeWithTag("homeList").performScrollToNode(hasTestTag("artist"))
            rule.onAllNodesWithTag("artist").onFirst().performClick()
            val songs = waitFor(30_000) { rule.onAllNodesWithTag("artist_track").fetchSemanticsNodes().isNotEmpty() }
            log("artist sheet: ${if (songs) rule.onAllNodesWithTag("artist_track").fetchSemanticsNodes().size else 0} songs")
            shot("15-artist-sheet")
        }.onFailure { log("artist sheet: FAILED $it") }
    }

    @Test
    fun playlistSearch() {
        val status = runBlocking { runCatching { Py.ytDlpStatus("arijit singh") } }
        status.onSuccess { s ->
            val o = org.json.JSONObject(s)
            log("yt-dlp: ${if (o.optBoolean("real")) "real ${o.optString("version")}" else "STUB"}${o.optString("error").let { if (it.isBlank()) "" else " error=$it" }}")
            val pop = o.optJSONArray("popular") ?: org.json.JSONArray()
            log("yt-dlp popular playlists for arijit singh: ${pop.length()}")
            for (i in 0 until pop.length()) {
                val p = pop.getJSONObject(i)
                log("yt-dlp popular #${i + 1}: ${p.optString("title")} | by ${p.optString("author")} | ${p.optString("id")}")
            }
        }.onFailure { log("yt-dlp status: FAILED $it") }
        val api = runBlocking { runCatching { Py.searchPlaylists("arijit singh") } }
        log("python playlist search: ${api.map { "${it.size} playlists, first=${it.firstOrNull()?.title}" }.getOrElse { "FAILED $it" }}")
        api.getOrNull()?.take(3)?.forEachIndexed { i, p ->
            log("arijit singh playlist #${i + 1}: ${p.title} | by ${p.author} | ${p.count.ifBlank { "?" }} songs | ${p.id}")
        }
        val top3 = api.getOrNull()?.take(3).orEmpty()
        log("popular (PL/OLAK) first: ${top3.isNotEmpty() && top3.all { it.id.startsWith("PL") || it.id.startsWith("OLAK") }}")
        waitFor(45_000) { rule.onAllNodesWithTag("navSearch").fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithTag("navSearch").performClick()
        rule.onNodeWithTag("mode_Playlists").performClick()
        rule.onNodeWithTag("search").performTextInput("arijit singh")
        rule.onNodeWithTag("search").performImeAction()
        val found = waitFor(30_000) { rule.onAllNodesWithTag("playlist_result").fetchSemanticsNodes().isNotEmpty() }
        log("ui playlist search: ${if (found) rule.onAllNodesWithTag("playlist_result").fetchSemanticsNodes().size else 0} rows")
        Thread.sleep(2500)
        shot("10-playlist-results")
        assertTrue("playlist search shows results", found)
        rule.onAllNodesWithTag("playlist_result").onFirst().performClick()
        val songs = waitFor(30_000) { rule.onAllNodesWithTag("pl_track").fetchSemanticsNodes().isNotEmpty() }
        log("playlist opened: ${if (songs) rule.onAllNodesWithTag("pl_track").fetchSemanticsNodes().size else 0} songs")
        Thread.sleep(2500)
        shot("11-playlist-open")
        assertTrue("playlist shows songs", songs)
        rule.onNodeWithTag("pl_save").performClick()
        val kept = runCatching { dev.senvor.ember.data.Store.playlists.value.isNotEmpty() }.getOrDefault(false)
        log("playlist saved to library: $kept")
        rule.onNodeWithTag("pl_back").performClick()
        Thread.sleep(800)
        log("back to list: ${rule.onAllNodesWithTag("playlist_result").fetchSemanticsNodes().isNotEmpty()}")
    }
}
