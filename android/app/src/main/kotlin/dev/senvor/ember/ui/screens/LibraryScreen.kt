package dev.senvor.ember.ui.screens

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridScope
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.PlaylistAdd
import androidx.compose.material.icons.automirrored.rounded.Sort
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.ArrowDownward
import androidx.compose.material.icons.rounded.ArrowUpward
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.DownloadDone
import androidx.compose.material.icons.rounded.DownloadForOffline
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.FavoriteBorder
import androidx.compose.material.icons.rounded.LibraryMusic
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.Person
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.PushPin
import androidx.compose.material.icons.rounded.RemoveCircleOutline
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.rounded.Shuffle
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import dev.senvor.ember.ui.wiggleOnChange
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.data.Downloads
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.Art
import dev.senvor.ember.ui.ArtHeaderGradient
import dev.senvor.ember.ui.EmberViewModel
import dev.senvor.ember.ui.EmptyNote
import dev.senvor.ember.ui.QueueIcon
import dev.senvor.ember.ui.TrackAction
import dev.senvor.ember.ui.TrackRow
import dev.senvor.ember.ui.songActions
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Card
import dev.senvor.ember.ui.theme.CardHigh
import dev.senvor.ember.ui.theme.Dim
import dev.senvor.ember.ui.theme.Fg

/*
 * Library, arranged like Spotify / YouTube Music: one header, one row of filter
 * chips with a single sort & view button, pinned collections on top, then your
 * playlists. Everything opens into the same detail screen. Secondary actions
 * live in the ⋮ menu (or a long press) so the page stays quiet.
 *
 * State lives in MainActivity so the offline redirect can open "Downloaded":
 *   filter: "" (everything) | "playlists" | "artists" | "downloaded"
 *   open:   null | "liked" | "queue" | "pl:<name>" | "ar:<artist>"
 */
object LibFilter {
    const val ALL = ""
    const val PLAYLISTS = "playlists"
    const val ARTISTS = "artists"
    const val DOWNLOADED = "downloaded"
}

private val chips = listOf(LibFilter.PLAYLISTS to "Playlists", LibFilter.ARTISTS to "Artists",
    LibFilter.DOWNLOADED to "Downloaded")

private fun songs(n: Int) = if (n == 1) "1 song" else "$n songs"

/** The first credited artist: "A, B & C" -> "A". */
internal fun primaryArtist(artist: String): String =
    artist.split(", ", " & ", " x ", " feat. ", " ft. ").first().trim()

private data class LibArtist(val name: String, val tracks: List<Track>)

/** Artists across liked, downloaded and playlist songs. "Recent" = where they first appear
 *  in your newest likes, then newest downloads, then newest playlists. */
private fun libraryArtists(
    liked: List<Track>, saved: Map<String, Downloads.Saved>, lists: Map<String, List<Track>>, az: Boolean,
): List<LibArtist> {
    val all = liked + saved.values.sortedByDescending { it.added }.map { it.track } +
        lists.values.reversed().flatten()
    val map = LinkedHashMap<String, LinkedHashMap<String, Track>>()
    for (t in all) {
        val a = primaryArtist(t.artist)
        if (a.isBlank()) continue
        map.getOrPut(a.lowercase()) { LinkedHashMap() }.putIfAbsent(t.id, t)
    }
    val out = map.values.map { LibArtist(primaryArtist(it.values.first().artist), it.values.toList()) }
    return if (az) out.sortedBy { it.name.lowercase() } else out
}

@OptIn(ExperimentalFoundationApi::class)
@UnstableApi
@Composable
fun LibraryScreen(
    vm: EmberViewModel,
    contentPadding: PaddingValues,
    filter: String,
    onFilter: (String) -> Unit,
    open: String?,
    onOpen: (String?) -> Unit,
    share: (Track) -> Unit,
    /** False while the player is open on top, so Back goes to the player first. */
    backEnabled: Boolean = true,
) {
    val lists by vm.playlists.collectAsStateWithLifecycle()
    // A playlist that was deleted (or an artist with no songs left) can't stay open.
    val gone = open != null && open.startsWith("pl:") && open.removePrefix("pl:") !in lists
    LaunchedEffect(gone) { if (gone) onOpen(null) }

    BackHandler(enabled = backEnabled && open != null) { onOpen(null) }
    BackHandler(enabled = backEnabled && open == null && filter != LibFilter.ALL) { onFilter(LibFilter.ALL) }

    if (open != null && !gone) {
        LibraryDetail(vm, open, contentPadding, share, onClose = { onOpen(null) })
        return
    }
    Column(Modifier.fillMaxSize()) {
        LibraryHeader(vm)
        FilterRow(filter, onFilter)
        when (filter) {
            LibFilter.DOWNLOADED -> DownloadedView(vm, contentPadding, onOpen, share)
            else -> CollectionsView(vm, filter, contentPadding, onFilter, onOpen)
        }
    }
}

// ---------------------------------------------------------------- header + chips

