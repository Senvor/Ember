package dev.senvor.ember.ui

import dev.senvor.ember.ui.theme.Bg
import androidx.compose.ui.graphics.Brush
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.animation.AnimatedContent
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.snapshotFlow
import kotlinx.coroutines.launch
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.animation.core.tween
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Home
import androidx.compose.material.icons.rounded.LibraryMusic
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.Icon
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material.icons.rounded.Wifi
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.screens.HomeScreen
import dev.senvor.ember.ui.screens.LibraryScreen
import dev.senvor.ember.ui.screens.MiniPlayerHeight
import dev.senvor.ember.ui.screens.PlayerSheet
import dev.senvor.ember.ui.screens.PlayerSheetState
import dev.senvor.ember.ui.screens.SearchScreen
import dev.senvor.ember.ui.screens.SettingsSheet
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Dim
import dev.senvor.ember.ui.theme.EmberTheme
import dev.senvor.ember.ui.theme.Panel

@UnstableApi
class MainActivity : ComponentActivity() {
    private val vm: EmberViewModel by viewModels()

    private val askNotifications =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) handleIntent(intent)
        setContent { EmberTheme { EmberApp(vm, ::share, ::openUrl, ::askForNotifications) } }
    }

    /** Asked the first time something plays, when the lock-screen controls start to matter,
     *  instead of greeting a new user with a system dialog. */
    private fun askForNotifications() {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    /** A song shared from YouTube / YouTube Music, or a link opened in Ember. */
    private fun handleIntent(intent: Intent?) {
        val text = when (intent?.action) {
            Intent.ACTION_SEND -> intent.getStringExtra(Intent.EXTRA_TEXT)
            Intent.ACTION_VIEW -> intent.dataString
            else -> null
        } ?: return
        videoIdFrom(text)?.let(vm::openShared)
    }

    private fun share(t: Track) {
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, t.title)
            putExtra(Intent.EXTRA_TEXT, "${t.title} by ${t.artist}\n${t.shareUrl}")
        }
        startActivity(Intent.createChooser(send, "Share song"))
    }

    private fun openUrl(url: String) {
        runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
    }

    companion object {
        private val ID = Regex("(?:v=|youtu\\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})")
        fun videoIdFrom(text: String): String? = ID.find(text)?.groupValues?.get(1)
    }
}

