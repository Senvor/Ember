package dev.senvor.ember.ui.screens

import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableIntStateOf
import dev.senvor.ember.ui.wiggleOnChange
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.PlaylistPlay
import androidx.compose.material.icons.rounded.ArrowDownward
import androidx.compose.material.icons.rounded.ArrowUpward
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.FavoriteBorder
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.foundation.layout.height
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.material.icons.rounded.DownloadForOffline
import androidx.compose.material.icons.rounded.LibraryMusic
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.rounded.Shuffle
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.PrimaryScrollableTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.Art
import dev.senvor.ember.ui.EmberViewModel
import dev.senvor.ember.ui.EmptyNote
import dev.senvor.ember.ui.QueueIcon
import dev.senvor.ember.ui.TrackAction
import dev.senvor.ember.ui.TrackRow
import dev.senvor.ember.ui.songActions
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Card
import dev.senvor.ember.ui.theme.Dim

@OptIn(ExperimentalMaterial3Api::class)
@UnstableApi
@Composable
fun LibraryScreen(
    vm: EmberViewModel,
    contentPadding: PaddingValues,
    tab: Int,
    onTab: (Int) -> Unit,
    share: (Track) -> Unit,
) {
    Column(Modifier.fillMaxSize()) {
        Text("Library", style = MaterialTheme.typography.headlineMedium,
            modifier = Modifier.statusBarsPadding().padding(start = 16.dp, top = 16.dp, bottom = 8.dp))
        // Four tabs: let each be as wide as its name so "Playlists" never wraps.
        PrimaryScrollableTabRow(selectedTabIndex = tab, containerColor = MaterialTheme.colorScheme.background,
            contentColor = Accent, edgePadding = 8.dp) {
            listOf("Queue", "Saved", "Liked", "Playlists").forEachIndexed { i, label ->
                Tab(selected = tab == i, onClick = { onTab(i) },
                    modifier = Modifier.testTag("libTab_$label"),
                    text = { Text(label, style = MaterialTheme.typography.titleSmall, maxLines = 1) },
                    selectedContentColor = Accent, unselectedContentColor = Dim)
            }
        }
        when (tab) {
            0 -> QueueTab(vm, contentPadding, share)
            1 -> SavedTab(vm, contentPadding, share)
            2 -> LikedTab(vm, contentPadding, share)
            else -> PlaylistsTab(vm, contentPadding)
        }
    }
}

@UnstableApi
@Composable
private fun QueueTab(vm: EmberViewModel, pad: PaddingValues, share: (Track) -> Unit) {
    val p by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    var naming by rememberSaveable { mutableStateOf(false) }

    if (p.queue.isEmpty()) {
        EmptyNote(QueueIcon, "Your queue is empty", "Play something from Home or Search and it lines up here.")
        return
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = pad) {
        item {
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                FilledTonalButton(onClick = { naming = true }, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Rounded.Save, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp))
                    Text("Save", maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                }
                FilledTonalButton(onClick = vm::clearUpcoming, enabled = p.index < p.queue.lastIndex, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Rounded.Close, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp))
                    Text("Clear", maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                }
            }
        }
        itemsIndexed(p.queue, key = { i, t -> "$i-${t.id}" }) { i, t ->
            val isCurrent = i == p.index
            TrackRow(
                t, onClick = { vm.jumpTo(i) },
                playing = isCurrent, saved = t.id in saved,
                modifier = Modifier.alpha(if (i < p.index) 0.5f else 1f),
                actions = buildList {
                    if (i > 0) add(TrackAction("Move up", Icons.Rounded.ArrowUpward) { vm.move(i, i - 1) })
                    if (i < p.queue.lastIndex) add(TrackAction("Move down", Icons.Rounded.ArrowDownward) { vm.move(i, i + 1) })
                    if (!isCurrent) add(TrackAction("Remove from queue", Icons.Rounded.Delete) { vm.removeAt(i) })
                    add(TrackAction("Share", Icons.Rounded.Share) { share(t) })
                },
            )
        }
    }
    if (naming) NameDialog(onDismiss = { naming = false }) { vm.saveQueueAs(it); naming = false }
}

@UnstableApi
@Composable
private fun SavedTab(vm: EmberViewModel, pad: PaddingValues, share: (Track) -> Unit) {
    val saved by vm.saved.collectAsStateWithLifecycle()
    val p by vm.player.collectAsStateWithLifecycle()
    val online by vm.online.collectAsStateWithLifecycle()
    val list = saved.values.map { it.track }
    if (list.isEmpty()) {
        if (!online) Box(Modifier.testTag("offlineEmpty")) {
            EmptyNote(Icons.Rounded.CloudOff, "You're offline and nothing is saved yet",
                "When you're back online, tap Download on a song (or turn on Smart offline in Settings) so there's music for times like this.")
        } else EmptyNote(Icons.Rounded.DownloadForOffline, "No saved songs yet",
            "Tap Download on any song to keep it. Saved songs play without internet.")
        return
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = pad) {
        item {
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                FilledTonalButton(onClick = { vm.playAll(list) }) {
                    Icon(Icons.Rounded.PlayArrow, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Play all")
                }
                var mixed by remember { mutableIntStateOf(0) }
                FilledTonalButton(onClick = { mixed++; vm.playAll(list, shuffle = true) }) {
                    Icon(Icons.Rounded.Shuffle, null, Modifier.size(18.dp).wiggleOnChange(mixed)); Spacer(Modifier.width(6.dp)); Text("Shuffle")
                }
            }
        }
        itemsIndexed(list, key = { _, t -> "d" + t.id }) { i, t ->
            TrackRow(t, onClick = { vm.playAll(list, i) },
                modifier = Modifier.animateItem(),
                playing = t.id == p.current?.id, saved = true,
                actions = songActions(vm, t, saved = true, share = share))
        }
    }
}