@UnstableApi
@Composable
private fun LibraryHeader(vm: EmberViewModel) {
    val p by vm.player.collectAsStateWithLifecycle()
    var menu by remember { mutableStateOf(false) }
    var importing by rememberSaveable { mutableStateOf(false) }
    var naming by rememberSaveable { mutableStateOf(false) }
    val lists by vm.playlists.collectAsStateWithLifecycle()
    val saveFile = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
        uri?.let { vm.exportPlaylists(it) }
    }
    val openFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let { vm.importPlaylists(it) }
    }
    Row(
        Modifier.fillMaxWidth().statusBarsPadding().padding(start = 16.dp, end = 4.dp, top = 12.dp, bottom = 4.dp)
            .testTag("libHeader"),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text("Library", style = MaterialTheme.typography.headlineMedium, modifier = Modifier.weight(1f))
        SortViewButton(vm)
        Box {
            IconButton(onClick = { menu = true }, modifier = Modifier.testTag("libAdd")) {
                Icon(Icons.Rounded.Add, "New playlist")
            }
            DropdownMenu(menu, onDismissRequest = { menu = false }) {
                DropdownMenuItem(
                    text = { Text("Save queue as playlist") },
                    enabled = p.queue.isNotEmpty(),
                    onClick = { menu = false; naming = true },
                )
                DropdownMenuItem(
                    text = { Text("Import a Spotify playlist") },
                    onClick = { menu = false; importing = true },
                    modifier = Modifier.testTag("spotifyImport"),
                )
                DropdownMenuItem(
                    text = { Text("Import playlists from a file") },
                    // Any type: file apps often don't know .json and would grey it out.
                    onClick = { menu = false; openFile.launch(arrayOf("*/*")) },
                )
                DropdownMenuItem(
                    text = { Text("Export all playlists") },
                    enabled = lists.isNotEmpty(),
                    onClick = { menu = false; saveFile.launch("Ember playlists.json") },
                )
            }
        }
    }
    if (importing) SpotifyDialog(onDismiss = { importing = false }) { link -> importing = false; vm.importSpotify(link) }
    if (naming) NameDialog(onDismiss = { naming = false }) { vm.saveQueueAs(it); naming = false }
}

@UnstableApi
@Composable
private fun SortViewButton(vm: EmberViewModel) {
    val settings by vm.settings.collectAsStateWithLifecycle()
    var menu by remember { mutableStateOf(false) }
    // The one sort & view control.
    Box {
        IconButton(onClick = { menu = true }, modifier = Modifier.testTag("libSort")) {
            Icon(Icons.AutoMirrored.Rounded.Sort, "Sort and view")
        }
        DropdownMenu(menu, onDismissRequest = { menu = false }) {
            MenuLabel("Sort by")
            CheckItem("Recent", !settings.libSortAz, "libSort_recent") { vm.setLibrarySortAz(false); menu = false }
            CheckItem("A–Z", settings.libSortAz, "libSort_az") { vm.setLibrarySortAz(true); menu = false }
            HorizontalDivider()
            MenuLabel("View")
            CheckItem("List", !settings.libGrid, "libView_list") { vm.setLibraryGrid(false); menu = false }
            CheckItem("Grid", settings.libGrid, "libView_grid") { vm.setLibraryGrid(true); menu = false }
        }
    }
}