@UnstableApi
@Composable
private fun EmberApp(
    vm: EmberViewModel,
    share: (Track) -> Unit,
    openUrl: (String) -> Unit,
    askForNotifications: () -> Unit,
) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    // Library: which filter chip is on, and which collection is open (see LibraryScreen).
    var libFilter by rememberSaveable { mutableStateOf(dev.senvor.ember.ui.screens.LibFilter.ALL) }
    var libOpen by rememberSaveable { mutableStateOf<String?>(null) }
    // Whether Now Playing is open survives rotation and process death.
    var playerOpen by rememberSaveable { mutableStateOf(false) }
    var settings by rememberSaveable { mutableStateOf(false) }
    val snackbar = remember { SnackbarHostState() }
    val searchFocus = remember { FocusRequester() }
    val player by vm.player.collectAsStateWithLifecycle()
    val pager = rememberPagerState(initialPage = tab) { 3 }
    val scope = rememberCoroutineScope()
    val sheet = remember { PlayerSheetState(if (playerOpen) 1f else 0f, scope) }
    // Keep the bottom bar and the pages in step, whichever one moved.
    LaunchedEffect(pager) { snapshotFlow { pager.targetPage }.collect { tab = it } }
    LaunchedEffect(tab) { if (pager.currentPage != tab && !pager.isScrollInProgress) pager.animateScrollToPage(tab) }
    LaunchedEffect(sheet) { snapshotFlow { sheet.progress > 0.5f }.collect { playerOpen = it } }

    val somethingPlaying = player.current != null
    var wasPlaying by remember { mutableStateOf(false) }
    LaunchedEffect(somethingPlaying) {
        if (somethingPlaying) askForNotifications()
        // The queue emptied under an open player: start collapsed next time.
        else if (wasPlaying) sheet.snapTo(0f)
        wasPlaying = somethingPlaying
    }
    LaunchedEffect(Unit) { vm.toasts.collect { snackbar.currentSnackbarDismiss(); snackbar.showSnackbar(it) } }

    // Offline: from Home or Search, go to Library -> Downloaded, where everything still plays.
    // Not while Now Playing, Settings or a sheet is open: that would pull the rug out.
    val online by vm.online.collectAsStateWithLifecycle()
    val banner by vm.netBanner.collectAsStateWithLifecycle()
    val homeState by vm.home.collectAsStateWithLifecycle()
    val searchState by vm.search.collectAsStateWithLifecycle()
    val busyElsewhere = playerOpen || settings || homeState.artist != null || searchState.open != null
    LaunchedEffect(online) {
        if (!online && (tab == 0 || tab == 1) && !busyElsewhere) {
            libOpen = null
            libFilter = dev.senvor.ember.ui.screens.LibFilter.DOWNLOADED
            tab = 2
            pager.animateScrollToPage(2)
        }
    }

    // NavigationBar is 80dp tall plus the gesture/3-button bar under it (edge to edge).
    val navInset = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
    val navH = 80.dp + navInset
    val navHpx = with(LocalDensity.current) { navH.toPx() }
    val miniSpace by animateDpAsState(if (somethingPlaying) MiniPlayerHeight else 0.dp,
        spring(stiffness = Spring.StiffnessMediumLow), label = "miniSpace")

    // Back from Search or Library goes to Home first, like YouTube Music, before leaving the app.
    androidx.activity.compose.BackHandler(enabled = tab != 0 && !playerOpen) {
        tab = 0; scope.launch { pager.animateScrollToPage(0) }
    }

    Box(Modifier.fillMaxSize().background(androidx.compose.material3.MaterialTheme.colorScheme.background)) {
        val pad = PaddingValues(bottom = navH + miniSpace + 8.dp)
        // Swipe left/right between Home, Search and Library; the bar follows.
        HorizontalPager(
            state = pager,
            modifier = Modifier.fillMaxSize(),
            key = { it },
        ) { shown ->
            Box(Modifier.fillMaxSize().graphicsLayer {
                // Read here, in the draw layer, so a swipe doesn't recompose the pages every frame.
                val off = (pager.currentPage - shown) + pager.currentPageOffsetFraction
                val f = kotlin.math.abs(off).coerceIn(0f, 1f)
                alpha = 1f - 0.5f * f
                val sc = 1f - 0.06f * f
                scaleX = sc; scaleY = sc
            }) {
                when (shown) {
                    0 -> HomeScreen(vm, pad, onSettings = { settings = true },
                        onUpdate = { openUrl(it.apkUrl) }, share = share,
                        onOpenSearch = { tab = 1 })
                    1 -> SearchScreen(vm, pad, searchFocus, share, backEnabled = !playerOpen)
                    else -> LibraryScreen(vm, pad, libFilter, { libFilter = it }, libOpen, { libOpen = it }, share,
                        backEnabled = !playerOpen && !settings && tab == 2)
                }
            }
        }

        // Home stays visible behind the player and dims a little as it opens.
        Box(Modifier.fillMaxSize().graphicsLayer { alpha = sheet.progress }.background(Color.Black.copy(alpha = 0.45f)))

        SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter).padding(bottom = navH + miniSpace))

        // "You're offline" / "Back online" strip that slides down from the top.
        AnimatedVisibility(
            visible = banner != EmberViewModel.NetBanner.None && sheet.progress < 0.5f,
            enter = slideInVertically(spring(dampingRatio = 0.8f, stiffness = Spring.StiffnessMediumLow)) { -it } + fadeIn(),
            exit = slideOutVertically(tween(260)) { -it } + fadeOut(tween(200)),
            modifier = Modifier.align(Alignment.TopCenter),
        ) {
            NetBannerStrip(banner)
        }

        AnimatedVisibility(
            visible = somethingPlaying,
            enter = slideInVertically(spring(dampingRatio = 0.85f, stiffness = Spring.StiffnessMediumLow)) { it / 6 } + fadeIn(),
            exit = slideOutVertically(tween(220)) { it / 6 } + fadeOut(tween(180)),
        ) {
            PlayerSheet(vm, sheet, share, bottomBar = navH)
        }

        // The bottom bar slides away as the player expands, and back as it shrinks.
        // Spotify-style: the bar has no slab of its own, the page fades into the background behind it.
        NavigationBar(
            containerColor = Color.Transparent, tonalElevation = 0.dp,
            modifier = Modifier.align(Alignment.BottomCenter).graphicsLayer {
                translationY = sheet.progress * navHpx
            }.background(Brush.verticalGradient(
                0f to Bg.copy(alpha = 0f), 0.22f to Bg.copy(alpha = 0.9f), 0.45f to Bg.copy(alpha = 0.97f), 1f to Bg)),
        ) {
            val items = listOf(
                Triple("Home", Icons.Rounded.Home, "navHome"),
                Triple("Search", Icons.Rounded.Search, "navSearch"),
                Triple("Library", Icons.Rounded.LibraryMusic, "navLibrary"),
            )
            items.forEachIndexed { i, (label, icon, tag) ->
                NavigationBarItem(
                    selected = tab == i,
                    onClick = { tab = i; scope.launch { pager.animateScrollToPage(i) } },
                    icon = {
                        val s by animateFloatAsState(
                            if (tab == i) 1.15f else 1f,
                            spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessMedium),
                            label = "navIcon"
                        )
                        Icon(icon, label, Modifier.graphicsLayer { scaleX = s; scaleY = s })
                    },
                    // Icon only (the label is its contentDescription), Spotify / YT Music style.
                    alwaysShowLabel = false,
                    modifier = Modifier.testTag(tag),
                    colors = NavigationBarItemDefaults.colors(
                        selectedIconColor = Color.White,
                        indicatorColor = Accent.copy(alpha = 0.22f),
                        selectedTextColor = Color.White,
                        unselectedIconColor = Dim,
                        unselectedTextColor = Dim,
                    )
                )
            }
        }
    }
    if (settings) SettingsSheet(vm, onDismiss = { settings = false }, openUrl = openUrl)
}

