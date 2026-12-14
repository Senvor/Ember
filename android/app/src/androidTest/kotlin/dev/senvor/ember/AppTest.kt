package dev.senvor.ember

import android.graphics.Bitmap
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.hasText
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

    @Test
    fun playlistSearch() {
        val api = runBlocking { runCatching { Py.searchPlaylists("arijit singh") } }
        log("python playlist search: ${api.map { "${it.size} playlists, first=${it.firstOrNull()?.title}" }.getOrElse { "FAILED $it" }}")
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