@Composable
private fun FilterRow(filter: String, onFilter: (String) -> Unit) {
    val state = rememberLazyListState()
    LaunchedEffect(filter) { state.scrollToItem(0) }
    // Like Spotify: with a filter on, only ⊗ and the chosen chip show, so the row
    // never hides what's selected (the offline redirect picks "Downloaded" on a 320dp phone).
    val shown = if (filter == LibFilter.ALL) chips else chips.filter { it.first == filter }
    LazyRow(
        Modifier.fillMaxWidth().padding(bottom = 4.dp),
        state = state,
        contentPadding = PaddingValues(horizontal = 16.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (filter != LibFilter.ALL) item("clear") {
            // Spotify's ⊗: back to everything in one tap.
            FilterChip(
                selected = false, onClick = { onFilter(LibFilter.ALL) },
                label = { Icon(Icons.Rounded.Close, "Show everything", Modifier.size(16.dp)) },
                shape = CircleShape, border = null,
                colors = FilterChipDefaults.filterChipColors(containerColor = Card, labelColor = Fg),
                modifier = Modifier.testTag("libChip_clear"),
            )
        }
        items(shown, key = { it.first }) { (key, label) ->
            FilterChip(
                selected = filter == key,
                onClick = { onFilter(if (filter == key) LibFilter.ALL else key) },
                label = { Text(label, maxLines = 1) },
                shape = RoundedCornerShape(20.dp), border = null,
                colors = FilterChipDefaults.filterChipColors(
                    containerColor = Card, labelColor = Fg,
                    selectedContainerColor = Accent, selectedLabelColor = Color.Black,
                ),
                modifier = Modifier.testTag("libChip_$label"),
            )
        }
    }
}

@Composable
private fun MenuLabel(text: String) {
    Text(text, style = MaterialTheme.typography.labelMedium, color = Dim,
        modifier = Modifier.padding(start = 16.dp, top = 8.dp, bottom = 4.dp, end = 16.dp))
}

@Composable
private fun CheckItem(text: String, on: Boolean, tag: String, onClick: () -> Unit) {
    DropdownMenuItem(
        text = { Text(text, color = if (on) Accent else Fg) },
        trailingIcon = { if (on) Icon(Icons.Rounded.Check, null, tint = Accent) },
        onClick = onClick, modifier = Modifier.testTag(tag),
    )
}

// ---------------------------------------------------------------- everything / playlists / artists

@UnstableApi
@Composable
private fun CollectionsView(
    vm: EmberViewModel,
    filter: String,
    pad: PaddingValues,
    onFilter: (String) -> Unit,
    onOpen: (String?) -> Unit,
) {
    val lists by vm.playlists.collectAsStateWithLifecycle()
    val liked by vm.liked.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val p by vm.player.collectAsStateWithLifecycle()
    val settings by vm.settings.collectAsStateWithLifecycle()
    val offline by vm.offlinePlaylists.collectAsStateWithLifecycle()
    val jobs by vm.playlistJobs.collectAsStateWithLifecycle()
    val imp by vm.spotifyImport.collectAsStateWithLifecycle()
    val grid = settings.libGrid
    val az = settings.libSortAz
    var deleting by rememberSaveable { mutableStateOf<String?>(null) }
    var undownloading by rememberSaveable { mutableStateOf<String?>(null) }

    val sortedLists = remember(lists, az) {
        val e = lists.entries.toList()
        if (az) e.sortedBy { it.key.lowercase() } else e.reversed()
    }
    val artists = remember(liked, saved, lists, az, filter) {
        if (filter == LibFilter.ARTISTS) libraryArtists(liked, saved, lists, az) else emptyList()
    }
    val showImport = imp.running || imp.savedAs != null || imp.error != null

    LazyVerticalGrid(
        columns = if (grid) GridCells.Adaptive(128.dp) else GridCells.Fixed(1),
        modifier = Modifier.fillMaxSize().testTag("libList"),
        contentPadding = PaddingValues(
            start = if (grid) 12.dp else 0.dp, end = if (grid) 12.dp else 0.dp,
            top = 8.dp, bottom = pad.calculateBottomPadding(),
        ),
        horizontalArrangement = Arrangement.spacedBy(if (grid) 4.dp else 0.dp),
    ) {
        if (showImport) fullLine("import") { ImportCard(imp, onClose = vm::clearImport) }

        if (filter == LibFilter.ARTISTS) {
            if (artists.isEmpty()) fullLine("noArtists") {
                EmptyNote(Icons.Rounded.Person, "No artists yet",
                    "Like, download or save songs and their artists gather here.")
            }
            items(artists, key = { "a" + it.name.lowercase() }) { a ->
                LibItem(
                    grid = grid, title = a.name, subtitle = "Artist · ${songs(a.tracks.size)}",
                    cover = { m -> Art(a.tracks.first().smallArt, m.clip(CircleShape), corner = 0.dp) },
                    onClick = { onOpen("ar:" + a.name) },
                    actions = listOf(
                        TrackAction("Play", Icons.Rounded.PlayArrow) { vm.playAll(a.tracks) },
                        TrackAction("Shuffle", Icons.Rounded.Shuffle) { vm.playAll(a.tracks, a.tracks.indices.random(), shuffle = true) },
                    ),
                    modifier = Modifier.animateItem().testTag("artistRow"),
                )
            }
            return@LazyVerticalGrid
        }

        // Pinned collections: always first, whatever the sort.
        item(key = "liked") {
            LibItem(
                grid = grid, title = "Liked Songs", subtitle = "Playlist · ${songs(liked.distinctBy { it.id }.size)}",
                pinned = true,
                cover = { m -> IconCover(Icons.Rounded.Favorite, m, gradient = true) },
                onClick = { onOpen("liked") },
                modifier = Modifier.testTag("libItem_liked"),
            )
        }
        if (filter == LibFilter.ALL) {
            item(key = "saved") {
                val n = saved.size
                LibItem(
                    grid = grid, title = "Downloaded",
                    subtitle = if (offline.isEmpty()) songs(n) else "${songs(n)} · ${offline.size} playlist${if (offline.size == 1) "" else "s"}",
                    pinned = true,
                    cover = { m -> IconCover(Icons.Rounded.DownloadForOffline, m) },
                    onClick = { onFilter(LibFilter.DOWNLOADED) },
                    modifier = Modifier.testTag("libItem_saved"),
                )
            }
            if (p.queue.isNotEmpty()) item(key = "queue") {
                LibItem(
                    grid = grid, title = "Up next", subtitle = "Queue · ${songs(p.queue.size)}",
                    pinned = true,
                    cover = { m -> IconCover(QueueIcon, m) },
                    onClick = { onOpen("queue") },
                    modifier = Modifier.testTag("libItem_queue"),
                )
            }
        }
        if (lists.isEmpty()) fullLine("noPlaylists") {
            EmptyNote(Icons.Rounded.LibraryMusic, "No playlists yet",
                "Tap + to save your queue as a playlist or bring one over from Spotify. " +
                    "Playlists you open from Search can be saved too.")
        }
        items(sortedLists, key = { "p" + it.key }) { (name, tracks) ->
            val isOffline = name in offline
            LibItem(
                grid = grid, title = name,
                subtitle = "Playlist · ${songs(tracks.size)}",
                downloaded = when {
                    !isOffline -> null
                    name in jobs -> false
                    else -> tracks.all { it.id in saved }
                },
                cover = { m -> PlaylistCover(tracks, m) },
                onClick = { onOpen("pl:$name") },
                actions = playlistActions(vm, name, tracks, isOffline,
                    onDelete = { deleting = name }, onUndownload = { undownloading = name }),
                modifier = Modifier.animateItem().testTag("playlistRow"),
            )
        }
    }
    deleting?.let { name -> DeleteDialog(name, { deleting = null }) { vm.deletePlaylist(name); deleting = null } }
    undownloading?.let { name -> UndownloadDialog(name, { undownloading = null }) { vm.removePlaylistDownload(name); undownloading = null } }
}

private fun LazyGridScope.fullLine(key: String, content: @Composable () -> Unit) =
    item(key = key, span = { GridItemSpan(maxLineSpan) }) { content() }

@UnstableApi
private fun playlistActions(
    vm: EmberViewModel, name: String, tracks: List<Track>, isOffline: Boolean,
    onDelete: () -> Unit, onUndownload: () -> Unit,
) = buildList {
    add(TrackAction("Play", Icons.Rounded.PlayArrow) { vm.playAll(tracks) })
    add(TrackAction("Shuffle", Icons.Rounded.Shuffle) { if (tracks.isNotEmpty()) vm.playAll(tracks, tracks.indices.random(), shuffle = true) })
    add(TrackAction("Add to queue", Icons.AutoMirrored.Rounded.PlaylistAdd) { vm.enqueueAll(tracks) })
    if (isOffline) add(TrackAction("Remove download", Icons.Rounded.RemoveCircleOutline) { onUndownload() })
    else add(TrackAction("Download", Icons.Rounded.Download) { vm.downloadPlaylist(name) })
    add(TrackAction("Delete playlist", Icons.Rounded.Delete) { onDelete() })
}

/** One row (list) or tile (grid) in Library: cover, title, "type · count". */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun LibItem(
    grid: Boolean,
    title: String,
    subtitle: String,
    cover: @Composable (Modifier) -> Unit,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    pinned: Boolean = false,
    /** null: not a downloaded playlist; false: downloading; true: all songs on the phone. */
    downloaded: Boolean? = null,
    actions: List<TrackAction> = emptyList(),
) {
    var menu by remember { mutableStateOf(false) }
    val click = Modifier.combinedClickable(
        onClick = onClick,
        onLongClick = if (actions.isNotEmpty()) ({ menu = true }) else null,
        onLongClickLabel = if (actions.isNotEmpty()) "More options" else null,
    )
    val meta: @Composable () -> Unit = {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (pinned) {
                Icon(Icons.Rounded.PushPin, "Pinned", tint = Accent, modifier = Modifier.size(13.dp))
                Spacer(Modifier.width(4.dp))
            }
            when (downloaded) {
                true -> { Icon(Icons.Rounded.DownloadDone, "Downloaded", tint = Accent, modifier = Modifier.size(14.dp)); Spacer(Modifier.width(4.dp)) }
                false -> { CircularProgressIndicator(Modifier.size(11.dp), color = Accent, strokeWidth = 1.5.dp); Spacer(Modifier.width(5.dp)) }
                null -> {}
            }
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = Dim, maxLines = 1,
                overflow = TextOverflow.Ellipsis)
        }
    }
    Box(modifier) {
        if (grid) {
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).then(click).padding(6.dp)) {
                cover(Modifier.fillMaxWidth().aspectRatio(1f))
                Spacer(Modifier.height(8.dp))
                Text(title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                meta()
                Spacer(Modifier.height(6.dp))
            }
        } else {
            Row(
                Modifier.fillMaxWidth().then(click)
                    .padding(start = 16.dp, end = if (actions.isEmpty()) 16.dp else 4.dp, top = 7.dp, bottom = 7.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                cover(Modifier.size(56.dp))
                Column(Modifier.weight(1f).padding(start = 12.dp)) {
                    Text(title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.height(2.dp))
                    meta()
                }
                if (actions.isNotEmpty()) IconButton(onClick = { menu = true }) {
                    Icon(Icons.Rounded.MoreVert, "More options for $title", tint = Dim)
                }
            }
        }
        DropdownMenu(menu, onDismissRequest = { menu = false }) {
            actions.forEach { a ->
                DropdownMenuItem(text = { Text(a.label) },
                    onClick = { menu = false; a.onClick() })
            }
        }
    }
}