private fun SnackbarHostState.currentSnackbarDismiss() { currentSnackbarData?.dismiss() }

@Composable
private fun NetBannerStrip(banner: EmberViewModel.NetBanner) {
    // Kept while it slides out, so the text doesn't change under the exit animation.
    var last by remember { mutableStateOf(banner) }
    if (banner != EmberViewModel.NetBanner.None) last = banner
    val showOff = last == EmberViewModel.NetBanner.Offline
    androidx.compose.foundation.layout.Row(
        Modifier
            .statusBarsPadding()
            .padding(horizontal = 16.dp, vertical = 6.dp)
            .clip(androidx.compose.foundation.shape.RoundedCornerShape(20.dp))
            .background(if (showOff) dev.senvor.ember.ui.theme.CardHigh else Accent)
            .padding(horizontal = 16.dp, vertical = 10.dp)
            .testTag("netBanner"),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            if (showOff) Icons.Rounded.CloudOff else Icons.Rounded.Wifi, null,
            tint = if (showOff) dev.senvor.ember.ui.theme.Fg else Color.Black,
            modifier = Modifier.padding(end = 10.dp),
        )
        Text(
            if (showOff) "You're offline \u2014 showing your saved songs" else "Back online",
            color = if (showOff) dev.senvor.ember.ui.theme.Fg else Color.Black,
            style = androidx.compose.material3.MaterialTheme.typography.labelLarge,
        )
    }
}