@UnstableApi
@Composable
private fun LikedTab(vm: EmberViewModel, pad: PaddingValues, share: (Track) -> Unit) {
    val liked by vm.liked.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val p by vm.player.collectAsStateWithLifecycle()
    if (liked.isEmpty()) {
        EmptyNote(Icons.Rounded.FavoriteBorder, "No liked songs yet",
            "Tap the heart in the player. Songs you like show up more in your mixes.")
        return
    }
    LazyColumn(Modifier.fillMaxSize().testTag("likedList"), contentPadding = pad) {
        item {
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                FilledTonalButton(onClick = { vm.playAll(liked) }) {
                    Icon(Icons.Rounded.PlayArrow, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Play all")
                }
                var mixed by remember { mutableIntStateOf(0) }
                FilledTonalButton(onClick = { mixed++; vm.playAll(liked, shuffle = true) }) {
                    Icon(Icons.Rounded.Shuffle, null, Modifier.size(18.dp).wiggleOnChange(mixed)); Spacer(Modifier.width(6.dp)); Text("Shuffle")
                }
            }
        }
        itemsIndexed(liked.distinctBy { it.id }, key = { _, t -> "l" + t.id }) { i, t ->
            TrackRow(t, onClick = { vm.playAll(liked, liked.indexOfFirst { it.id == t.id }.coerceAtLeast(0)) },
                modifier = Modifier.animateItem().testTag("likedRow"),
                playing = t.id == p.current?.id, saved = t.id in saved, liked = true,
                actions = songActions(vm, t, saved = t.id in saved, share = share))
        }
    }
}

@UnstableApi
@Composable
private fun PlaylistsTab(vm: EmberViewModel, pad: PaddingValues) {
    val lists by vm.playlists.collectAsStateWithLifecycle()
    val imp by vm.spotifyImport.collectAsStateWithLifecycle()
    var importing by rememberSaveable { mutableStateOf(false) }
    // Deleting a playlist can't be undone, so it asks first.
    var deleting by rememberSaveable { mutableStateOf<String?>(null) }
    deleting?.let { name ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            title = { Text("Delete \"$name\"?") },
            text = { Text("The playlist is removed from your library. The songs stay on YouTube Music.",
                style = MaterialTheme.typography.bodySmall, color = Dim) },
            confirmButton = { TextButton(onClick = { vm.deletePlaylist(name); deleting = null },
                modifier = Modifier.testTag("confirmDelete")) { Text("Delete", color = Accent) } },
            dismissButton = { TextButton(onClick = { deleting = null }) { Text("Cancel") } },
        )
    }
    if (importing) SpotifyDialog(onDismiss = { importing = false }) { link -> importing = false; vm.importSpotify(link) }
    val showImport = imp.running || imp.savedAs != null || imp.error != null
    if (lists.isEmpty() && !showImport) {
        Column {
            ImportButton { importing = true }
            EmptyNote(Icons.Rounded.LibraryMusic, "No playlists yet",
                "Line up songs in your queue, then tap Save as playlist. Or bring one over from Spotify.")
        }
        return
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = pad) {
        item { ImportButton { importing = true } }
        if (showImport) item { ImportCard(imp, onClose = vm::clearImport) }
        items(lists.entries.toList(), key = { "p" + it.key }) { (name, tracks) ->
            Row(
                Modifier.fillMaxWidth().animateItem().clickable { vm.playAll(tracks) }.testTag("playlistRow")
                    .padding(start = 16.dp, end = 4.dp, top = 8.dp, bottom = 8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Box(Modifier.size(56.dp).clip(RoundedCornerShape(8.dp)).background(Card)) {
                    tracks.firstOrNull()?.let { Art(it.smallArt, Modifier.size(56.dp)) }
                }
                Column(Modifier.weight(1f).padding(start = 12.dp)) {
                    Text(name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text("${tracks.size} songs", style = MaterialTheme.typography.bodySmall, color = Dim)
                }
                IconButton(onClick = { vm.playAll(tracks) }) { Icon(Icons.AutoMirrored.Rounded.PlaylistPlay, "Play", tint = Accent) }
                IconButton(onClick = { deleting = name }) { Icon(Icons.Rounded.Delete, "Delete", tint = Dim) }
            }
        }
    }
}

@Composable
private fun ImportButton(onClick: () -> Unit) {
    FilledTonalButton(onClick = onClick,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp).testTag("spotifyImport")) {
        Icon(Icons.Rounded.Download, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp))
        Text("Import a Spotify playlist")
    }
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
            // Full 48dp touch target; the old 32dp one was easy to miss.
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