@Composable
private fun IconCover(icon: ImageVector, modifier: Modifier, gradient: Boolean = false, corner: Dp = 8.dp) {
    Box(
        modifier.clip(RoundedCornerShape(corner)).background(
            if (gradient) Brush.linearGradient(listOf(Accent, Color(0xFF8C2A00)))
            else Brush.linearGradient(listOf(CardHigh, Card))
        ),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, null, tint = if (gradient) Color.White else Accent, modifier = Modifier.fillMaxSize(0.42f))
    }
}

/** First cover, or a 2×2 mosaic once a playlist has four different covers (like Spotify). */
@Composable
private fun PlaylistCover(tracks: List<Track>, modifier: Modifier, corner: Dp = 8.dp) {
    val arts = remember(tracks) { tracks.map { it.smallArt }.distinct().take(4) }
    Box(modifier.clip(RoundedCornerShape(corner)).background(Card), contentAlignment = Alignment.Center) {
        when {
            arts.isEmpty() -> Icon(Icons.Rounded.LibraryMusic, null, tint = Dim, modifier = Modifier.fillMaxSize(0.4f))
            arts.size < 4 -> Art(arts.first(), Modifier.fillMaxSize(), corner = 0.dp)
            else -> Column(Modifier.fillMaxSize()) {
                for (r in 0..1) Row(Modifier.weight(1f).fillMaxWidth()) {
                    for (c in 0..1) Art(arts[r * 2 + c], Modifier.weight(1f).fillMaxSize(), corner = 0.dp)
                }
            }
        }
    }
}

