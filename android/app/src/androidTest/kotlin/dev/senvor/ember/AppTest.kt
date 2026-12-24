package dev.senvor.ember

import android.graphics.Bitmap
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.performScrollToIndex
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import androidx.compose.ui.test.swipeDown
import androidx.compose.ui.test.assertIsDisplayed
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

    /** Something that depends on YouTube/the network from a CI machine: worth seeing, not a failure. */
    private fun warn(line: String) {
        report.appendText("WARN " + line + "\n")
        println("EMBER-TEST: WARN $line")
        android.util.Log.w("EMBER-TEST", line)
    }

    /** A real problem in the app: logged as an ERROR, which fails the test in [noErrors]. */
    private fun err(line: String) {
        report.appendText("ERROR " + line + "\n")
        println("EMBER-TEST: ERROR $line")
        android.util.Log.e("EMBER-TEST", line)
    }

    private fun shell(cmd: String): String =
        android.os.ParcelFileDescriptor.AutoCloseInputStream(inst.uiAutomation.executeShellCommand(cmd))
            .bufferedReader().use { it.readText() }

    @org.junit.Before
    fun clearLog() { runCatching { shell("logcat -c") } }

    /** Every test ends here: any ERROR under EMBER-TEST, or any crash in the app, fails it. */
    @org.junit.After
    fun noErrors() {
        Thread.sleep(300)
        val errors = runCatching { shell("logcat -d -v brief -s EMBER-TEST:E") }.getOrDefault("")
            .lines().filter { it.contains("EMBER-TEST") }
        val crashes = runCatching { shell("logcat -d -v brief -s AndroidRuntime:E") }.getOrDefault("")
            // Only Ember's own crashes: system apps on the emulator sometimes crash too.
            .lines().filter { it.contains("dev.senvor.ember") }
        errors.forEach { println("EMBER-TEST found error: $it") }
        crashes.forEach { println("EMBER-TEST found crash: $it") }
        assertTrue("errors logged under EMBER-TEST:\n" + errors.joinToString("\n"), errors.isEmpty())
        assertTrue("app crashed:\n" + crashes.joinToString("\n"), crashes.isEmpty())
    }

    // ---------- the player sheet (miniplayer <-> full screen) ----------
    private fun expanded() = rule.onAllNodesWithTag("nowPlaying").fetchSemanticsNodes().isNotEmpty()
    private fun shown(tag: String) = runCatching { rule.onNodeWithTag(tag).assertIsDisplayed(); true }.getOrDefault(false)
    private fun collapsedWithHome() = !expanded() && shown("navHome") && shown("miniPlayer")
    private fun back() {
        rule.runOnUiThread { rule.activity.onBackPressedDispatcher.onBackPressed() }
        rule.waitForIdle()
    }
    private fun sheetState(): String = runCatching {
        rule.onNodeWithTag("playerSheet").fetchSemanticsNode().config
            .getOrElse(androidx.compose.ui.semantics.SemanticsProperties.StateDescription) { "?" }
    }.getOrDefault("none")
    private fun queueOpen() = rule.onAllNodesWithTag("queueClose").fetchSemanticsNodes().isNotEmpty()
    private fun queueLevel(): String = runCatching {
        rule.onNodeWithTag("queueSheet").fetchSemanticsNode().config
            .getOrElse(androidx.compose.ui.semantics.SemanticsProperties.StateDescription) { "?" }
    }.getOrDefault("closed")

    /** Tap, drag, back and the chevron on the player; the queue swipe inside it. Every step is an [err] on failure. */
    private fun checkPlayerSheet(prefix: String) {
        // Tap the miniplayer: it expands
        rule.onNodeWithTag("miniPlayer").performClick()
        val opened = waitFor(8_000) { expanded() }
        if (opened) log("$prefix: tap miniplayer -> expanded") else err("$prefix: tapping the miniplayer did not expand the player")
        Thread.sleep(600)
        log("$prefix: bottom bar hidden while expanded: ${!shown("navHome")}")
        if (shown("navHome")) err("$prefix: bottom bar still on screen with the player expanded")
        shot("$prefix-a-expanded")

        // Back collapses it and Home is visible again
        back()
        if (waitFor(8_000) { collapsedWithHome() }) log("$prefix: back -> collapsed, home visible")
        else err("$prefix: back did not collapse the player back to the miniplayer with Home visible")
        shot("$prefix-b-collapsed")

        // Drag the miniplayer up: it follows and expands
        rule.onNodeWithTag("miniPlayer").performTouchInput {
            swipeUp(startY = centerY, endY = centerY - 1400f, durationMillis = 350)
        }
        if (waitFor(8_000) { expanded() }) log("$prefix: drag miniplayer up -> expanded")
        else err("$prefix: dragging the miniplayer up did not expand the player")
        Thread.sleep(600)

        // Swipe up on the full player opens the Up next queue
        rule.onNodeWithTag("nowPlaying").performTouchInput {
            swipeUp(startY = height * 0.55f, endY = height * 0.15f, durationMillis = 300)
        }
        if (waitFor(8_000) { queueOpen() }) log("$prefix: swipe up in player -> queue open")
        else err("$prefix: swiping up in the expanded player did not open the queue")
        Thread.sleep(800)
        shot("$prefix-c-queue")

        // Swipe down closes the queue first; the player stays expanded
        rule.onNodeWithTag("queueSheet").performTouchInput {
            swipeDown(startY = 20f, endY = 20f + height * 0.8f, durationMillis = 300)
        }
        val qClosed = waitFor(8_000) { !queueOpen() }
        Thread.sleep(600)
        if (qClosed && expanded()) log("$prefix: swipe down -> queue closed, player still expanded")
        else {
            err("$prefix: swiping the queue down did not close it (closed=$qClosed) or also collapsed the player (expanded=${expanded()})")
            runCatching { rule.onNodeWithTag("queueClose").performClick() }
            waitFor(5_000) { !queueOpen() }
        }

        // v1.3.10: the queue is one draggable surface. A slow drag (no flick) from the
        // Up next handle opens it by distance; a short slow pull springs back; a slow drag
        // down on its handle closes it by distance; the player stays expanded throughout.
        rule.onNodeWithTag("upNextHandle").performTouchInput {
            swipeUp(startY = centerY, endY = centerY - 60f, durationMillis = 900)
        }
        Thread.sleep(900)
        if (!queueOpen() && expanded()) log("$prefix: short slow pull on Up next -> springs back closed")
        else { err("$prefix: a short slow pull on Up next left the queue open (queue=${queueOpen()})"); back(); waitFor(5_000) { !queueOpen() } }
        val h = rule.onNodeWithTag("nowPlaying").fetchSemanticsNode().size.height.toFloat()
        rule.onNodeWithTag("upNextHandle").performTouchInput {
            swipeUp(startY = centerY, endY = centerY - h * 0.6f, durationMillis = 1200)
        }
        Thread.sleep(900)
        if (waitFor(5_000) { queueOpen() }) log("$prefix: slow drag up from Up next -> queue follows and settles open")
        else err("$prefix: slow drag up from Up next did not open the queue")
        shot("$prefix-c2-queue-dragged")
        if (queueOpen()) {
            rule.onNodeWithTag("queueHandle").performTouchInput {
                swipeDown(startY = centerY, endY = centerY + h * 0.6f, durationMillis = 1200)
            }
            val closed = waitFor(5_000) { !queueOpen() }
            Thread.sleep(500)
            if (closed && expanded()) log("$prefix: slow drag down on queue handle -> queue settles closed, player stays")
            else {
                err("$prefix: slow drag down on the queue handle did not close it (closed=$closed, expanded=${expanded()})")
                runCatching { rule.onNodeWithTag("queueClose").performClick() }
                waitFor(5_000) { !queueOpen() }
            }
        }

        // v1.3.12: three levels, YouTube Music style. Up next -> half (compact header over a
        // half-height queue); swipe up -> full (only the queue); back steps down one level each.
        runCatching { rule.onNodeWithTag("upNextHandle").performClick() }
        if (waitFor(6_000) { queueLevel() == "half" && shown("compactHeader") }) log("$prefix: Up next -> half queue with compact header")
        else err("$prefix: Up next did not open the half queue with the compact header (level=${queueLevel()})")
        Thread.sleep(800)
        shot("$prefix-d-queue-half")
        alignedRow("compact-controls", listOf("compactPrev", "compactPlay", "compactNext"), "compactControls")
        val screenH = rule.onNodeWithTag("playerSheet").fetchSemanticsNode().size.height.toFloat()
        rule.onNodeWithTag("queueHandle").performTouchInput {
            swipeUp(startY = centerY, endY = centerY - screenH * 0.45f, durationMillis = 250)
        }
        if (waitFor(6_000) { queueLevel() == "full" && shown("queueStrip") }) log("$prefix: swipe up -> full-screen queue with now-playing strip")
        else err("$prefix: swiping up on the half queue did not go full screen (level=${queueLevel()})")
        Thread.sleep(800)
        shot("$prefix-e-queue-full")
        back()
        if (waitFor(5_000) { queueLevel() == "half" }) log("$prefix: back from full -> half")
        else err("$prefix: back from the full queue did not step down to half (level=${queueLevel()})")
        Thread.sleep(500)
        rule.onNodeWithTag("queueHandle").performTouchInput {
            swipeDown(startY = centerY, endY = centerY + screenH * 0.5f, durationMillis = 250)
        }
        if (waitFor(5_000) { !queueOpen() && expanded() }) log("$prefix: swipe down from half -> full cover")
        else { err("$prefix: swiping down on the half queue did not close it (level=${queueLevel()})"); back(); waitFor(5_000) { !queueOpen() } }
        Thread.sleep(500)

        // Swipe down on the player (top area) collapses it
        rule.onNodeWithTag("nowPlaying").performTouchInput {
            swipeDown(startY = height * 0.12f, endY = height * 0.85f, durationMillis = 300)
        }
        if (waitFor(8_000) { collapsedWithHome() }) log("$prefix: drag player down -> collapsed, home visible")
        else {
            err("$prefix: dragging the player down did not collapse it to the miniplayer (sheet=${sheetState()})")
            back(); waitFor(8_000) { collapsedWithHome() }
        }

        // The collapse chevron
        rule.onNodeWithTag("miniPlayer").performClick()
        waitFor(8_000) { expanded() }
        Thread.sleep(400)
        runCatching { rule.onNodeWithTag("collapse").performClick() }
            .onFailure { err("$prefix: collapse chevron not clickable: $it") }
        if (waitFor(8_000) { collapsedWithHome() }) log("$prefix: chevron -> collapsed")
        else {
            err("$prefix: the collapse chevron did not collapse the player (sheet=${sheetState()})")
            back(); waitFor(8_000) { collapsedWithHome() }
        }

        // Back with the queue open closes the queue, not the player
        rule.onNodeWithTag("miniPlayer").performClick()
        waitFor(8_000) { expanded() }
        Thread.sleep(400)
        runCatching { rule.onNodeWithTag("upNextHandle").performClick() }
        waitFor(8_000) { queueOpen() }
        Thread.sleep(600)
        back()
        Thread.sleep(800)
        if (!queueOpen() && expanded()) log("$prefix: back with queue open -> queue closed first")
        else err("$prefix: back with the queue open did not close just the queue (queue=${queueOpen()}, expanded=${expanded()})")
        back()
        if (!waitFor(8_000) { collapsedWithHome() }) err("$prefix: second back did not collapse the player")
    }

    private fun shot(name: String) {
        rule.waitForIdle()
        Thread.sleep(1200)
        val bmp: Bitmap = inst.uiAutomation.takeScreenshot() ?: return
        File(out, "$name.png").outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    /**
     * Layout check for a row of icon actions (v1.3.12): every button found must share
     * one vertical centre (within 1dp) and be at least a 48dp touch target. Saves a
     * crop of the row as align-<name>.png.
     */
    private fun alignedRow(name: String, tags: List<String>, rowTag: String? = null) {
        rule.waitForIdle()
        val d = inst.targetContext.resources.displayMetrics.density
        val found = tags.mapNotNull { t ->
            rule.onAllNodesWithTag(t).fetchSemanticsNodes().firstOrNull()?.let { t to it.boundsInRoot }
        }
        if (found.size < 2) { err("align $name: only ${found.size} of ${tags.size} buttons on screen"); return }
        val cy = found.map { it.second.center.y }
        val spread = (cy.maxOrNull()!! - cy.minOrNull()!!) / d
        log("align $name: ${found.joinToString { (t, b) -> "$t ${"%.0f".format(b.width / d)}x${"%.0f".format(b.height / d)}dp @cy ${"%.1f".format(b.center.y / d)}" }}; centre spread ${"%.2f".format(spread)}dp")
        if (spread > 1f) err("align $name: buttons are not on one line (centres differ by ${"%.1f".format(spread)}dp)")
        found.forEach { (t, b) ->
            if (b.height / d < 47.5f || b.width / d < 47.5f)
                err("align $name: $t is ${"%.0f".format(b.width / d)}x${"%.0f".format(b.height / d)}dp, needs 48dp")
        }
        if (rowTag != null) runCatching {
            val img = rule.onNodeWithTag(rowTag).captureToImage().asAndroidBitmap()
            File(out, "align-$name.png").outputStream().use { img.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
    }

    private fun waitFor(ms: Long, cond: () -> Boolean): Boolean = runCatching {
        rule.waitUntil(ms) { runCatching { cond() }.getOrDefault(false) }; true
    }.getOrDefault(false)

    // ---------- contrast (v1.3.10) ----------
    /** Share of a node's pixels that stand out from the app background by at least [min]:1. */
    private fun visibleShare(node: androidx.compose.ui.test.SemanticsNodeInteraction, min: Double): Double {
        val img = node.captureToImage().asAndroidBitmap()
        val bg = dev.senvor.ember.ui.theme.Bg
        var hit = 0; var n = 0
        for (y in 0 until img.height step 2) for (x in 0 until img.width step 2) {
            val c = androidx.compose.ui.graphics.Color(img.getPixel(x, y))
            n++
            if (dev.senvor.ember.ui.theme.contrast(c.copy(alpha = 1f), bg) >= min) hit++
        }
        return if (n == 0) 0.0 else hit.toDouble() / n
    }

    @Test
    fun contrast() {
        report.writeText("")
        themeChecks()
        // Render Home and check real pixels: the greeting and the bottom bar labels must be drawn
        // in a color you can see on the background, not black-on-black.
        val greet = listOf("Good morning", "Good afternoon", "Good evening", "Late night")
        val found = waitFor(15_000) { greet.any { g -> rule.onAllNodesWithText(g).fetchSemanticsNodes().isNotEmpty() } }
        if (!found) { err("contrast: Home greeting never showed"); return }
        val g = greet.first { rule.onAllNodesWithText(it).fetchSemanticsNodes().isNotEmpty() }
        val share = visibleShare(rule.onNodeWithText(g), 4.5)
        log("contrast: greeting '$g' pixels at 4.5:1 or better = ${"%.3f".format(share)}")
        if (share < 0.02) err("contrast: Home greeting is the same color as the background")
        val nav = visibleShare(rule.onNodeWithTag("navSearch"), 3.0)
        log("contrast: bottom bar Search item pixels at 3:1 or better = ${"%.3f".format(nav)}")
        if (nav < 0.01) err("contrast: bottom bar items blend into the background")
        rule.onNodeWithTag("navLibrary").performClick()
        if (waitFor(5_000) { rule.onAllNodesWithText("Library").fetchSemanticsNodes().isNotEmpty() }) {
            val lib = visibleShare(rule.onAllNodesWithText("Library").onFirst(), 4.5)
            log("contrast: Library title pixels at 4.5:1 or better = ${"%.3f".format(lib)}")
            if (lib < 0.02) err("contrast: Library title is the same color as the background")
        }
        shot("contrast-library")
    }

    /** The palette itself: body text 4.5:1, secondary text and icons 3:1, surfaces that separate. */
    private fun themeChecks() {
        val t = dev.senvor.ember.ui.theme.EmberColors
        fun need(name: String, a: androidx.compose.ui.graphics.Color, b: androidx.compose.ui.graphics.Color, min: Double) {
            val r = dev.senvor.ember.ui.theme.contrast(a, b)
            log("contrast: $name = ${"%.2f".format(r)}:1 (need $min)")
            if (r < min) err("contrast: $name is only ${"%.2f".format(r)}:1, needs $min:1")
        }
        need("onBackground/background", t.onBackground, t.background, 4.5)
        need("onSurface/surface", t.onSurface, t.surface, 4.5)
        need("onSurface/surfaceContainerHighest", t.onSurface, t.surfaceContainerHighest, 4.5)
        need("onSurfaceVariant/background", t.onSurfaceVariant, t.background, 4.5)
        need("onSurfaceVariant/surfaceVariant", t.onSurfaceVariant, t.surfaceVariant, 4.5)
        need("onSurfaceVariant/surfaceContainer", t.onSurfaceVariant, t.surfaceContainer, 4.5)
        need("onSecondaryContainer/secondaryContainer", t.onSecondaryContainer, t.secondaryContainer, 4.5)
        need("onPrimary/primary", t.onPrimary, t.primary, 4.5)
        need("outline/background", t.outline, t.background, 3.0)
        need("outline/surfaceContainer", t.outline, t.surfaceContainer, 3.0)
        need("card/background (surface separation)", t.surfaceVariant, t.background, 1.25)
    }

    // ---------- offline (v1.3.10) ----------
    /** Playlists out to a real file and back in, the way the Library menu does it. */
    @Test
    fun playlistFile() {
        report.writeText("")
        val ctx = inst.targetContext
        fun song(id: String, title: String) =
            dev.senvor.ember.data.Track(id = id, title = title, artist = "Tester", duration = "3:00")
        val store = dev.senvor.ember.data.Store
        val name = "File test \u0924\u0941\u092e"
        val songs = listOf(song("fileTest001", "One"), song("fileTest002", "Two \u00e9"))
        val file = File(ctx.cacheDir, "playlists-test.json").apply { delete() }
        val uri = android.net.Uri.fromFile(file)
        val vm = androidx.lifecycle.ViewModelProvider(rule.activity)[dev.senvor.ember.ui.EmberViewModel::class.java]
        try {
            inst.runOnMainSync { store.savePlaylist(name, songs) }
            rule.onNodeWithTag("navLibrary").performClick()
            rule.waitForIdle()
            rule.onNodeWithTag("libAdd").performClick()
            if (waitFor(5_000) { shownText("Import playlists from a file") && shownText("Export all playlists") })
                log("playlist file: both menu items are there")
            else err("playlist file: import / export is missing from Library's + menu")
            shot("lib-file-menu")
            back()
            inst.runOnMainSync { vm.exportPlaylists(uri) }
            if (!waitFor(10_000) { file.length() > 0 }) { err("playlist file: nothing was exported"); return }
            Thread.sleep(500)
            inst.runOnMainSync { store.deletePlaylist(name) }
            inst.runOnMainSync { vm.importPlaylists(uri) }
            if (waitFor(10_000) { store.playlists.value[name]?.map { it.id } == songs.map { it.id } })
                log("playlist file: exported, deleted and imported again")
            else err("playlist file: the playlist didn't come back (${store.playlists.value[name]})")
            if (store.playlists.value[name]?.map { it.title } != songs.map { it.title })
                err("playlist file: titles changed on the way")
            val before = store.playlists.value.size
            inst.runOnMainSync { vm.importPlaylists(uri) }
            Thread.sleep(1_500)
            if (store.playlists.value.size == before) log("playlist file: importing twice adds nothing")
            else err("playlist file: importing twice made copies")
            file.writeText("not a playlists file")
            inst.runOnMainSync { vm.importPlaylists(uri) }
            Thread.sleep(1_500)
            if (store.playlists.value.size == before) log("playlist file: a wrong file changes nothing")
            else err("playlist file: a wrong file changed the playlists")
        } finally {
            inst.runOnMainSync { store.deletePlaylist(name) }
            file.delete()
        }
    }

    private fun shownText(text: String) = rule.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()

    @Test
    fun offline() {
        report.writeText("")
        try {
            waitFor(30_000) { rule.onAllNodesWithTag("navHome").fetchSemanticsNodes().isNotEmpty() }
            rule.onNodeWithTag("navHome").performClick()
            Thread.sleep(800)
            dev.senvor.ember.data.Connectivity.override = false
            val banner = waitFor(8_000) {
                rule.onAllNodesWithText("You're offline", substring = true).fetchSemanticsNodes().isNotEmpty()
            }
            if (banner) log("offline: banner shown") else err("offline: no 'You're offline' banner after the connection dropped")
            val moved = waitFor(8_000) { shown("libSaved") }
            if (moved) log("offline: Home -> Library > Downloaded") else err("offline: did not move from Home to Library when offline")
            val emptyOrList = rule.onAllNodesWithTag("offlineEmpty").fetchSemanticsNodes().isNotEmpty() ||
                rule.onAllNodes(androidx.compose.ui.test.hasContentDescription("Play")).fetchSemanticsNodes().isNotEmpty()
            log("offline: saved tab shows ${if (rule.onAllNodesWithTag("offlineEmpty").fetchSemanticsNodes().isNotEmpty()) "the offline empty state" else "saved songs"}")
            if (!emptyOrList) err("offline: Saved tab shows neither saved songs nor the offline empty state")
            shot("30-offline-saved")

            dev.senvor.ember.data.Connectivity.override = true
            val back = waitFor(6_000) { rule.onAllNodesWithText("Back online").fetchSemanticsNodes().isNotEmpty() }
            if (back) log("offline: 'Back online' shown") else err("offline: no 'Back online' banner on reconnect")
            Thread.sleep(500)
            if (shown("libSaved")) log("offline: stayed in Library after reconnect")
            else err("offline: reconnecting moved the user away from Library")
            shot("31-back-online")
        } finally {
            dev.senvor.ember.data.Connectivity.override = null
        }
    }

    // ---------- library (v1.3.11) ----------
    @Test
    fun library() {
        report.writeText("")
        val store = dev.senvor.ember.data.Store
        val before = store.current
        val t = listOf(
            dev.senvor.ember.data.Track("dQw4w9WgXcQ", "Never Gonna Give You Up", "Rick Astley", "3:33"),
            dev.senvor.ember.data.Track("kJQP7kiw5Fk", "Despacito", "Luis Fonsi, Daddy Yankee", "4:41"),
            dev.senvor.ember.data.Track("9bZkp7q19f0", "Gangnam Style", "PSY", "4:12"),
            dev.senvor.ember.data.Track("JGwWNGJdvx8", "Shape of You", "Ed Sheeran", "4:23"),
        )
        try {
            rule.runOnUiThread {
                store.savePlaylist("CI Mix", t)
                store.savePlaylist("A Short One", t.take(1))
                store.update { it.copy(libSortAz = false, libGrid = false) }
            }
            waitFor(30_000) { rule.onAllNodesWithTag("navLibrary").fetchSemanticsNodes().isNotEmpty() }
            rule.onNodeWithTag("navLibrary").performClick()
            if (!waitFor(8_000) { shown("libHeader") }) err("library: header not shown")
            for (c in listOf("Playlists", "Artists", "Downloaded"))
                if (rule.onAllNodesWithTag("libChip_$c").fetchSemanticsNodes().isEmpty()) err("library: no $c chip")
            if (!shown("libItem_liked")) err("library: Liked Songs not pinned at the top")
            if (!shown("libItem_saved")) err("library: Downloaded not pinned at the top")
            val rows = rule.onAllNodesWithTag("playlistRow").fetchSemanticsNodes().size
            if (rows >= 2) log("library: $rows playlist rows") else err("library: expected 2+ playlist rows, saw $rows")
            shot("40-library-list")

            // Sort + view live behind one button and are remembered.
            rule.onNodeWithTag("libSort").performClick(); Thread.sleep(400)
            rule.onNodeWithTag("libSort_az").performClick(); Thread.sleep(400)
            if (!store.current.libSortAz) err("library: A-Z sort not saved")
            rule.onNodeWithTag("libSort").performClick(); Thread.sleep(400)
            rule.onNodeWithTag("libView_grid").performClick(); Thread.sleep(800)
            if (!store.current.libGrid) err("library: grid view not saved")
            shot("41-library-grid")
            rule.onNodeWithTag("libSort").performClick(); Thread.sleep(400)
            rule.onNodeWithTag("libView_list").performClick(); Thread.sleep(400)

            // Artists chip
            rule.onNodeWithTag("libChip_Artists").performScrollTo().performClick(); Thread.sleep(800)
            val artists = rule.onAllNodesWithTag("artistRow").fetchSemanticsNodes().size
            if (artists >= 4) log("library: $artists artists") else err("library: expected 4+ artists, saw $artists")
            shot("42-library-artists")
            back()   // Back clears the chip first
            if (!waitFor(4_000) { shown("libItem_liked") }) err("library: back did not clear the filter chip")

            // Open a playlist: header, Play, Download, its songs
            // Playlists chip + A-Z (set above): "CI Mix" is high on the list, clear of the miniplayer.
            rule.onNodeWithTag("libChip_Playlists").performScrollTo().performClick(); Thread.sleep(800)
            rule.onNodeWithText("CI Mix").performClick()
            if (!waitFor(6_000) { shown("libDetailTitle") }) err("library: playlist did not open")
            for (tag in listOf("libPlay", "libDownload"))
                if (!shown(tag)) err("library: playlist page has no $tag")
            val songs = rule.onAllNodesWithTag("libTrack").fetchSemanticsNodes().size
            if (songs == 4) log("library: playlist shows 4 songs") else err("library: playlist shows $songs songs, expected 4")
            shot("43-playlist-open")
            alignedRow("library-playlist", listOf("libPlay", "libShuffle", "libDownload"), "libActions")

            // Download it: it moves into Downloaded > Playlists
            rule.onNodeWithTag("libDownload").performClick()
            if (!waitFor(5_000) { "CI Mix" in store.offlinePlaylists.value }) err("library: Download did not mark the playlist")
            Thread.sleep(3000)
            shot("44-playlist-downloading")
            back()
            if (!waitFor(4_000) { shown("libHeader") }) err("library: back did not close the playlist")
            rule.onNodeWithTag("libChip_Playlists").performScrollTo().performClick(); Thread.sleep(400)
            rule.onNodeWithTag("libChip_Downloaded").performScrollTo().performClick(); Thread.sleep(800)
            if (rule.onAllNodesWithTag("offlinePlaylistRow").fetchSemanticsNodes().isNotEmpty())
                log("library: downloaded playlist listed under Downloaded")
            else err("library: downloaded playlist missing from Downloaded")
            shot("45-library-downloaded")
            rule.onNodeWithTag("libChip_clear").performScrollTo().performClick(); Thread.sleep(400)

            // Up next / queue still reachable: + menu has Save queue and Spotify import
            rule.onNodeWithTag("libAdd").performClick(); Thread.sleep(400)
            if (!shown("spotifyImport")) err("library: + menu has no Spotify import")
            back()
        } catch (e: Throwable) {
            err("library: FAILED $e")
        } finally {
            rule.runOnUiThread {
                store.markOffline("CI Mix", false)
                store.deletePlaylist("CI Mix")
                store.deletePlaylist("A Short One")
                store.update { before }
            }
        }
    }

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
        if (home) log("app opened: true") else err("app did not open (no bottom bar after 45 s)")
        waitFor(40_000) {
            rule.onAllNodes(hasText("Mixing your songs…")).fetchSemanticsNodes().isEmpty()
        }
        Thread.sleep(4000) // let covers load
        shot("01-home")
        if (shown("mixPlay")) alignedRow("home-mix", listOf("mixPlay", "mixShuffle"), "mixActions")
        log("home: daily mix ${if (rule.onAllNodes(androidx.compose.ui.test.hasContentDescription("Try again")).fetchSemanticsNodes().isEmpty()) "loaded" else "failed"}")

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
        if (mini) log("mini player shown: true") else err("mini player did not appear after tapping a song")
        val playing = waitFor(30_000) {
            rule.onAllNodes(androidx.compose.ui.test.hasContentDescription("Pause")).fetchSemanticsNodes().isNotEmpty()
        }
        if (playing) log("playback started: true") else warn("playback started: false (YouTube often blocks CI)")
        Thread.sleep(3000)
        shot("04-playing")
        if (mini) alignedRow("miniplayer", listOf("miniPlay", "miniNext"))

        // 6. Now Playing: one surface with the miniplayer
        if (mini) {
            rule.onNodeWithTag("miniPlayer").performClick()
            if (!waitFor(8_000) { expanded() }) err("now playing did not open from the miniplayer")
            Thread.sleep(1500)
            shot("05-now-playing")
            alignedRow("now-playing", listOf("npShuffle", "npPrev", "playPause", "npNext", "npRepeat"))
            val closes = rule.onAllNodes(androidx.compose.ui.test.hasContentDescription("Close")).fetchSemanticsNodes().size
            log("close buttons on screen: $closes, sheet=${sheetState()}")
            runCatching { rule.onNodeWithTag("collapse").performClick() }
                .onFailure { err("collapse chevron: $it") }
            if (!waitFor(8_000) { collapsedWithHome() }) {
                err("now playing did not close back to Home with the chevron (sheet=${sheetState()})")
                back()
                waitFor(8_000) { collapsedWithHome() }
            }
        }

        // 7. Library
        rule.onNodeWithTag("navLibrary").performClick()
        shot("06-library-queue")
        runCatching { rule.onNodeWithTag("libChip_Downloaded").performScrollTo().performClick(); shot("07-library-downloaded") }
            .onFailure { err("library Downloaded chip: $it") }
        runCatching { rule.onNodeWithTag("libChip_Downloaded").performScrollTo().performClick() }

        // 8. Settings
        rule.onNodeWithTag("navHome").performClick()
        runCatching {
            rule.onNode(androidx.compose.ui.test.hasContentDescription("Settings")).performClick()
            shot("08-settings")
            rule.onNodeWithText("Check").performClick()
            waitFor(20_000) { rule.onAllNodes(hasText("Checking…")).fetchSemanticsNodes().isEmpty() }
            shot("09-update-check")
            log("update check: ${if (rule.onAllNodes(hasText("latest version", substring = true)).fetchSemanticsNodes().isNotEmpty()) "up to date" else "update offered or failed"}")
        }.onFailure { err("settings sheet: $it") }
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
        alignedRow("search-playlist", listOf("pl_play", "pl_shuffle", "pl_save", "pl_download"), "pl_actions")
        assertTrue("playlist shows songs", songs)
        rule.onNodeWithTag("pl_save").performClick()
        val kept = runCatching { dev.senvor.ember.data.Store.playlists.value.isNotEmpty() }.getOrDefault(false)
        log("playlist saved to library: $kept")
        rule.onNodeWithTag("pl_back").performClick()
        Thread.sleep(800)
        log("back to list: ${rule.onAllNodesWithTag("playlist_result").fetchSemanticsNodes().isNotEmpty()}")
    }
    @Test
    fun newFeatures() {
        val star = dev.senvor.ember.data.Track(id = "n2w3Q36dFDs", title = "Star Shopping",
            artist = "Lil Peep", duration = "2:22")

        // Lyrics: LRCLIB first, YouTube Music as the fallback
        val ly = runBlocking { runCatching { Py.lyrics(star) } }
        log("lyrics: " + ly.map {
            "${if (it.synced) "synced" else "plain"} ${it.lines.size} lines from ${it.source.ifBlank { "nowhere" }}" +
                ", line 1 at ${it.lines.firstOrNull()?.ms}ms = '${it.lines.firstOrNull()?.text}'"
        }.getOrElse { "FAILED $it" })

        // Loudness normalisation
        log("loudness gain for ${star.id}: " +
            runBlocking { runCatching { Py.loudnessGain(star.id) } }.map { "$it dB" }.getOrElse { "FAILED $it" })

        // Likes boost taste.py and show up in Liked Songs
        runBlocking {
            dev.senvor.ember.data.Likes.load(force = true)
            val before = dev.senvor.ember.data.Likes.isLiked(star.id)
            val on = dev.senvor.ember.data.Likes.toggle(star)
            val inPy = runCatching { Py.liked().any { it.id == star.id } }.getOrDefault(false)
            log("like toggle: was=$before now=$on python liked=$inPy")
            if (on != !before) log("like toggle: MISMATCH")
        }

        // Spotify import: read a public playlist without any key, match songs on YouTube Music
        runBlocking {
            val r = runCatching { Py.spotifyFetch("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M") }
            r.onFailure { log("spotify fetch: FAILED $it") }
            r.getOrNull()?.let { (name, songs) ->
                log("spotify fetch: '$name' ${songs.size} songs, first=${songs.firstOrNull()?.title} by ${songs.firstOrNull()?.artist}")
                val sample = songs.take(6)
                var matched = 0
                sample.forEach { song ->
                    val hit = runCatching { Py.spotifyMatch(song) }.getOrNull()
                    if (hit != null) matched++
                    log("spotify match: ${song.title} -> ${hit?.let { "${it.title} by ${it.artist} (${it.duration})" } ?: "NOT FOUND"}")
                }
                log("spotify import sample: matched=$matched unmatched=${sample.size - matched} of ${sample.size}")
            }
        }

        // Android Auto browse tree (a MediaBrowser is driven from the main thread)
        runCatching {
            val ctx = inst.targetContext
            val token = androidx.media3.session.SessionToken(ctx,
                android.content.ComponentName(ctx, dev.senvor.ember.playback.PlaybackService::class.java))
            fun <T> onMain(block: () -> com.google.common.util.concurrent.ListenableFuture<T>): T {
                var f: com.google.common.util.concurrent.ListenableFuture<T>? = null
                inst.runOnMainSync { f = block() }
                return f!!.get(30, java.util.concurrent.TimeUnit.SECONDS)
            }
            val browser = onMain { androidx.media3.session.MediaBrowser.Builder(ctx, token).buildAsync() }
            val root = onMain { browser.getLibraryRoot(null) }.value
            val kids = onMain { browser.getChildren(root!!.mediaId, 0, 50, null) }.value
            log("android auto root: ${kids?.joinToString { it.mediaMetadata.title.toString() }}")
            val liked = onMain { browser.getChildren(dev.senvor.ember.playback.PlaybackService.ROOT_LIKED, 0, 50, null) }.value
            log("android auto liked songs: ${liked?.size}")
            inst.runOnMainSync { browser.release() }
        }.onFailure { log("android auto browse: FAILED $it") }

        // UI: play a song, open Now Playing, pull up the queue sheet, show lyrics
        waitFor(45_000) { rule.onAllNodesWithTag("navSearch").fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithTag("navSearch").performClick()
        rule.onNodeWithTag("search").performTextInput("lil peep star shopping")
        rule.onNodeWithTag("search").performImeAction()
        val found = waitFor(30_000) { rule.onAllNodesWithTag("result").fetchSemanticsNodes().isNotEmpty() }
        if (found) log("new features: search rows=true") else warn("new features: search found nothing (network?)")
        if (found) {
            rule.onAllNodesWithTag("result").onFirst().performClick()
            waitFor(20_000) { rule.onAllNodesWithTag("miniPlayer").fetchSemanticsNodes().isNotEmpty() }
            Thread.sleep(2000)
            checkPlayerSheet("22-sheet")
            rule.onNodeWithTag("miniPlayer").performClick()
            val np = waitFor(10_000) { rule.onAllNodesWithTag("nowPlaying").fetchSemanticsNodes().isNotEmpty() }
            if (np) log("now playing open: true") else err("now playing did not open")
            Thread.sleep(2000)
            shot("16-now-playing-contrast")
            radioKeepsCurrentSong()
            runCatching {
                rule.onNodeWithTag("like").performClick()
                Thread.sleep(800)
                log("like button: liked now=${dev.senvor.ember.data.Likes.isLiked(dev.senvor.ember.data.Likes.songs.value.firstOrNull()?.id ?: "")}")
            }.onFailure { log("like button: FAILED $it") }
            runCatching {
                rule.onNodeWithTag("upNextHandle").performClick()
                val sheet = waitFor(10_000) { rule.onAllNodesWithTag("queueSheet").fetchSemanticsNodes().isNotEmpty() }
                Thread.sleep(1500)
                log("queue sheet opens: $sheet, rows=${rule.onAllNodesWithTag("queueRow").fetchSemanticsNodes().size}")
                shot("17-queue-sheet")
                rule.onNodeWithTag("queueClose").performClick()
                Thread.sleep(1200)
                log("queue sheet closes: ${rule.onAllNodesWithTag("queueSheet").fetchSemanticsNodes().isEmpty()}")
            }.onFailure { err("queue sheet: FAILED $it") }
            runCatching {
                rule.onNodeWithTag("lyricsToggle").performClick()
                val shown = waitFor(30_000) {
                    rule.onAllNodesWithTag("lyricLine").fetchSemanticsNodes().isNotEmpty() ||
                        rule.onAllNodesWithTag("lyricActive").fetchSemanticsNodes().isNotEmpty()
                }
                Thread.sleep(2500)
                log("lyrics view: lines shown=$shown")
                shot("18-lyrics")
                rule.onNodeWithTag("lyricsToggle").performClick()
            }.onFailure { err("lyrics view: FAILED $it") }
            // Survives rotation / activity recreation: still expanded afterwards
            runCatching {
                rule.activityRule.scenario.recreate()
                rule.waitForIdle()
                Thread.sleep(1500)
                if (waitFor(10_000) { expanded() }) log("player stays open across recreation: true")
                else err("player did not stay open across activity recreation")
            }.onFailure { warn("recreate: $it") }
            rule.onNodeWithContentDescriptionSafe("Close")
            if (!waitFor(8_000) { collapsedWithHome() }) err("player did not collapse at the end of newFeatures")
        }
        // Library: Liked tab and the Spotify import dialog
        runCatching {
            rule.onNodeWithTag("navLibrary").performClick()
            Thread.sleep(800)
            rule.onNodeWithTag("libItem_liked").performClick()
            Thread.sleep(1500)
            log("liked rows: ${rule.onAllNodesWithTag("likedRow").fetchSemanticsNodes().size}")
            shot("19-liked")
            rule.onNodeWithTag("libBack").performClick()
            Thread.sleep(800)
            rule.onNodeWithTag("libAdd").performClick()
            Thread.sleep(500)
            rule.onNodeWithTag("spotifyImport").performClick()
            Thread.sleep(800)
            shot("20-spotify-import")
            log("spotify import dialog: ${rule.onAllNodesWithTag("spotifyLink").fetchSemanticsNodes().isNotEmpty()}")
        }.onFailure { err("library new tabs: FAILED $it") }
        // Settings with the new options
        runCatching {
            inst.uiAutomation.performGlobalAction(android.accessibilityservice.AccessibilityService.GLOBAL_ACTION_BACK)
            Thread.sleep(600)
            rule.onNodeWithTag("navHome").performClick()
            rule.onNode(androidx.compose.ui.test.hasContentDescription("Settings")).performClick()
            Thread.sleep(1200)
            shot("21-settings-new")
            log("settings crossfade slider: ${rule.onAllNodesWithTag("crossfade").fetchSemanticsNodes().isNotEmpty()}")
        }.onFailure { err("settings: FAILED $it") }
    }
    /**
     * Start radio on the song that's playing: the song must stay where it is (same item,
     * no restart, no seek), and only Up next changes. CI often can't stream, so this
     * watches the player's own events rather than relying on audio. Network trouble
     * fetching the radio is a warning.
     */
    private fun radioKeepsCurrentSong() {
        val ctx = inst.targetContext
        val token = androidx.media3.session.SessionToken(ctx,
            android.content.ComponentName(ctx, dev.senvor.ember.playback.PlaybackService::class.java))
        var fut: com.google.common.util.concurrent.ListenableFuture<androidx.media3.session.MediaController>? = null
        inst.runOnMainSync { fut = androidx.media3.session.MediaController.Builder(ctx, token).buildAsync() }
        val mc = runCatching { fut!!.get(30, java.util.concurrent.TimeUnit.SECONDS) }
            .getOrElse { warn("radio test: no controller $it"); return }
        fun <T> onMain(block: () -> T): T {
            var r: Result<T>? = null
            inst.runOnMainSync { r = runCatching(block) }
            return r!!.getOrThrow()
        }
        fun upNext() = onMain { (mc.currentMediaItemIndex + 1 until mc.mediaItemCount).map { mc.getMediaItemAt(it).mediaId } }
        val replaced = java.util.concurrent.atomic.AtomicInteger(0)  // the current item swapped for a new list
        val seeks = java.util.concurrent.atomic.AtomicInteger(0)
        val jumps = java.util.concurrent.CopyOnWriteArrayList<String>()
        val moves = java.util.concurrent.CopyOnWriteArrayList<Pair<String, Long>>()
        val errors = java.util.concurrent.atomic.AtomicInteger(0)  // the service skips songs that won't load
        val listener = object : androidx.media3.common.Player.Listener {
            override fun onMediaItemTransition(item: androidx.media3.common.MediaItem?, reason: Int) {
                if (reason == androidx.media3.common.Player.MEDIA_ITEM_TRANSITION_REASON_PLAYLIST_CHANGED) replaced.incrementAndGet()
            }
            override fun onPositionDiscontinuity(
                old: androidx.media3.common.Player.PositionInfo,
                new: androidx.media3.common.Player.PositionInfo, reason: Int,
            ) {
                // Judged after the click against where the song really was (see below):
                // the controller's "old" side can be stale.
                if (reason == androidx.media3.common.Player.DISCONTINUITY_REASON_SEEK ||
                    reason == androidx.media3.common.Player.DISCONTINUITY_REASON_REMOVE)
                    moves.add((new.mediaItem?.mediaId ?: "") to new.positionMs)
                jumps.add("r$reason ${old.mediaItem?.mediaId}@${old.positionMs}->${new.mediaItem?.mediaId}@${new.positionMs}")
            }
            override fun onPlayerError(error: androidx.media3.common.PlaybackException) { errors.incrementAndGet() }
        }
        try {
            if (onMain { mc.mediaItemCount } == 0) { warn("radio test: nothing in the queue, skipped"); return }
            // Give a stream a moment to start, if this machine can stream at all.
            // then wait for the player to settle: playing, or stopped on a song that won't load.
            fun settled() = onMain {
                (mc.isPlaying && mc.currentPosition > 3_000) ||
                    (mc.playbackState == androidx.media3.common.Player.STATE_IDLE && mc.playerError != null)
            }
            val ready = System.currentTimeMillis() + 20_000
            var calm = 0
            while (System.currentTimeMillis() < ready && calm < 8) { calm = if (settled()) calm + 1 else 0; Thread.sleep(250) }
            val playing = onMain { mc.isPlaying }
            val id0 = onMain { mc.currentMediaItem?.mediaId }
            val idx0 = onMain { mc.currentMediaItemIndex }
            val pos0 = onMain { mc.currentPosition }
            val before = upNext()
            inst.runOnMainSync { mc.addListener(listener) }
            rule.onNodeWithTag("startRadio").performClick()
            var minPos = Long.MAX_VALUE
            var changed = false
            val end = System.currentTimeMillis() + 40_000
            while (System.currentTimeMillis() < end) {
                minPos = minOf(minPos, onMain { mc.currentPosition })
                val now = upNext()
                if (now.isNotEmpty() && now != before) { changed = true; break }
                Thread.sleep(150)
            }
            Thread.sleep(1_500)
            minPos = minOf(minPos, onMain { mc.currentPosition })
            val id1 = onMain { mc.currentMediaItem?.mediaId }
            val idx1 = onMain { mc.currentMediaItemIndex }
            val after = upNext()
            // A real jump: to another song, or back in this one from where it was.
            moves.forEach { (id, pos) -> if (id != id0 || pos < pos0 - 1_000) seeks.incrementAndGet() }
            log("radio test: playing=$playing song $id0@$idx0 -> $id1@$idx1, position $pos0 -> lowest $minPos, " +
                "up next ${before.size} -> ${after.size}, changed=$changed, replaced=${replaced.get()}, seeks=${seeks.get()}, errors=${errors.get()}, discontinuities=$jumps")
            if (!changed) { warn("radio test: radio never arrived (network?)"); return }
            if (replaced.get() > 0) err("radio replaced the current song's media item (restart)")
            // A song that won't stream here gets skipped by the service: then a move isn't radio's doing.
            val flag: (String) -> Unit = if (errors.get() == 0) ::err else { m -> warn("$m (stream errors during the check)") }
            if (id1 != id0) flag("radio moved playback to another song ($id0 -> $id1)")
            if (idx1 != idx0) flag("radio rebuilt the queue around the current song (index $idx0 -> $idx1)")
            if (seeks.get() > 0) flag("radio seeked the current song")
            if (playing && minPos < pos0 - 2_000) err("radio restarted the current song (position $pos0 -> $minPos)")
            if (id0 in after) err("radio put the current song back into Up next")
            else log("radio keeps current song: true")
            shot("16b-radio-up-next")
        } catch (e: Throwable) {
            warn("radio test: $e")
        } finally {
            inst.runOnMainSync { mc.removeListener(listener); mc.release() }
        }
    }

}