// ---------------------------------------------------------------- downloaded

@UnstableApi
@Composable
private fun DownloadedView(vm: EmberViewModel, pad: PaddingValues, onOpen: (String?) -> Unit, share: (Track) -> Unit) {
    val saved by vm.saved.collectAsStateWithLifecycle()
    val lists by vm.playlists.collectAsStateWithLifecycle()
    val offline by vm.offlinePlaylists.collectAsStateWithLifecycle()
    val jobs by vm.playlistJobs.collectAsStateWithLifecycle()
    val p by vm.player.collectAsStateWithLifecycle()
    val online by vm.online.collectAsStateWithLifecycle()
    val settings by vm.settings.collectAsStateWithLifecycle()
    val az = settings.libSortAz
    var undownloading by rememberSaveable { mutableStateOf<String?>(null) }
    var deleting by rememberSaveable { mutableStateOf<String?>(null) }

    val offLists = remember(lists, offline, az) {
        val e = lists.entries.filter { it.key in offline }
        if (az) e.sortedBy { it.key.lowercase() } else e.reversed()
    }
    // Songs you downloaded one by one (or Smart offline did): everything not in a downloaded playlist.
    val inLists = remember(offLists) { offLists.flatMap { it.value }.map { it.id }.toSet() }
    val singles = remember(saved, inLists, az) {
        val s = saved.values.filter { it.track.id !in inLists }
        (if (az) s.sortedBy { it.track.title.lowercase() } else s.sortedByDescending { it.added }).map { it.track }
    }
    val everything = remember(saved, az) {
        val s = saved.values.toList()
        (if (az) s.sortedBy { it.track.title.lowercase() } else s.sortedByDescending { it.added }).map { it.track }
    }

    Box(Modifier.fillMaxSize().testTag("libSaved")) {
        if (saved.isEmpty() && offLists.isEmpty()) {
            if (!online) Box(Modifier.testTag("offlineEmpty")) {
                EmptyNote(Icons.Rounded.CloudOff, "You're offline and nothing is downloaded yet",
                    "When you're back online, download a song or a whole playlist (or turn on Smart offline in Settings) so there's music for times like this.")
            } else EmptyNote(Icons.Rounded.DownloadForOffline, "Nothing downloaded yet",
                "Download a song from its ⋮ menu, or a whole playlist from its page. Downloads play without internet.")
            return@Box
        }
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(top = 8.dp, bottom = pad.calculateBottomPadding())) {
            item("dlButtons") {
                PlayShuffleRow(
                    onPlay = { vm.playAll(everything) },
                    onShuffle = { if (everything.isNotEmpty()) vm.playAll(everything, everything.indices.random(), shuffle = true) },
                    enabled = everything.isNotEmpty(),
                )
            }
            if (offLists.isNotEmpty()) {
                item("plHead") { SectionLabel("Playlists") }
                items(offLists, key = { "dp" + it.key }) { (name, tracks) ->
                    val have = tracks.distinctBy { it.id }.count { it.id in saved }
                    val total = tracks.distinctBy { it.id }.size
                    LibItem(
                        grid = false, title = name,
                        subtitle = if (have >= total) "Playlist · ${songs(total)}" else "Playlist · $have of $total downloaded",
                        downloaded = if (name in jobs) false else have >= total,
                        cover = { m -> PlaylistCover(tracks, m) },
                        onClick = { onOpen("pl:$name") },
                        actions = playlistActions(vm, name, tracks, true,
                            onDelete = { deleting = name }, onUndownload = { undownloading = name }),
                        modifier = Modifier.animateItem().testTag("offlinePlaylistRow"),
                    )
                }
            }
            if (singles.isNotEmpty()) {
                item("songHead") { SectionLabel(if (offLists.isEmpty()) "Songs" else "Other songs") }
                itemsIndexed(singles, key = { _, t -> "d" + t.id }) { i, t ->
                    TrackRow(t, onClick = { vm.playAll(singles, i) },
                        modifier = Modifier.animateItem().testTag("savedRow"),
                        playing = t.id == p.current?.id, saved = true,
                        actions = songActions(vm, t, saved = true, share = share))
                }
            }
        }
    }
    deleting?.let { name -> DeleteDialog(name, { deleting = null }) { vm.deletePlaylist(name); deleting = null } }
    undownloading?.let { name -> UndownloadDialog(name, { undownloading = null }) { vm.removePlaylistDownload(name); undownloading = null } }
}

@Composable
private fun SectionLabel(text: String) {
    Text(text, style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 14.dp, bottom = 4.dp))
}

@Composable
private fun PlayShuffleRow(onPlay: () -> Unit, onShuffle: () -> Unit, enabled: Boolean) {
    dev.senvor.ember.ui.ActionRow(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)) {
        dev.senvor.ember.ui.PlayAction(onClick = onPlay, enabled = enabled)
        var mixed by remember { mutableIntStateOf(0) }
        dev.senvor.ember.ui.RoundAction(onClick = { mixed++; onShuffle() }, description = "Shuffle", enabled = enabled,
            icon = Icons.Rounded.Shuffle, iconModifier = Modifier.wiggleOnChange(mixed))
    }
}

// ---------------------------------------------------------------- detail (liked, queue, playlist, artist)

@OptIn(ExperimentalLayoutApi::class)
@UnstableApi
@Composable
private fun LibraryDetail(
    vm: EmberViewModel, key: String, pad: PaddingValues, share: (Track) -> Unit, onClose: () -> Unit,
) {
    val p by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val liked by vm.liked.collectAsStateWithLifecycle()
    val lists by vm.playlists.collectAsStateWithLifecycle()
    val offline by vm.offlinePlaylists.collectAsStateWithLifecycle()
    val jobs by vm.playlistJobs.collectAsStateWithLifecycle()
    val active by Downloads.active.collectAsStateWithLifecycle()
    val online by vm.online.collectAsStateWithLifecycle()
    val likedIds = remember(liked) { liked.map { it.id }.toSet() }
    var naming by rememberSaveable { mutableStateOf(false) }
    var deleting by rememberSaveable { mutableStateOf<String?>(null) }
    var undownloading by rememberSaveable { mutableStateOf<String?>(null) }
    var more by remember { mutableStateOf(false) }

    val plName = key.removePrefix("pl:").takeIf { key.startsWith("pl:") }
    val arName = key.removePrefix("ar:").takeIf { key.startsWith("ar:") }
    val tracks: List<Track> = when {
        key == "liked" -> liked.distinctBy { it.id }
        key == "queue" -> p.queue
        plName != null -> lists[plName].orEmpty()
        arName != null -> remember(liked, saved, lists, arName) {
            libraryArtists(liked, saved, lists, false).firstOrNull { it.name.equals(arName, true) }?.tracks.orEmpty()
        }
        else -> emptyList()
    }
    val title = when { key == "liked" -> "Liked Songs"; key == "queue" -> "Up next"; else -> plName ?: arName ?: "" }
    val kind = when { key == "liked" -> "Playlist"; key == "queue" -> "Queue"; plName != null -> "Playlist"; else -> "Artist" }
    // Offline, only downloaded songs can play: start from those so Play never stalls.
    val playable = if (online) tracks else tracks.filter { it.id in saved }
    val haveCount = tracks.distinctBy { it.id }.count { it.id in saved }
    val total = tracks.distinctBy { it.id }.size
    val isOffline = plName != null && plName in offline
    val downloading = plName != null && plName in jobs

    LazyColumn(Modifier.fillMaxSize().testTag("libDetail"), contentPadding = PaddingValues(bottom = pad.calculateBottomPadding())) {
        item("head") {
            Box(Modifier.fillMaxWidth()) {
                ArtHeaderGradient(tracks.firstOrNull()?.smallArt, Modifier.matchParentSize(), height = null)
                Column(Modifier.fillMaxWidth().statusBarsPadding().padding(horizontal = 16.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onClick = onClose, modifier = Modifier.testTag("libBack")) {
                            Icon(Icons.AutoMirrored.Rounded.ArrowBack, "Back to Library")
                        }
                        Text("Library", color = Dim, style = MaterialTheme.typography.labelLarge, modifier = Modifier.weight(1f))
                        val menuItems = detailMenu(vm, key, plName, tracks, isOffline,
                            onDelete = { deleting = plName }, onUndownload = { undownloading = plName })
                        if (menuItems.isNotEmpty()) Box {
                            IconButton(onClick = { more = true }, modifier = Modifier.testTag("libDetailMore")) {
                                Icon(Icons.Rounded.MoreVert, "More options")
                            }
                            DropdownMenu(more, onDismissRequest = { more = false }) {
                                menuItems.forEach { a ->
                                    DropdownMenuItem(text = { Text(a.label) },
                                        onClick = { more = false; a.onClick() })
                                }
                            }
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp)) {
                        val m = Modifier.size(112.dp)
                        when {
                            key == "liked" -> IconCover(Icons.Rounded.Favorite, m, gradient = true)
                            key == "queue" -> IconCover(QueueIcon, m)
                            arName != null -> tracks.firstOrNull()?.let { Art(it.smallArt, m.clip(CircleShape), corner = 0.dp) }
                                ?: IconCover(Icons.Rounded.Person, m)
                            else -> PlaylistCover(tracks, m)
                        }
                        Spacer(Modifier.width(16.dp))
                        Column(Modifier.weight(1f)) {
                            Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold,
                                maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.testTag("libDetailTitle"))
                            Text(
                                "$kind · ${songs(tracks.size)}" +
                                    if (isOffline && haveCount < total) " · $haveCount downloaded" else "",
                                color = Dim, style = MaterialTheme.typography.bodyMedium, maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                    // One centred line: Play (56dp) and the 48dp actions share a vertical centre.
                    // Four actions are 236dp wide, so this fits a 320dp phone without wrapping.
                    dev.senvor.ember.ui.ActionRow(
                        Modifier.fillMaxWidth().padding(top = 14.dp, bottom = 8.dp).testTag("libActions"),
                    ) {
                        dev.senvor.ember.ui.PlayAction(
                            onClick = { if (key == "queue") vm.jumpTo(0) else vm.playAll(playable) },
                            enabled = playable.isNotEmpty(),
                            modifier = Modifier.testTag("libPlay"),
                        )
                        var mixed by remember { mutableIntStateOf(0) }
                        if (key != "queue") dev.senvor.ember.ui.RoundAction(
                            onClick = { mixed++; vm.playAll(playable, playable.indices.random(), shuffle = true) },
                            description = "Shuffle", enabled = playable.isNotEmpty(),
                            icon = Icons.Rounded.Shuffle, iconModifier = Modifier.wiggleOnChange(mixed),
                            modifier = Modifier.testTag("libShuffle"),
                        )
                        if (key == "queue") dev.senvor.ember.ui.RoundAction(
                            onClick = { naming = true }, description = "Save as playlist", enabled = tracks.isNotEmpty(),
                            icon = Icons.Rounded.Save, modifier = Modifier.testTag("libSaveQueue"),
                        )
                        if (plName != null) DownloadButton(
                            state = when {
                                downloading -> DlState.Running
                                isOffline && haveCount >= total && total > 0 -> DlState.Done
                                isOffline -> DlState.Partial
                                else -> DlState.None
                            },
                            have = haveCount, total = total, enabled = total > 0,
                            onDownload = { vm.downloadPlaylist(plName) },
                            onRemove = { undownloading = plName },
                        )
                    }
                }
            }
        }
        if (tracks.isEmpty()) item("empty") {
            when {
                key == "liked" -> EmptyNote(Icons.Rounded.FavoriteBorder, "No liked songs yet",
                    "Tap the heart in the player. Songs you like show up more in your mixes.")
                key == "queue" -> EmptyNote(QueueIcon, "Your queue is empty",
                    "Play something from Home or Search and it lines up here.")
                else -> EmptyNote(Icons.Rounded.LibraryMusic, "No songs here yet",
                    "Add songs from any song's ⋮ menu, or save your queue as a playlist.")
            }
        }
        if (key == "queue") {
            itemsIndexed(p.queue, key = { i, t -> "q$i-${t.id}" }) { i, t ->
                val isCurrent = i == p.index
                TrackRow(
                    t, onClick = { vm.jumpTo(i) },
                    playing = isCurrent, saved = t.id in saved, liked = t.id in likedIds,
                    modifier = Modifier.alpha(if (i < p.index) 0.5f else 1f),
                    actions = buildList {
                        if (i > 0) add(TrackAction("Move up", Icons.Rounded.ArrowUpward) { vm.move(i, i - 1) })
                        if (i < p.queue.lastIndex) add(TrackAction("Move down", Icons.Rounded.ArrowDownward) { vm.move(i, i + 1) })
                        if (!isCurrent) add(TrackAction("Remove from queue", Icons.Rounded.Delete) { vm.removeAt(i) })
                        add(TrackAction("Share", Icons.Rounded.Share) { share(t) })
                    },
                )
            }
        } else {
            itemsIndexed(tracks, key = { i, t -> "t$i-${t.id}" }) { i, t ->
                val canPlay = online || t.id in saved
                TrackRow(
                    t,
                    onClick = {
                        if (online) vm.playAll(tracks, i)
                        else if (canPlay) vm.playAll(playable, playable.indexOfFirst { it.id == t.id }.coerceAtLeast(0))
                    },
                    playing = t.id == p.current?.id, saved = t.id in saved, liked = t.id in likedIds,
                    progress = active[t.id],
                    modifier = Modifier.alpha(if (canPlay) 1f else 0.45f)
                        .testTag(if (key == "liked") "likedRow" else "libTrack"),
                    actions = songActions(vm, t, saved = t.id in saved, share = share) +
                        if (plName != null) listOf(TrackAction("Remove from playlist", Icons.Rounded.RemoveCircleOutline) {
                            vm.removeFromPlaylist(plName, t)
                        }) else emptyList(),
                )
            }
        }
    }
    if (naming) NameDialog(onDismiss = { naming = false }) { vm.saveQueueAs(it); naming = false }
    deleting?.let { name -> DeleteDialog(name, { deleting = null }) { vm.deletePlaylist(name); deleting = null; onClose() } }
    undownloading?.let { name -> UndownloadDialog(name, { undownloading = null }) { vm.removePlaylistDownload(name); undownloading = null } }
}

@UnstableApi
private fun detailMenu(
    vm: EmberViewModel, key: String, plName: String?, tracks: List<Track>, isOffline: Boolean,
    onDelete: () -> Unit, onUndownload: () -> Unit,
): List<TrackAction> = buildList {
    if (key == "queue") {
        add(TrackAction("Clear upcoming songs", Icons.Rounded.Close) { vm.clearUpcoming() })
        return@buildList
    }
    if (tracks.isNotEmpty()) add(TrackAction("Add to queue", Icons.AutoMirrored.Rounded.PlaylistAdd) { vm.enqueueAll(tracks) })
    if (plName != null) {
        if (isOffline) add(TrackAction("Remove download", Icons.Rounded.RemoveCircleOutline) { onUndownload() })
        add(TrackAction("Delete playlist", Icons.Rounded.Delete) { onDelete() })
    }
}

private enum class DlState { None, Running, Partial, Done }

@Composable
private fun DownloadButton(
    state: DlState, have: Int, total: Int, enabled: Boolean,
    onDownload: () -> Unit, onRemove: () -> Unit,
) {
    // Icon only: arrow -> progress ring -> check. The count is read out by TalkBack.
    dev.senvor.ember.ui.RoundAction(
        onClick = { if (state == DlState.Done) onRemove() else if (state != DlState.Running) onDownload() },
        description = when (state) {
            DlState.Running -> "Downloading, $have of $total"
            DlState.Done -> "Downloaded"
            DlState.Partial -> "Download ${total - have} more"
            DlState.None -> "Download"
        },
        enabled = enabled,
        modifier = Modifier.testTag("libDownload"),
    ) {
        dev.senvor.ember.ui.DownloadGlyph(
            done = state == DlState.Done,
            progress = if (state == DlState.Running) (if (total == 0) 0f else have.toFloat() / total) else null,
            idle = Fg, size = dev.senvor.ember.ui.ActionSize.Icon, partial = state == DlState.Partial,
        )
    }
}

// ---------------------------------------------------------------- dialogs + import card

@Composable
private fun DeleteDialog(name: String, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    // Deleting a playlist can't be undone, so it asks first.
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Delete \"$name\"?") },
        text = { Text("The playlist is removed from your library. Downloaded songs stay until you remove them.",
            style = MaterialTheme.typography.bodySmall, color = Dim) },
        confirmButton = { TextButton(onClick = onConfirm, modifier = Modifier.testTag("confirmDelete")) { Text("Delete", color = Accent) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun UndownloadDialog(name: String, onDismiss: () -> Unit, onConfirm: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Remove the download?") },
        text = { Text("\"$name\" stays in your library, but its songs won't play without internet any more.",
            style = MaterialTheme.typography.bodySmall, color = Dim) },
        confirmButton = { TextButton(onClick = onConfirm, modifier = Modifier.testTag("confirmUndownload")) { Text("Remove", color = Accent) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun ImportCard(s: dev.senvor.ember.ui.ImportState, onClose: () -> Unit) {
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp)
            .clip(RoundedCornerShape(14.dp)).background(Card).padding(14.dp)
            .testTag("importCard")
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                when {
                    s.running && s.total == 0 -> "Reading the Spotify playlist…"
                    s.running -> "Importing \"${s.name}\""
                    s.savedAs != null -> "Saved \"${s.savedAs}\""
                    else -> "Import didn't work"
                },
                style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f),
                maxLines = 1, overflow = TextOverflow.Ellipsis
            )
            if (!s.running) IconButton(onClick = onClose) {
                Icon(Icons.Rounded.Close, "Dismiss", tint = Dim)
            }
        }
        if (s.total > 0) {
            LinearProgressIndicator(progress = { s.done.toFloat() / s.total }, color = Accent,
                trackColor = Color.White.copy(alpha = 0.15f),
                modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp))
            Text("${s.found} of ${s.total} found on YouTube Music" +
                if (s.missed.isNotEmpty()) " · ${s.missed.size} not found" else "",
                style = MaterialTheme.typography.bodySmall, color = Dim, modifier = Modifier.testTag("importCount"))
        }
        s.error?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Accent, modifier = Modifier.padding(top = 4.dp)) }
        if (!s.running && s.missed.isNotEmpty()) {
            Text("Not found: " + s.missed.take(5).joinToString("; ") + if (s.missed.size > 5) "…" else "",
                style = MaterialTheme.typography.bodySmall, color = Dim, maxLines = 3,
                overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 4.dp))
        }
    }
}

@Composable
private fun SpotifyDialog(onDismiss: () -> Unit, onImport: (String) -> Unit) {
    var link by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Import from Spotify") },
        text = {
            Column {
                Text("Paste a link to a public Spotify playlist or album. Each song is found on YouTube Music.",
                    style = MaterialTheme.typography.bodySmall, color = Dim)
                Spacer(Modifier.height(10.dp))
                OutlinedTextField(link, { link = it }, singleLine = true,
                    placeholder = { Text("open.spotify.com/playlist/…") },
                    modifier = Modifier.testTag("spotifyLink"))
            }
        },
        confirmButton = { TextButton(onClick = { onImport(link) }, enabled = "spotify" in link) { Text("Import") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun NameDialog(onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var name by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Save queue as playlist") },
        text = {
            OutlinedTextField(name, { name = it }, singleLine = true, placeholder = { Text("Playlist name") })
        },
        confirmButton = { TextButton(onClick = { onSave(name) }, enabled = name.isNotBlank()) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
